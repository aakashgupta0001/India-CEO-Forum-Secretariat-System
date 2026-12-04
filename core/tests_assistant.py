"""The assistant, with the model replaced by fixed answers."""
from unittest.mock import patch

from django.utils import timezone

from . import assistant, tests
from . import models as m


def call(tool, /, **arguments):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": tool, "arguments": arguments}}]}


def say(text):
    return {"role": "assistant", "content": text}


class AssistantTests(tests.ForumTests):
    locals().update({name: None for name in dir(tests.ForumTests) if name.startswith("test_")})

    def send(self, *answers, message="do it"):
        with patch.object(assistant, "ask_model", side_effect=list(answers)) as model:
            self.client.post("/assistant/", {"message": message})
        return model

    def pending(self):
        return self.client.session["assistant"]["pending"]

    def test_nothing_is_saved_until_confirmed(self):
        self.login("team")
        self.send(call("create_meeting", title="Dust control", date="2027-01-20", time="11:00", venue="Delhi",
                       type="Roundtable"), message="a roundtable on 20 January 2027")
        self.assertFalse(m.Meeting.objects.filter(title="Dust control").exists())
        token = self.pending()[0]["token"]
        self.assertContains(self.client.get("/assistant/"), "Wednesday 20 January 2027, 11:00")
        self.assertEqual(self.client.get(f"/assistant/{token}/confirm/").status_code, 405)
        self.client.post(f"/assistant/{token}/confirm/")
        meeting = m.Meeting.objects.get(title="Dust control")
        self.assertEqual((meeting.created_by, str(meeting.meeting_type)), (self.users["team"], "Roundtable"))
        self.assertIn("AI assistant", m.AuditLog.objects.filter(entity="meeting").first().detail)
        self.assertEqual(self.client.post(f"/assistant/{token}/confirm/").status_code, 404)  # only once

    def test_contact_action_and_cancel(self):
        self.login("team")
        self.send(call("add_contact", name="Asha Rao", company="acme", email="asha@example.test"))
        self.client.post(f"/assistant/{self.pending()[0]['token']}/confirm/")
        self.assertEqual(m.Contact.objects.get(name="Asha Rao").member, self.member)
        self.send(call("set_action_status", description="share", status="done"))
        self.client.post(f"/assistant/{self.pending()[0]['token']}/confirm/")
        self.action.refresh_from_db()
        self.assertEqual(self.action.status, "done")
        self.send(call("add_member", name="Zeta Ltd"))
        self.client.post(f"/assistant/{self.pending()[0]['token']}/cancel/")
        self.assertFalse(m.Member.objects.filter(name="Zeta Ltd").exists())

    def test_missing_or_wrong_details_are_asked_for(self):
        self.login("team")
        for answer, expected in (
                (call("add_contact", name="X", company="Nobody Inc"), "no member company"),
                (call("create_meeting", title="T", date="next week", time="11:00"), "could not read the date"),
                (call("add_member", name="Acme Cement"), "cannot save"),
                (call("add_contact", name="Y", email="not-an-email"), "cannot save"),
                (call("delete_everything"), "cannot do that")):
            self.send(answer)
            self.assertIn(expected, self.client.session["assistant"]["history"][-1]["content"])
            self.assertEqual(self.pending(), [])

    def test_closed_door_meetings_are_hidden_from_the_model(self):
        m.Meeting.objects.create(title="Zebra session", start=timezone.now(), ai_excluded=True)
        self.login("team")
        model = self.send(call("search_records", query="zebra"), say("Nothing."))
        sent = str(model.call_args_list[-1])
        self.assertIn("Nothing found.", sent)
        self.assertNotIn("Zebra session", sent)
        self.send(call("add_decision", meeting="Zebra session", decision="x"))
        self.assertEqual(self.pending(), [])

    def test_roles_and_model_not_running(self):
        self.login("reviewer")
        self.send(call("add_member", name="Zeta Ltd"))
        self.assertEqual(self.pending(), [])
        self.login("nobody")
        self.assertEqual(self.client.get("/assistant/").status_code, 403)
        self.login("team")
        with patch.object(assistant, "ask_model", side_effect=assistant.Unavailable("The local AI is not running.")):
            self.assertContains(self.client.post("/assistant/", {"message": "hello"}), "not running")

    def test_follow_ups_and_search_wording(self):
        self.login("team")
        self.send(call("add_member", name="Zeta Ltd"))
        model = self.send(say("ok"), message="make it Zeta Limited")
        self.assertIn("Proposed, not saved: add_member", str(model.call_args_list[0]))
        self.assertIn("Member: Acme Cement", assistant.search_records({"query": "the acme company"}))

    def test_guessed_year_and_type_are_corrected(self):
        today = timezone.localdate()
        arguments = {"date": f"{today.year - 1}-01-20", "type": "Forum meeting"}
        notes = assistant.correct(arguments, "meet on 20 January")
        self.assertNotIn("type", arguments)
        self.assertGreaterEqual(arguments["date"], today.isoformat())
        self.assertIn("no year", notes[0])
        arguments = {"date": "2020-03-02"}
        self.assertEqual(assistant.correct(arguments, "the meeting held on 2 March 2020"), [])
        self.assertEqual(arguments["date"], "2020-03-02")

    def test_loose_wording_finds_the_action(self):
        self.assertEqual(assistant.find(m.ActionItem.objects.all(), "description",
                                        "mark the share action", "action"), self.action)

    def test_me_means_the_person_using_it(self):
        self.login("team")
        self.send(call("add_action", description="Call the printer", owner="me", due_date="2027-12-15"))
        self.client.post(f"/assistant/{self.pending()[0]['token']}/confirm/")
        self.assertEqual(m.ActionItem.objects.get(description="Call the printer").owner, self.users["team"])

    def test_voice_is_turned_into_text_here(self):
        from . import speech
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.login("team")
        wav = b"RIFF\0\0\0\0WAVEfmt " + bytes(40)
        with patch.object(speech, "transcribe", return_value="what is overdue") as heard:
            reply = self.client.post("/assistant/listen/", {"audio": SimpleUploadedFile("s.wav", wav)})
        self.assertEqual(reply.json(), {"text": "what is overdue"})
        self.assertEqual(heard.call_args.args[0], wav)
        self.assertEqual(self.client.post("/assistant/listen/").status_code, 400)
        with self.assertRaises(speech.Failed):
            speech.transcribe(b"not a recording")
        self.login("nobody")
        self.assertEqual(self.client.post("/assistant/listen/", {"audio": SimpleUploadedFile("s.wav", wav)}).status_code, 403)

    def test_every_page_says_what_it_is_for(self):
        from django.urls import get_resolver
        from . import purposes, registry
        self.assertEqual(set(registry.ENTITIES) - set(purposes.RECORDS), set())
        skip = {"list", "new", "detail", "edit", "delete", "export", "dashboard_export", "participation_export", "ics",
                "minutes_action", "download", "approve_document", "assistant_listen", "assistant_clear",
                "assistant_decide", "report_export", "make_checklist", "portal_decision", "approval",
                "portal_download", "export_all", "logout", "login", "news_check", "news_read", "news_fresh"}
        names = {p.name for p in get_resolver().url_patterns[-1].url_patterns if p.name} - skip
        self.assertEqual(names - set(purposes.PAGES), set())
        self.login("team")
        for url in ("/", "/member/", "/meeting/new/", f"/actionitem/{self.action.pk}/", "/calendar/", "/assistant/"):
            self.assertContains(self.client.get(url), 'class="purpose"', msg_prefix=url)
        self.login("admin")
        self.assertEqual(self.client.get("/portalaccess/").status_code, 404)

    FEED = b"""<?xml version="1.0"?><rss><channel><title>x</title>
      <item><title>Acme Cement cuts dust at Pune plant - Daily News</title><link>https://example.test/a</link>
        <pubDate>Thu, 03 Dec 2026 08:00:00 GMT</pubDate><source url="https://example.test">Daily News</source></item>
      <item><title>Acme Cement board meeting - Other</title><link>https://example.test/b</link><source>Other</source></item>
      <item><title>Acme Cement <script>alert(1)</script> - X</title><link>javascript:alert(1)</link></item>
    </channel></rss>"""

    def test_news_about_followed_organisations(self):
        from . import news
        watch = m.NewsWatch.objects.create(name="Acme Cement", member=self.member)
        self.assertIn("when%3A30d", news.feed_url(watch))
        for days_off, window in ((0, 2), (10, 12), (90, 30)):
            watch.last_checked = timezone.now() - timezone.timedelta(days=days_off, hours=1)
            self.assertEqual(news.lookback_days(watch), window)
        watch.last_checked = None
        with patch.object(news, "download", return_value=self.FEED):
            self.assertEqual(news.check(watch), 1)
            self.assertEqual(news.check(watch), 0)  # not twice
        item = m.NewsItem.objects.get()
        self.assertEqual((item.title, item.source, item.published.day), ("Acme Cement cuts dust at Pune plant",
                                                                         "Daily News", 3))
        self.assertIsNotNone(watch.last_checked)
        self.login("team")
        with patch.object(news, "refresh_in_background") as started:
            page = self.client.get("/")
        started.assert_called_once()
        self.assertContains(page, 'id="news-pop"')
        self.assertContains(page, 'href="https://example.test/a" target="_blank" rel="noopener noreferrer"')
        self.assertEqual(self.client.get("/news/unread/").json(), {"unread": 1})
        self.client.post("/news/read/", {"id": item.pk, "next": "https://evil.test/"})
        item.refresh_from_db()
        self.assertTrue(item.seen)
        with patch.object(news, "refresh_in_background"):
            self.assertNotContains(self.client.get("/"), 'id="news-pop"')
        with patch.object(news, "download", side_effect=news.Unreachable("Google News could not be reached.")):
            self.assertContains(self.client.post("/news/check/", follow=True), "could not be reached")
        self.login("nobody")
        self.assertEqual(self.client.get("/news/unread/").status_code, 403)

    def test_background_check_only_when_due(self):
        from . import news
        watch = m.NewsWatch.objects.create(name="Acme Cement")
        with patch.object(news.threading, "Thread") as thread:
            news.refresh_in_background()
            thread.assert_called_once()
        news._running.release()
        watch.last_checked = timezone.now()
        watch.save()
        with patch.object(news.threading, "Thread") as thread:
            news.refresh_in_background()
            thread.assert_not_called()

    def test_same_story_from_many_outlets_shows_once(self):
        from . import news
        watch = m.NewsWatch.objects.create(name="Tata Steel")
        feed = """<rss><channel>{}</channel></rss>""".format("".join(
            f"<item><title>{t}</title><link>https://example.test/{i}</link>"
            f"<pubDate>Thu, 0{i + 1} Dec 2026 08:00:00 GMT</pubDate></item>" for i, t in enumerate([
                "Tata Steel plans hydrogen project using steel plant off-gases in Odisha",
                "Tata Steel plans hydrogen production project in Odisha",
                "Tata Steel fined for air pollution at Jamshedpur",
                "Tata Steel cuts air pollution with new filters at Kalinganagar",
                "Tata Steel chairman visits airport"]))).encode()
        with patch.object(news, "download", return_value=feed):
            self.assertEqual(news.check(watch), 3)
        first = m.NewsItem.objects.get(link="https://example.test/0")
        self.assertEqual(first.extra.get("also"), 1)
        self.assertFalse(m.NewsItem.objects.filter(title__contains="airport").exists())
