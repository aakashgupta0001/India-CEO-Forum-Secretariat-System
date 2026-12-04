"""Create roles and the starting lists from Annex B. Safe to run again."""
from django.apps import apps
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand

from core import models as m
from core.permissions import ADMIN, REVIEWER, TEAM
from core.seed import seed

LISTS = {
    "sector": ["Construction", "Industry", "Transport", "Energy", "Waste and open burning", "Other"],
    "membership_status": ["Identified", "Approached", "In discussion", "Joined", "Declined"],
    "meeting_type": ["Forum meeting", "Working group", "Roundtable", "Workshop", "Launch", "Bilateral meeting",
                     "Government meeting", "Site visit"],
    "document_type": ["Minutes", "Agenda", "Presentation", "Report", "Policy brief", "Toolkit", "Guidance",
                      "Letter", "Press release", "Social media post", "Photograph", "Video", "Recording",
                      "Attendance sheet", "Background note"],
    "requirement_source": ["Workplan", "Grant agreement", "Leadership request", "Member request"],
    "contribution_type": ["Pilot hosted", "Data shared", "Case study", "Speaking role", "Sponsorship",
                          "Media mention", "Submission", "Consultation", "Working group"],
    "stakeholder_type": ["Commission", "Central board", "Ministry", "State pollution control board",
                         "Urban local body", "Development partner", "Research institution"],
    "engagement_type": ["Meeting", "Submission", "Representation", "Consultation", "Invitation", "Letter"],
}
WORKSTREAMS = ["Forum meetings and governance", "Clean Construction Charter (3C) and certification",
               "Sector guidance and SOP toolkits", "City and cluster engagement",
               "Policy engagement and representations", "Knowledge partnerships", "Communications and events"]


class Command(BaseCommand):
    help = "Create roles, list values and workstreams."

    def handle(self, **options):
        admin_group = Group.objects.get_or_create(name=ADMIN)[0]
        Group.objects.get_or_create(name=TEAM)
        Group.objects.get_or_create(name=REVIEWER)
        wanted = []
        for app, model, actions in [
            ("core", "lookup", ["add", "change", "delete", "view"]),
            ("core", "customfield", ["add", "change", "view"]),
            ("core", "statusvalue", ["add", "change", "view"]),
            ("auth", "user", ["add", "change", "view"]),
            ("core", "auditlog", ["view"]),
            ("admin", "logentry", ["view"]),
        ]:
            wanted += Permission.objects.filter(content_type__app_label=app,
                                                codename__in=[f"{a}_{model}" for a in actions])
        admin_group.permissions.set(wanted)
        for category, names in LISTS.items():
            for order, name in enumerate(names):
                m.Lookup.objects.get_or_create(category=category, name=name, defaults={"order": order})
        for name in WORKSTREAMS:
            m.Workstream.objects.get_or_create(name=name)
        seed(apps.get_model, Group)
        self.stdout.write("Roles, lists and workstreams are ready.")
