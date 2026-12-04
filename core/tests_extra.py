"""Reports, results, CII activities, portal, mail intake and meeting helpers."""
import io
import tempfile
import zipfile
from datetime import timedelta
from email.message import EmailMessage
from pathlib import Path
from xml.dom.minidom import parseString

from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from . import models as m
from . import office, reports
from .forms import form_for
from .mailin import import_email
from .phase2 import extract_from_minutes
from .registry import ENTITIES
from . import tests


def texts(data):
    """All text of an Office file, checking that every part is well-formed XML."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        out = []
        for name in z.namelist():
            if name.endswith((".xml", ".rels")):
                parseString(z.read(name))
                out.append(z.read(name).decode("utf-8"))
    return "".join(out)


class ExtraTests(tests.ForumTests):
    # run only the tests written here, not the inherited ones again
    locals().update({name: None for name in dir(tests.ForumTests) if name.startswith("test_")})

    def setUp(self):
        self.today = timezone.localdate()
        self.other = m.Member.objects.create(name="Bharat Steel Limited")

    def lookup(self, category):
        return m.Lookup.objects.filter(category=category).first()

    def report(self, template, **extra):
        fields = {"title": "Acme Cement update", "template": template,
                  "period_start": self.today - timedelta(days=30), "period_end": self.today + timedelta(days=1)}
        fields.update(extra)
        report = m.Report(**fields)
        report.content = reports.generate(report)
        report.save()
        return report

    def portal_user(self, name, group, **access):
        user = User.objects.create_user(name, f"{name}@example.test")
        user.groups.add(Group.objects.get(name=group))
        m.PortalAccess.objects.create(user=user, **access)
        self.users[name] = user
        self.login(name)
        return user

    def test_new_screens_render(self):
        indicator = m.Indicator.objects.create(name="Plans", target=4)
        activity = m.CiiActivity.objects.create(title="Drive", date=self.today, location="Pune",
                                                vertical=self.lookup("vertical"))
        report = self.report(m.ReportTemplate.objects.first())
        self.login("admin")
        for url in ["/", "/results/", "/results/?format=xlsx", "/cii-view/", "/cii-view/?format=csv",
                    "/engagement-view/", "/engagement-view/?format=xlsx", "/retention/", f"/report/{report.pk}/",
                    f"/report/{report.pk}/content/", f"/report/{report.pk}/preview/", f"/indicator/{indicator.pk}/",
                    f"/ciiactivity/{activity.pk}/", f"/member/{self.member.pk}/", f"/meeting/{self.meeting.pk}/",
                    f"/meeting/{self.meeting.pk}/extract/", f"/deliverable/{self.work.pk}/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        for key in ENTITIES:
            self.assertEqual(self.client.get(f"/{key}/?q=a").status_code, 200, key)

    def test_every_report_template_generates_and_exports(self):
        self.login("admin")
        templates = list(m.ReportTemplate.objects.all())
        self.assertEqual(len(templates), 13)
        for template in templates:
            report = self.report(template, title=f"Report {template.pk}", meeting=self.meeting)
            self.assertNotIn("unknown block", report.content, template.name)
            for fmt in ("docx", "pptx", "xlsx"):
                response = self.client.get(f"/report/{report.pk}/export/{fmt}/")
                self.assertEqual(response.status_code, 200, f"{template.name} {fmt}")
                if fmt != "xlsx":
                    self.assertIn("DRAFT", texts(response.content))

    def test_naming_rules_and_restricted_files(self):
        template = m.ReportTemplate.objects.create(name="Funder test", audience="funder",
                                                   body="# {title}\n[participation]\n[files]")
        m.Document.objects.create(title="Shared slides", confidentiality="shareable", date=self.today,
                                  external_link="https://example.test/a")
        report = self.report(template)
        self.assertNotIn("Closed door note", report.content)
        report.content += "\nBy hand: A Rao of Bharat Steel."
        report.save()
        self.login("team")
        text = texts(self.client.get(f"/report/{report.pk}/export/docx/").content)
        for hidden in ("Acme", "Bharat", "A Rao"):
            self.assertNotIn(hidden, text)
        self.assertIn("Shared slides", text)

    def test_issue_needs_approval_and_editing_resets_it(self):
        report = self.report(m.ReportTemplate.objects.first())
        url = f"/report/{report.pk}/issue/"
        self.login("team")
        self.client.post(url, {"recipients": "Board", "version": 1})
        self.assertFalse(m.ReportIssue.objects.exists())
        self.client.post(f"/approval/report/{report.pk}/submit/")
        self.assertEqual(self.client.post(f"/approval/report/{report.pk}/approve/").status_code, 403)
        self.login("reviewer")
        self.client.post(f"/approval/report/{report.pk}/approve/")
        self.login("team")
        self.client.post(url, {"recipients": "Board", "version": 1})
        self.assertEqual(m.ReportIssue.objects.get().version, 1)
        self.client.post(f"/report/{report.pk}/content/", {"content": "# Changed"})
        report.refresh_from_db()
        self.assertEqual((report.approval, report.version), ("draft", 2))

    def test_word_template_keeps_its_header(self):
        base = office.docx([("p", "old body")])
        source = io.BytesIO(base)
        with zipfile.ZipFile(source, "a") as z:
            z.writestr("word/header1.xml", "<h>CII header</h>")
        source.seek(0)
        text = texts(office.docx([("p", "new body")], source))
        self.assertIn("CII header", text)
        self.assertIn("new body", text)
        self.assertNotIn("old body", text)

    def test_pending_approvals_and_digest_are_complete(self):
        activity = m.CiiActivity.objects.create(title="Drive", date=self.today, location="Pune",
                                                vertical=self.lookup("vertical"), approval="submitted")
        study = m.CaseStudy.objects.create(title="Kiln story", narrative="x", approval="submitted")
        m.PortalUpdate.objects.create(member=self.member, note="n")
        report = self.report(m.ReportTemplate.objects.first())
        report.approval = "submitted"
        report.save()
        text = "\n".join(reports.pending_approvals())
        for item in (activity.title, study.title, report.title, "Member update"):
            self.assertIn(item, text)
        call_command("send_reminders", digest=True, stdout=io.StringIO())
        digest = next(x.body for x in mail.outbox if "digest" in x.subject)
        self.assertIn("New submissions", digest)
        self.assertIn("update from", digest)
        self.assertIn(study.title, digest)

    def test_photographs_are_embedded_only_when_cleared(self):
        png = (b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + (4).to_bytes(4, "big") + (2).to_bytes(4, "big") + b"\x08\x02\0\0\0")
        common = {"date": self.today, "usage_consent": True}
        good = m.Document.objects.create(title="Stage", caption="On stage", confidentiality="shareable",
                                         file=SimpleUploadedFile("s.png", png), **common)
        private = m.Document.objects.create(title="Private", confidentiality="restricted",
                                            file=SimpleUploadedFile("p.png", png), **common)
        template = m.ReportTemplate.objects.get(audience="public")
        report = self.report(template, title="Year")
        self.assertIn(f"[photo {good.pk}] On stage", report.content)
        report.content += f"\n[photo {private.pk}] typed by hand"
        report.save()
        self.login("team")
        for fmt, media in (("docx", "word/media/"), ("pptx", "ppt/media/")):
            data = self.client.get(f"/report/{report.pk}/export/{fmt}/").content
            self.assertIn("withheld", texts(data))
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                self.assertEqual(len([n for n in z.namelist() if n.startswith(media)]), 1, fmt)
        self.assertContains(self.client.get(f"/report/{report.pk}/preview/"), f"/document/{good.pk}/download/")
        self.assertEqual(self.client.get(f"/report/{report.pk}/export/xlsx/").status_code, 200)
        template_file = io.BytesIO(office.docx([("p", "x")]))
        self.assertIn("rIdForumPhoto1", texts(office.docx([("image", {"path": good.file.path, "caption": "c"})],
                                                          template_file)))

    def test_public_report_leaves_out_closed_door_meetings(self):
        m.Meeting.objects.create(title="Private session", start=timezone.now(), ai_excluded=True)
        report = self.report(m.ReportTemplate.objects.get(audience="public"), title="Year")
        self.assertNotIn("Private session", report.content)

    def test_contributor_can_correct_a_returned_submission(self):
        self.portal_user("west", "CII contributor", vertical=self.lookup("vertical"))
        data = {"title": "Walk", "date": str(self.today), "vertical": self.lookup("vertical").pk, "location": "Pune"}
        self.client.post("/portal/activity/", data)
        activity = m.CiiActivity.objects.get()
        self.assertNotContains(self.client.get(f"/portal/activity/{activity.pk}/"), "Acme Cement")
        self.login("reviewer")
        self.client.post(f"/approval/ciiactivity/{activity.pk}/return/", {"note": "Add a photo"})
        self.login("west")
        self.assertContains(self.client.get("/portal/"), "Add a photo")
        activity.members.add(self.member)  # linked by the Secretariat: must survive the contributor's edit
        data.update(location="Mumbai", photos=SimpleUploadedFile("p.jpg", b"x"))
        self.client.post(f"/portal/activity/{activity.pk}/", data)
        activity.refresh_from_db()
        self.assertEqual((activity.approval, activity.review_note, activity.location, activity.documents.count(),
                          list(activity.members.all())), ("submitted", "", "Mumbai", 1, [self.member]))
        activity.approval = "approved"
        activity.save()
        self.assertEqual(self.client.get(f"/portal/activity/{activity.pk}/").status_code, 403)
        self.login("admin")
        self.assertContains(self.client.get(f"/member/{self.member.pk}/"), "Walk")
        self.portal_user("east", "CII contributor", vertical=self.lookup("vertical"))
        self.assertEqual(self.client.get(f"/portal/activity/{activity.pk}/").status_code, 404)

    def test_indicator_counts_only_approved_activities(self):
        indicator = m.Indicator.objects.create(name="Events", target=2)
        activity = m.CiiActivity.objects.create(title="Walk", date=self.today, location="Delhi",
                                                vertical=self.lookup("vertical"))
        m.Result.objects.create(indicator=indicator, activity=activity)
        m.Result.objects.create(indicator=indicator, deliverable=self.work)
        self.assertEqual(indicator.actual(), 1)
        activity.approval = "approved"
        activity.save()
        self.assertEqual((indicator.actual(), indicator.progress), (2, 100))

    def test_dependencies_cannot_loop(self):
        second = m.Deliverable.objects.create(title="Launch", workstream=self.work.workstream)
        second.depends_on.add(self.work)
        self.assertEqual(second.knock_on, [str(self.work.title)])
        form = form_for(m.Deliverable)(
            {"title": "Toolkit", "workstream": self.work.workstream_id, "status": self.work.status,
             "percent_complete": 0, "depends_on": [second.pk]}, instance=self.work, user=self.users["admin"])
        self.assertIn("depends_on", form.errors)

    def test_extract_from_minutes_without_duplicates(self):
        self.meeting.minutes = "Decision: Publish toolkit\nActions:\n- Send data / team / 2026-12-20\n\nOther text"
        self.meeting.save()
        decisions, actions = extract_from_minutes(self.meeting.minutes)
        self.assertEqual((decisions, actions[0]["owner"], str(actions[0]["due"])),
                         (["Publish toolkit"], "team", "2026-12-20"))
        self.login("team")
        url = f"/meeting/{self.meeting.pk}/extract/"
        for _ in range(2):
            self.client.post(url, {"d0": "Publish toolkit", "a0": "Send data"})
        self.assertEqual(self.meeting.decisions.count(), 1)
        self.assertEqual(self.meeting.actions.get(description="Send data").owner, self.users["team"])

    def test_checklist_draft_and_retention(self):
        self.login("admin")
        for _ in range(2):
            self.client.post(f"/meeting/{self.meeting.pk}/checklist/")
        count = self.meeting.checklist.count()
        self.assertTrue(count)
        self.assertEqual(count, len(set(self.meeting.checklist.values_list("item", flat=True))))
        self.client.post(f"/meeting/{self.meeting.pk}/draft/press/")
        self.assertIn("[quote", m.ContentItem.objects.get().copy)
        kind = self.lookup("document_type")
        old = m.Document.objects.create(title="Old", document_type=kind, external_link="https://example.test/o",
                                        date=self.today - timedelta(days=800))
        m.RetentionRule.objects.create(document_type=kind, keep_years=1)
        self.client.post("/retention/", {"archive": [old.pk]})
        old.refresh_from_db()
        self.assertTrue(old.archived)
        self.assertNotContains(self.client.get("/document/"), ">Old<")
        self.assertEqual(self.client.get(f"/document/{old.pk}/download/").url, "https://example.test/o")

    def test_mail_import_once(self):
        message = EmailMessage()
        message["From"], message["Subject"], message["Message-ID"] = "rao@example.test", "Data", "<1@x>"
        message.set_content("Attached.")
        message.add_attachment(b"a,b\n", maintype="text", subtype="csv", filename="..\\data.csv")
        record = import_email(message.as_bytes())
        self.assertEqual((record.member, record.documents.count()), (self.member, 2))
        self.assertIsNone(import_email(message.as_bytes()))
        folder = tempfile.mkdtemp()
        Path(folder, "a.eml").write_bytes(message.as_bytes())
        call_command("fetch_mail", folder=folder, stdout=io.StringIO())
        self.assertEqual(m.Engagement.objects.count(), 1)

    def test_focal_point_request(self):
        m.FocalPoint.objects.create(name="West", email="west@example.test", vertical=self.lookup("vertical"))
        self.login("team")
        self.client.post("/focal-requests/")
        self.assertEqual(mail.outbox[-1].to, ["west@example.test"])
        call_command("send_reminders", stdout=io.StringIO())

    def test_contributor_portal(self):
        self.portal_user("west", "CII contributor", vertical=self.lookup("vertical"))
        self.assertEqual(self.client.get("/").url, "/portal/")
        self.assertEqual(self.client.get("/portal/activity/").status_code, 200)
        data = {"title": "Plantation", "date": str(self.today), "vertical": self.lookup("vertical").pk,
                "location": "Pune", "photos": SimpleUploadedFile("p.jpg", b"x")}
        self.client.post("/portal/activity/", data)
        activity = m.CiiActivity.objects.get()
        self.assertEqual((activity.approval, activity.documents.count()), ("submitted", 1))
        data.update(title="Bad", photos=SimpleUploadedFile("p.exe", b"x"))
        self.assertContains(self.client.post("/portal/activity/", data), "not accepted")
        self.assertEqual(m.CiiActivity.objects.count(), 1)

    def test_member_portal_sees_only_its_own(self):
        mine = m.Commitment.objects.create(member=self.member, description="Cut dust")
        theirs = m.Commitment.objects.create(member=self.other, description="Secret pledge")
        shared = m.Document.objects.create(title="Paper", confidentiality="shareable",
                                           file=SimpleUploadedFile("paper.txt", b"ok"), meeting=self.meeting)
        m.Attendance.objects.create(meeting=self.meeting, contact=self.contact, attended=True)
        self.portal_user("acme", "Forum member", member=self.member)
        page = self.client.get("/portal/")
        self.assertContains(page, "Cut dust")
        self.assertContains(page, "Paper")
        self.assertNotContains(page, "Secret pledge")
        self.assertNotContains(page, "Closed door note")
        self.assertEqual(self.client.get(f"/portal/file/{shared.pk}/").status_code, 200)
        self.assertEqual(self.client.get(f"/portal/file/{self.secret.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/portal/update/commitment/{theirs.pk}/").status_code, 404)
        self.assertEqual(self.client.get("/portal/activity/").status_code, 403)
        report = self.report(m.ReportTemplate.objects.first())
        urls = ["/member/", f"/member/{self.member.pk}/", "/document/", f"/document/{shared.pk}/download/",
                "/search/?q=a", "/export-all/", "/results/", "/cii-view/", "/engagement-view/", "/timeline/",
                "/calendar/", "/gallery/", "/upload/", f"/report/{report.pk}/preview/",
                f"/report/{report.pk}/export/docx/", f"/meeting/{self.meeting.pk}/minutes/",
                f"/meeting/{self.meeting.pk}/ics/", "/retention/"]
        urls += [f"/{key}/export/" for key in ENTITIES]
        for url in urls:
            self.assertIn(self.client.get(url).status_code, (403, 404), url)
        self.assertEqual(self.client.get("/admin/core/member/").status_code, 302)  # to admin sign-in
        status = m.Commitment.STATUS[-1][0]
        self.client.post(f"/portal/update/commitment/{mine.pk}/", {"proposed_status": status, "note": "Done"})
        mine.refresh_from_db()
        self.assertNotEqual(mine.status, status)  # nothing changes before the Secretariat accepts
        update = m.PortalUpdate.objects.get()
        self.assertEqual(self.client.post(f"/member-update/{update.pk}/accept/").status_code, 403)
        self.login("team")
        self.client.post(f"/member-update/{update.pk}/accept/")
        mine.refresh_from_db()
        self.assertEqual(mine.status, status)
