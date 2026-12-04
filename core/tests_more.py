"""Added statuses, letter approval, attendance import and CII templates."""
import io
import zipfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from . import models as m
from . import office, reports
from .attendance_import import parse
from .forms import form_for
from . import tests
from .tests_extra import texts

TEAMS = ("1. Summary\nMeeting title\tReview\n\n2. Participants\nName\tFirst Join\tEmail\n"
         "A Rao (Guest)\t10:00\tRAO@example.test\nA Rao\t10:30\trao@example.test\nNew Person\t10:01\tnew@x.test\n\n"
         "3. In-Meeting Activities\nName\tJoin Time\nIgnored\t1\n").encode("utf-16")


class MoreTests(tests.ForumTests):
    locals().update({name: None for name in dir(tests.ForumTests) if name.startswith("test_")})

    def test_added_status_behaves_as_its_base(self):
        added = m.StatusValue.objects.create(entity="actionitem", label="Waiting for member", behaves_as="in_progress")
        data = {"description": "Share data", "status": f"x{added.pk}", "due_date": str(self.action.due_date)}
        form = form_for(m.ActionItem)(data, instance=self.action, user=self.users["admin"])
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.action.refresh_from_db()
        self.assertEqual((self.action.status, self.action.get_status_display(), self.action.overdue),
                         ("in_progress", "Waiting for member", True))
        self.login("admin")
        for url in ("/actionitem/", f"/actionitem/{self.action.pk}/", f"/actionitem/{self.action.pk}/edit/"):
            self.assertContains(self.client.get(url), "Waiting for member")
        self.action.status = "done"
        self.action.save(update_fields=["status"])
        self.action.refresh_from_db()
        self.assertEqual((self.action.status_extra, self.action.get_status_display()), (None, "Done"))

    def test_administrator_can_add_a_status_in_settings(self):
        self.login("admin")
        self.users["admin"].is_staff = True
        self.users["admin"].save()
        response = self.client.post("/admin/core/statusvalue/add/", {
            "label": "With legal", "counts_as": "deliverable:under_review", "order": 0, "active": "on"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(m.StatusValue.objects.get().behaves_as, "under_review")

    def test_outgoing_letters_need_approval(self):
        letter = m.Engagement.objects.create(subject="Letter to CAQM", direction="out")
        incoming = m.Engagement.objects.create(subject="Reply", direction="in")
        self.assertEqual(incoming.get_approval_display(), "Not needed")
        self.login("team")
        self.assertEqual(self.client.post(f"/approval/engagement/{incoming.pk}/submit/").status_code, 404)
        self.client.post(f"/approval/engagement/{letter.pk}/submit/")
        self.assertIn("Outgoing letter: Letter to CAQM", reports.pending_approvals())
        self.assertEqual(self.client.post(f"/approval/engagement/{letter.pk}/approve/").status_code, 403)
        self.login("reviewer")
        self.client.post(f"/approval/engagement/{letter.pk}/approve/")
        self.login("team")
        data = {"subject": "Letter to CAQM", "direction": "out", "date": str(letter.date),
                "response_status": "awaited",
                "initial-date": str(letter.date)}
        self.client.post(f"/engagement/{letter.pk}/edit/", data)
        letter.refresh_from_db()
        self.assertEqual((letter.response_status, letter.approval), ("awaited", "approved"))
        data["subject"] = "Changed letter"
        self.client.post(f"/engagement/{letter.pk}/edit/", data)
        letter.refresh_from_db()
        self.assertEqual(letter.approval, "draft")

    def test_attendance_import(self):
        self.assertEqual(parse(TEAMS), [("A Rao", "rao@example.test"), ("New Person", "new@x.test")])
        self.assertEqual(parse(b"Name (Original Name),User Email,Duration\nZed,z@x.test,5\n"), [("Zed", "z@x.test")])
        self.assertEqual(parse(b"nothing here"), [])
        self.login("team")
        url = f"/meeting/{self.meeting.pk}/attendance/import/"
        page = self.client.post(url, {"file": SimpleUploadedFile("a.csv", TEAMS)})
        self.assertContains(page, f"c{self.contact.pk}")
        self.assertFalse(self.meeting.attendance.exists())  # nothing before confirmation
        for _ in range(2):
            self.client.post(url, {"confirm": "1", "person": [f"c{self.contact.pk}", "gNew Person"]})
        self.assertEqual(self.meeting.attendance.filter(attended=True).count(), 2)
        self.login("reviewer")
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_excel_and_powerpoint_templates(self):
        book = Workbook()
        book.active["A1"] = "CII heading"
        sheet = io.BytesIO()
        book.save(sheet)
        slides = office.pptx([("h1", "Sample slide"), ("p", "sample only text")])
        template = m.ReportTemplate.objects.first()
        template.xlsx_file = SimpleUploadedFile("cii.xlsx", sheet.getvalue())
        template.pptx_file = SimpleUploadedFile("cii.pptx", slides)
        template.full_clean()
        template.save()
        report = m.Report.objects.create(title="R", template=template, period_start="2026-01-01",
                                         period_end="2026-12-31", content="# Heading\\n=1+1\\n- point")
        report.content = "# Heading\n=1+1\n- point"
        report.save()
        self.login("team")
        data = self.client.get(f"/report/{report.pk}/export/xlsx/").content
        values = [c.value for row in load_workbook(io.BytesIO(data)).active.iter_rows() for c in row]
        self.assertEqual(values[0], "CII heading")
        self.assertIn("Heading", values)
        self.assertIn("'=1+1", values)  # never a live formula
        data = self.client.get(f"/report/{report.pk}/export/pptx/").content
        text = texts(data)
        self.assertIn("point", text)
        self.assertNotIn("sample only text", text)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.assertEqual(len(z.namelist()), len(set(z.namelist())))

    def build(self, name, **extra):
        today = timezone.localdate()
        report = m.Report(title="t", template=m.ReportTemplate.objects.get(name=name),
                          period_start=today - timedelta(days=30), period_end=today, **extra)
        return reports.generate(report)

    def test_overdue_work_that_never_started_is_reported(self):
        workstream = self.work.workstream
        today = timezone.localdate()
        m.Deliverable.objects.create(title="Old unstarted", workstream=workstream, due_date=today - timedelta(days=90))
        m.Deliverable.objects.create(title="No date yet", workstream=workstream)
        m.Deliverable.objects.create(title="Long finished", workstream=workstream, status="completed",
                                     due_date=today - timedelta(days=90))
        for name in ("Monthly update", "Quarterly progress report", "Pre-meeting brief"):
            text = self.build(name)
            self.assertIn("Old unstarted", text, name)
            self.assertIn("No date yet", text, name)
            self.assertNotIn("Long finished", text, name)
        self.assertIn("Old unstarted: late", self.build("Quarterly progress report"))

    def test_newsletter_lists_only_knowledge_products(self):
        for title, kind in (("New toolkit", "Toolkit"), ("A letter", "Letter"), ("Sheet", "Attendance sheet")):
            m.Document.objects.create(title=title, confidentiality="shareable", external_link="https://example.test/k",
                                      document_type=m.Lookup.objects.get(category="document_type", name=kind))
        text = self.build("Member newsletter")
        self.assertIn("New toolkit", text)
        self.assertNotIn("A letter", text)
        self.assertNotIn("Sheet", text)

    def test_contributions_follow_city_and_workstream(self):
        workstream = self.work.workstream
        m.Contribution.objects.create(member=self.member, description="In Pune", city="Pune", workstream=workstream)
        m.Contribution.objects.create(member=self.member, description="Untagged")
        name = "Consolidated activity report"
        self.assertIn("Untagged", self.build(name))
        for extra in ({"city": "pune"}, {"workstream": workstream}):
            text = self.build(name, **extra)
            self.assertIn("In Pune", text)
            self.assertNotIn("Untagged", text)

    def test_gallery_and_archive_list_export(self):
        m.Document.objects.create(title="Stage photo", file=SimpleUploadedFile("s.jpg", b"x"))
        m.Document.objects.create(title="Private photo", confidentiality="restricted",
                                  file=SimpleUploadedFile("p.jpg", b"x"))
        self.login("team")
        text = self.client.get("/gallery/?format=csv").content.decode("utf-8-sig")
        self.assertIn("Stage photo", text)
        self.assertNotIn("Private photo", text)
        self.assertEqual(self.client.get("/retention/?format=csv").status_code, 403)
        self.login("admin")
        for url in ("/retention/?format=csv", "/retention/?format=xlsx", "/gallery/?format=xlsx"):
            self.assertIn("attachment", self.client.get(url)["Content-Disposition"], url)
