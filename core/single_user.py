"""No sign-in for one person on their own computer. Network mode (serve.py) turns sign-in back on."""
import ipaddress

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.http import HttpResponseForbidden
from django.shortcuts import redirect

from .permissions import ADMIN


def from_this_computer(request):
    try:
        return ipaddress.ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
    except ValueError:
        return False


def owner():
    """The account that records are saved under. It has no password unless one is set."""
    users = get_user_model().objects
    user = users.filter(is_superuser=True, is_active=True).order_by("pk").first()
    if not user:
        user, _ = users.get_or_create(username="owner")
        user.is_superuser = user.is_staff = user.is_active = True
        user.set_unusable_password()
        user.save()
        group = Group.objects.filter(name=ADMIN).first()  # so reminders and the digest reach the owner
        if group:
            user.groups.add(group)
    return user


class SingleUserMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if settings.SINGLE_USER:
            if not from_this_computer(request):
                return HttpResponseForbidden("This system only accepts connections from its own computer.")
            if request.path in ("/login/", "/logout/", "/admin/login/", "/admin/logout/"):
                return redirect("/")
            request.user = owner()
        return self.get_response(request)
