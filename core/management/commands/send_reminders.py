"""Run daily; add --digest on the weekly run (Mondays)."""
import json
import os
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.core.management.base import BaseCommand
from django.utils import timezone

from core import models as m
from core.reports import new_submissions, pending_approvals
from core.permissions import ADMIN, REVIEWER, TEAM

SOON = 3


def line(title, due, today):
    when = f"overdue since {due:%d %b}" if due < today else f"due {due:%d %b}"
    return f"- {title} ({when})"


def emails(*groups):
    users = get_user_model().objects.filter(is_active=True, groups__name__in=groups).exclude(email="")
    return sorted(set(users.values_list("email", flat=True)))


class Command(BaseCommand):
    help = "Email due, overdue and pending-approval notices."

    def add_arguments(self, parser):
        parser.add_argument("--digest", action="store_true", help="also send the weekly Secretariat digest")

    def send(self, subject, body, recipients):
        for address in recipients:
            send_mail(subject, body, None, [address])
            self.sent += 1

    def handle(self, **options):
        self.sent = 0
        today = timezone.localdate()
        horizon = today + timedelta(days=SOON)
        actions = m.ActionItem.objects.exclude(status__in=m.ActionItem.CLOSED).select_related(
            "owner", "owner_contact")
        work = m.Deliverable.objects.exclude(status__in=["completed", "on_hold"]).select_related("owner")

        personal = {}
        for a in actions.filter(due_date__lte=horizon):
            if a.owner and a.owner.is_active and a.owner.email:
                address = a.owner.email
            elif a.owner_contact and a.owner_contact.email and a.owner_contact.consent == "given":
                address = a.owner_contact.email  # external owners only with recorded consent
            else:
                continue
            personal.setdefault(address, []).append(line(a.description, a.due_date, today))
        for d in work.filter(due_date__lte=horizon):
            if d.owner and d.owner.is_active and d.owner.email:
                personal.setdefault(d.owner.email, []).append(line(d.title, d.due_date, today))
        for address, lines in personal.items():
            self.send("Reminder: your due and overdue items", "\n".join(lines), [address])

        pending = [f"- {x}" for x in pending_approvals()]
        if pending:
            self.send("Pending approvals", "\n".join(pending), emails(REVIEWER, ADMIN))

        if options["digest"]:
            def block(heading, lines):
                return f"{heading}\n" + ("\n".join(lines) or "- none")

            body = "\n\n".join([
                block("Upcoming deadlines (14 days)", [
                    line(d.title, d.due_date, today)
                    for d in work.filter(due_date__range=(today, today + timedelta(days=14)))]),
                block("Overdue actions", [line(a.description, a.due_date, today)
                                          for a in actions.filter(due_date__lt=today)]),
                block("Overdue deliverables", [line(d.title, d.due_date, today)
                                               for d in work.filter(due_date__lt=today)]),
                block("Open actions", [f"- {a.description}" for a in actions]),
                block("Pending approvals", pending),
                block("New submissions (7 days)",
                      [f"- {x}" for x in new_submissions(today - timedelta(days=7), today)]),
            ])
            self.send(f"Secretariat weekly digest, {today:%d %B %Y}", body, emails(ADMIN, TEAM))
        # focal points who were asked a week or more ago and have submitted nothing since
        for point in m.FocalPoint.objects.filter(active=True, last_requested__lte=today - timedelta(days=7)):
            if not m.CiiActivity.objects.filter(vertical=point.vertical,
                                                created_at__date__gte=point.last_requested).exists():
                self.send("Reminder: clean-air activities", "We are still waiting for your office's clean-air "
                                                            "activities for the next report.", [point.email])
                point.last_requested = today
                point.save(update_fields=["last_requested"])
        teams = os.environ.get("FORUM_TEAMS_WEBHOOK", "")
        if teams.startswith("https://"):  # counts only: no names or titles leave the system
            text = (f"Forum Secretariat: {actions.filter(due_date__lt=today).count()} overdue action(s), "
                    f"{work.filter(due_date__lt=today).count()} overdue deliverable(s), {len(pending)} pending approval(s).")
            request = urllib.request.Request(teams, json.dumps({"text": text}).encode(),
                                             {"Content-Type": "application/json"})
            urllib.request.urlopen(request, timeout=15).close()
        if settings.EMAIL_BACKEND.endswith("filebased.EmailBackend"):
            self.stdout.write(f"Email is not set up: {self.sent} message(s) saved to the outbox, none sent")
        else:
            self.stdout.write(f"{self.sent} message(s) sent")
