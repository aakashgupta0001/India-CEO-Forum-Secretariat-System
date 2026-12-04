"""For an administrator who has lost both the phone and the recovery codes."""
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from core import models as m
from core.services import audit


class Command(BaseCommand):
    help = "Reset two-factor enrolment and any sign-in lock for a user."

    def add_arguments(self, parser):
        parser.add_argument("username")

    def handle(self, username, **options):
        user = get_user_model().objects.filter(username=username).first()
        if not user:
            raise CommandError(f"No user called {username}")
        m.TwoFactor.objects.filter(user=user).delete()
        m.LoginThrottle.objects.filter(key__startswith=f"{username.lower()}|").delete()
        audit(None, "2fa-reset", entity="user", detail=username)
        self.stdout.write(f"{username} will set up two-factor again at next sign-in.")
