import shutil
import tempfile
import time
import zipfile
from datetime import timedelta
from pathlib import Path

from django.contrib.auth.models import Group, User
from django.core.exceptions import ValidationError
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook

from . import models as m
from . import security
from .permissions import ADMIN, REVIEWER, TEAM
from .registry import ENTITIES

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA, SINGLE_USER=False)
class ForumTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    @classmethod
    def setUpTestData(cls):
        Path(MEDIA).mkdir(exist_ok=True)
        call_command("setup_forum", verbosity=0, stdout=open(Path(MEDIA) / "setup.log", "w"))
        cls.users = {}
        for key, group in [("admin", ADMIN), ("team", TEAM), ("reviewer", REVIEWER), ("nobody", None)]:
            user = User.objects.create_user(key, f"{key}@example.test")
            if group:
                user.groups.add(Group.objects.get(name=group))
            cls.users[key] = user
        today = timezone.localdate()
        cls.member = m.Member.objects.create(name="Acme Cement")
        cls.contact = m.Contact.objects.create(name="A Rao", member=cls.member, email="rao@example.test",
                                               consent="given")
        cls.meeting = m.Meeting.objects.create(title="Forum meeting", start=timezone.now() - timedelta(days=1))
        cls.work = m.Deliverable.objects.create(title="Toolkit", workstream=m.Workstream.objects.first(),
                                                due_date=today - timedelta(days=1), owner=cls.users["team"])
        cls.action = m.ActionItem.objects.create(description="Share data", meeting=cls.meeting,
                                                 owner_contact=cls.contact, member=cls.member,
                                                 due_date=today - timedelta(days=2))
        cls.secret = m.Document.objects.create(
            title="Closed door note", confidentiality="restricted", text="zebrafish",
            file=SimpleUploadedFile("note.txt", b"zebrafish"), meeting=cls.meeting)

    def login(self, who):
        user = self.users[who]
        self.client.force_login(user)
        device, _ = m.TwoFactor.objects.get_or_create(
            user=user, defaults={"secret": security.new_secret(), "confirmed": True})
        session = self.client.session
        session[security.SESSION_KEY] = security.marker(device)
        session.save()

    def test_every_screen_renders(self):
        self.login("admin")
        pk = {"member": self.member.pk, "contact": self.contact.pk, "meeting": self.meeting.pk,
              "deliverable": self.work.pk, "actionitem": self.action.pk, "document": self.secret.pk,
              "workstream": self.work.workstream_id}
        for key in ENTITIES:
            for name in ("list", "new", "export"):
                self.assertEqual(self.client.get(reverse(name, args=[key])).status_code, 200, f"{name} {key}")
        for key, value in pk.items():
            for name in ("detail", "edit", "delete"):
                self.assertEqual(self.client.get(reverse(name, args=[key, value])).status_code, 200, f"{name} {key}")
        for url in ["/", "/search/?q=share", "/timeline/", "/calendar/", "/calendar/?month=bad", "/gallery/",
                    "/upload/", "/export-all/", f"/meeting/{self.meeting.pk}/attendance/",
                    f"/meeting/{self.meeting.pk}/attendance/list/", f"/meeting/{self.meeting.pk}/minutes/",
                    f"/meeting/{self.meeting.pk}/ics/", f"/document/{self.secret.pk}/version/",
                    f"/contact/{self.contact.pk}/erase/", "/password/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_login_and_role_required(self):
        self.assertEqual(self.client.get("/member/").status_code, 302)
        self.login("nobody")
        self.assertEqual(self.client.get("/member/").status_code, 403)
        self.login("reviewer")
        self.assertEqual(self.client.get("/member/new/").status_code, 403)
        self.login("team")
        self.assertEqual(self.client.get(f"/member/{self.member.pk}/delete/").status_code, 403)
        self.assertEqual(self.client.get("/export-all/").status_code, 403)

    def test_restricted_documents_are_hidden_from_team(self):
        self.login("team")
        self.assertEqual(self.client.get(f"/document/{self.secret.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/document/{self.secret.pk}/download/").status_code, 404)
        for url in ["/search/?q=zebrafish", "/document/", f"/meeting/{self.meeting.pk}/", "/",
                    "/document/export/?format=csv"]:
            self.assertNotContains(self.client.get(url), "Closed door note")
        self.login("reviewer")
        self.assertContains(self.client.get("/search/?q=zebrafish"), "Closed door note")
        response = self.client.get(f"/document/{self.secret.pk}/download/")
        self.assertEqual(b"".join(response.streaming_content), b"zebrafish")
        self.assertIn("attachment", response["Content-Disposition"])

    def test_minutes_need_approval_before_circulation(self):
        m.Attendance.objects.create(meeting=self.meeting, contact=self.contact, attended=True)
        base = f"/meeting/{self.meeting.pk}/minutes/"
        self.login("team")
        self.assertContains(self.client.get(base), "Share data")
        self.client.post(base, {"minutes": "Agreed."})
        self.client.post(base + "circulate/", {"version": 1, "send": "on"})
        self.assertEqual(len(mail.outbox), 0)
        self.client.post(base + "submit/", {"version": 1})
        self.assertEqual(self.client.post(base + "approve/", {"version": 1}).status_code, 403)
        self.login("reviewer")
        self.client.post(base + "approve/", {"version": 1})
        self.login("team")
        self.client.post(base + "circulate/", {"version": 1, "send": "on"})
        self.assertEqual([x.to for x in mail.outbox], [["rao@example.test"]])
        self.assertEqual(m.MinutesCirculation.objects.get().version, 1)
        self.client.post(base, {"minutes": "Changed."})
        self.meeting.refresh_from_db()
        self.assertEqual((self.meeting.minutes_status, self.meeting.minutes_version), ("draft", 2))

    def test_attendance_invites_and_consent(self):
        self.login("team")
        base = f"/meeting/{self.meeting.pk}/"
        self.client.post(base + "attendance/", {"add": [self.contact.pk], "guests": "Guest One"})
        self.assertEqual(self.meeting.attendance.count(), 2)
        self.client.post(base + "invite/")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("BEGIN:VCALENDAR", mail.outbox[0].attachments[0][1])
        m.Contact.objects.filter(pk=self.contact.pk).update(consent="withdrawn")
        self.client.post(base + "invite/")
        self.assertEqual(len(mail.outbox), 1)

    def test_upload_search_versions_and_audit(self):
        self.login("team")
        self.client.post("/upload/", {"files": [SimpleUploadedFile("a.txt", b"quokka"),
                                                SimpleUploadedFile("b.txt", b"numbat")],
                                      "confidentiality": "internal", "date": "2026-01-01",
                                      "meeting": self.meeting.pk, "members": [self.member.pk]})
        doc = m.Document.objects.get(title="a")
        self.assertEqual(list(doc.members.all()), [self.member])
        self.assertContains(self.client.get("/search/?q=quokka"), "a (v1)")
        self.client.post(f"/document/{doc.pk}/version/", {
            "title": "a", "confidentiality": "internal", "date": "2026-02-01",
            "file": SimpleUploadedFile("a2.txt", b"v2")})
        second = m.Document.objects.get(version=2)
        self.assertEqual(second.series_id, doc.pk)
        self.login("reviewer")
        self.client.post(f"/document/{second.pk}/approve/")
        self.assertTrue(m.Document.objects.get(pk=second.pk).is_approved)
        self.assertTrue(m.AuditLog.objects.filter(action="approve", entity="document").exists())

    def test_rag_and_reminders(self):
        self.assertEqual(self.work.rag, "red")
        self.work.status = "completed"
        self.assertEqual(self.work.rag, "green")
        call_command("send_reminders", "--digest", stdout=open(Path(MEDIA) / "mail.log", "w"))
        recipients = {x.to[0] for x in mail.outbox}
        self.assertIn("rao@example.test", recipients)
        self.assertIn("team@example.test", recipients)

    def test_custom_field_and_safe_export(self):
        field = m.CustomField.objects.create(entity="member", label="CIN")
        self.login("team")
        self.client.post("/member/new/", {"name": "=HYPERLINK(1)", f"custom_{field.pk}": "L123"})
        body = self.client.get("/member/export/?format=csv").content.decode("utf-8-sig")
        self.assertIn("CIN", body)
        self.assertIn("L123", body)
        self.assertIn("'=HYPERLINK(1)", body)

    def test_erase_and_full_export(self):
        self.login("admin")
        self.client.post(f"/contact/{self.contact.pk}/erase/")
        self.contact.refresh_from_db()
        self.assertEqual((self.contact.email, self.contact.consent), ("", "withdrawn"))
        response = self.client.post("/export-all/")
        target = Path(MEDIA) / "export.zip"
        target.write_bytes(b"".join(response.streaming_content))
        with zipfile.ZipFile(target) as archive:
            names = archive.namelist()
            self.assertIn("data/member.csv", names)
            self.assertTrue(any(n.startswith("files/") for n in names))
            self.assertNotIn("password", archive.read("data/user.csv").decode("utf-8-sig").splitlines()[0])
            self.assertNotIn("data/twofactor.csv", names)

    def test_import_is_all_or_nothing(self):
        book = Workbook()
        book.active.append(["Company name", "Sector", "Date of joining"])
        book.active.append(["Beta Steel", "Industry", "05/03/2025"])
        book.active.append(["Gamma", "No such sector", ""])
        path = Path(MEDIA) / "members.xlsx"
        book.save(path)
        log = open(Path(MEDIA) / "import.log", "w")
        with self.assertRaises(Exception):
            call_command("import_data", "member", str(path), "--commit", stdout=log)
        self.assertFalse(m.Member.objects.filter(name="Beta Steel").exists())
        call_command("import_data", "member", str(path), "--commit", "--create-lists", stdout=log)
        self.assertEqual(str(m.Member.objects.get(name="Beta Steel").date_joined), "2025-03-05")

    def test_totp_matches_rfc_6238(self):
        secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"  # RFC test key
        self.assertEqual(security.totp(secret, 59 // 30), "287082")
        self.assertEqual(security.totp(secret, 1111111109 // 30), "081804")

    def password_user(self):
        user = self.users["team"]
        user.set_password("a-test-only-passphrase")
        user.save()
        return user

    def sign_in(self, password="a-test-only-passphrase"):
        return self.client.post("/login/", {"username": "team", "password": password})

    def test_lockout_after_five_wrong_passwords(self):
        self.password_user()
        for _ in range(5):
            self.sign_in("wrong")
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertEqual(self.sign_in().status_code, 200)  # right password, still locked
        self.assertNotIn("_auth_user_id", self.client.session)
        m.LoginThrottle.objects.update(locked_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.sign_in().status_code, 302)

    def test_two_factor_enrol_verify_and_recovery(self):
        user = self.password_user()
        self.sign_in()
        self.assertTrue(self.client.get("/member/")["Location"].startswith("/2fa/setup/"))
        self.assertTrue(self.client.get("/admin/")["Location"].startswith("/2fa/setup/"))
        self.assertContains(self.client.get("/2fa/setup/"), "setup key")
        device = m.TwoFactor.objects.get(user=user)
        code = security.totp(device.secret, int(time.time()) // 30)
        response = self.client.post("/2fa/setup/", {"code": code})
        recovery = response.context["codes"][0]
        self.assertEqual(self.client.get("/member/").status_code, 200)

        self.client.post("/logout/")
        self.sign_in()
        self.assertTrue(self.client.get("/member/")["Location"].startswith("/2fa/verify/"))
        self.client.post("/2fa/verify/", {"code": code})  # an app code works only once
        self.assertEqual(self.client.get("/member/").status_code, 302)
        response = self.client.post("/2fa/verify/", {"code": recovery, "next": "https://evil.example/"})
        self.assertEqual(response["Location"], "/")
        self.assertEqual(self.client.get("/member/").status_code, 200)

        self.client.post("/logout/")
        self.sign_in()
        self.client.post("/2fa/verify/", {"code": recovery})  # so does a recovery code
        self.assertEqual(self.client.get("/member/").status_code, 302)

        call_command("reset_2fa", "team", stdout=open(Path(MEDIA) / "reset.log", "w"))
        self.assertTrue(self.client.get("/member/")["Location"].startswith("/2fa/setup/"))

    def test_wrong_codes_lock_even_with_the_password(self):
        user = self.password_user()
        m.TwoFactor.objects.create(user=user, secret=security.new_secret(), confirmed=True)
        self.sign_in()
        for _ in range(5):
            self.client.post("/2fa/verify/", {"code": "abc"})
        self.sign_in()  # signing in again must not reset the counter
        device = m.TwoFactor.objects.get(user=user)
        code = security.totp(device.secret, int(time.time()) // 30)
        self.assertContains(self.client.post("/2fa/verify/", {"code": code}), "Too many wrong attempts")


    def test_workplan_hierarchy_rejects_loops(self):
        child = m.Deliverable(title="Chapter 1", workstream=self.work.workstream, parent=self.work)
        child.full_clean()
        child.save()
        self.work.parent = child
        with self.assertRaises(ValidationError):
            self.work.full_clean()
        other = m.Workstream.objects.exclude(pk=self.work.workstream_id).first()
        with self.assertRaises(ValidationError):
            m.Deliverable(title="x", workstream=other, parent=child).full_clean()
        self.login("team")
        self.assertContains(self.client.get(f"/deliverable/{self.work.pk}/"), "Sub-items")
        self.assertContains(self.client.get("/timeline/?format=csv"), "Chapter 1")

    def test_history_keeps_old_values_and_erasure_removes_personal_ones(self):
        self.login("team")
        self.client.post(f"/deliverable/{self.work.pk}/edit/", {
            "title": "Toolkit v2", "kind": "deliverable", "workstream": self.work.workstream_id,
            "status": "in_progress", "percent_complete": 40, "final_file": ""})
        detail = m.AuditLog.objects.get(action="edit", entity="deliverable").detail
        self.assertIn("Title: Toolkit \u2192 Toolkit v2", detail)
        self.assertIn("Status: Not started \u2192 In progress", detail)
        self.assertContains(self.client.get(f"/deliverable/{self.work.pk}/"), "Toolkit \u2192 Toolkit v2")

        self.client.post(f"/contact/{self.contact.pk}/edit/", {
            "name": "A Rao", "member": self.member.pk, "email": "new@example.test", "consent": "given"})
        self.client.post(f"/meeting/{self.meeting.pk}/attendance/", {"add": [self.contact.pk]})
        self.login("admin")
        self.client.post(f"/contact/{self.contact.pk}/erase/")
        everything = " ".join(f"{x.label} {x.detail}" for x in m.AuditLog.objects.all())
        for personal in ("A Rao", "new@example.test", "rao@example.test"):
            self.assertNotIn(personal, everything)

    def test_every_view_exports(self):
        self.login("team")
        for url in ["/dashboard/export/", "/timeline/?format=xlsx", "/calendar/?format=csv",
                    f"/member/{self.member.pk}/participation/", "/search/?q=share&format=xlsx",
                    f"/actionitem/export/?parent=member&id={self.member.pk}&format=csv"]:
            response = self.client.get(url)
            self.assertIn("attachment", response.get("Content-Disposition", ""), url)
        self.assertEqual(self.client.get(f"/contact/export/?parent=meeting&id={self.meeting.pk}").status_code, 404)
        body = self.client.get(f"/document/export/?parent=meeting&id={self.meeting.pk}&format=csv")
        self.assertNotContains(body, "Closed door note")

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.filebased.EmailBackend",
                       EMAIL_FILE_PATH=Path(MEDIA) / "outbox")
    def test_unsent_mail_is_not_reported_as_sent(self):
        m.Attendance.objects.create(meeting=self.meeting, contact=self.contact)
        m.Meeting.objects.filter(pk=self.meeting.pk).update(minutes="Agreed.", minutes_status="approved",
                                                            minutes_version=1)
        self.login("team")
        base = f"/meeting/{self.meeting.pk}/"
        self.assertContains(self.client.post(base + "invite/", follow=True), "nothing was sent")
        self.assertContains(self.client.post(base + "minutes/circulate/", {"version": 1, "send": "on"}, follow=True),
                            "Not recorded as circulated")
        self.assertFalse(m.MinutesCirculation.objects.exists())
        self.client.post(base + "minutes/circulate/", {"version": 1})
        self.assertEqual(m.MinutesCirculation.objects.count(), 1)


@override_settings(SINGLE_USER=False)
class CertificateTests(TestCase):
    def test_server_certificate_is_trusted_through_the_ca_only(self):
        import socket
        import ssl
        import threading

        import serve

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            serve.make_certificate(folder, ["localhost"], ["127.0.0.1"])
            self.assertEqual(serve.certificate_problems(folder, ["localhost"], ["127.0.0.1"]), [])
            self.assertTrue(serve.certificate_problems(folder, ["localhost"], ["10.1.2.3"]))
            self.assertEqual(sorted(p.name for p in folder.iterdir()),
                             ["forum-ca.crt", "server.crt", "server.key"])  # no CA key on disk

            server = serve.build_server("127.0.0.1", 0, folder)
            server.prepare()
            thread = threading.Thread(target=server.serve, daemon=True)
            thread.start()
            try:
                port = server.bind_addr[1]

                def get(context):
                    with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
                        with context.wrap_socket(raw, server_hostname="localhost") as tls:
                            request = ["GET /login/ HTTP/1.1", "Host: localhost", "Connection: close", "", ""]
                            tls.sendall((chr(13) + chr(10)).join(request).encode())
                            return b"".join(iter(lambda: tls.recv(65536), b""))

                reply = get(ssl.create_default_context(cafile=str(folder / "forum-ca.crt")))
                self.assertTrue(reply.startswith(b"HTTP/1.1 200"), reply[:200])
                with self.assertRaises(ssl.SSLCertVerificationError):
                    get(ssl.create_default_context())
            finally:
                server.stop()
                thread.join(timeout=10)


@override_settings(SINGLE_USER=True)
class SingleUserTests(TestCase):
    def test_opens_without_sign_in_on_this_computer_only(self):
        for url in ["/", "/member/new/", "/admin/", "/export-all/"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)
        self.assertNotContains(self.client.get("/"), "Sign out")
        self.assertEqual(self.client.get("/login/")["Location"], "/")
        self.client.post("/member/new/", {"name": "Solo Ltd"})
        self.assertEqual(m.Member.objects.get().created_by.username, "owner")
        self.assertFalse(User.objects.get(username="owner").has_usable_password())
        for url in ["/", "/admin/", "/login/"]:
            self.assertEqual(self.client.get(url, REMOTE_ADDR="192.168.1.20").status_code, 403, url)
