"""Sign-in lock-out and two-factor authentication (TOTP, RFC 6238)."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
from datetime import timedelta
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.signals import user_logged_in, user_login_failed
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.dispatch import receiver
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme

from . import models as m
from .services import audit

MAX_FAILURES = 5
LOCK_FOR = timedelta(minutes=15)
SESSION_KEY = "two_factor"
STEP = 30
LOCKED_TEXT = f"Too many wrong attempts. Wait {LOCK_FOR.seconds // 60} minutes and try again."


# ---- lock-out -------------------------------------------------------------------

def throttle_key(request, username):
    address = request.META.get("REMOTE_ADDR", "") if request else ""
    return f"{str(username).strip().lower()[:150]}|{address}"


def is_locked(key):
    return m.LoginThrottle.objects.filter(key=key, locked_until__gt=timezone.now()).exists()


def record_failure(key):
    with transaction.atomic():
        entry, _ = m.LoginThrottle.objects.select_for_update().get_or_create(key=key)
        now = timezone.now()
        if entry.locked_until and entry.locked_until > now:
            return
        if entry.locked_until or now - entry.updated_at > LOCK_FOR:
            entry.failures, entry.locked_until = 0, None  # old failures expire
        entry.failures += 1
        if entry.failures >= MAX_FAILURES:
            entry.locked_until = now + LOCK_FOR
            audit(None, "lockout", entity="user", detail=key)
        entry.save()


def clear_failures(key):
    m.LoginThrottle.objects.filter(key=key).delete()


class ThrottledBackend(ModelBackend):
    """Covers every password sign-in, including the Settings screens."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is not None and is_locked(throttle_key(request, username)):
            raise PermissionDenied
        return super().authenticate(request, username=username, password=password, **kwargs)


@receiver(user_login_failed)
def on_failure(sender, credentials, request=None, **kwargs):
    if credentials.get("username") is not None:
        record_failure(throttle_key(request, credentials["username"]))


@receiver(user_logged_in)
def on_success(sender, request, user, **kwargs):
    # With two-factor on, the counter is cleared only after the code is accepted.
    if not m.TwoFactor.objects.filter(user=user, confirmed=True).exists():
        clear_failures(throttle_key(request, user.get_username()))


# ---- one-time codes -------------------------------------------------------------

def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode()


def totp(secret, counter):
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{number % 1_000_000:06d}"


def hash_code(code):
    return hashlib.sha256(code.encode()).hexdigest()


def accept_code(device, code, allow_recovery=True):
    """True once per code: an app code (30 s either side) or an unused recovery code."""
    code = code.replace(" ", "").replace("-", "").lower()
    if len(code) == 6 and code.isdigit():
        now = int(time.time()) // STEP
        for counter in (now - 1, now, now + 1):
            if counter > device.last_counter and hmac.compare_digest(totp(device.secret, counter), code):
                # conditional update so the same code cannot be used twice at once
                return bool(m.TwoFactor.objects.filter(pk=device.pk, last_counter__lt=counter)
                            .update(last_counter=counter))
        return False
    if allow_recovery and hash_code(code) in device.recovery_codes:
        device.recovery_codes.remove(hash_code(code))
        device.save(update_fields=["recovery_codes"])
        audit(device.user, "recovery-code", entity="user", detail=f"{len(device.recovery_codes)} left")
        return True
    return False


# ---- screens --------------------------------------------------------------------

def marker(device):
    return f"{device.user_id}:{device.pk}"  # a reset creates a new pk, which ends old sessions


class TwoFactorMiddleware:
    OPEN = {"login", "logout", "two_factor_setup", "two_factor_verify"}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        user = request.user
        match = request.resolver_match
        if settings.SINGLE_USER or not user.is_authenticated or match.view_name in self.OPEN or match.view_name == "admin:logout" \
                or request.path.startswith("/static/"):
            return None
        device = m.TwoFactor.objects.filter(user=user, confirmed=True).first()
        if device and request.session.get(SESSION_KEY) == marker(device):
            return None
        target = "two_factor_verify" if device else "two_factor_setup"
        response = redirect(target)
        response["Location"] += "?" + urlencode({"next": request.get_full_path()})
        return response


def destination(request):
    target = request.POST.get("next") or request.GET.get("next") or "/"
    safe = url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure())
    return target if safe else "/"


def finish(request, device):
    request.session.cycle_key()
    request.session[SESSION_KEY] = marker(device)
    clear_failures(throttle_key(request, request.user.get_username()))


def check_code(request, device, allow_recovery=True):
    """Returns an error message, or None when the code is accepted."""
    key = throttle_key(request, request.user.get_username())
    if is_locked(key):
        return LOCKED_TEXT
    if accept_code(device, request.POST.get("code", ""), allow_recovery):
        return None
    record_failure(key)
    return LOCKED_TEXT if is_locked(key) else "That code is not right. Check the app and try the current code."


def verify(request):
    device = m.TwoFactor.objects.filter(user=request.user, confirmed=True).first()
    if not device:
        return redirect("two_factor_setup")
    error = None
    if request.method == "POST":
        error = check_code(request, device)
        if not error:
            finish(request, device)
            return redirect(destination(request))
    return render(request, "registration/two_factor_verify.html",
                  {"error": error, "next": destination(request), "hide_nav": True})


def setup(request):
    device, _ = m.TwoFactor.objects.get_or_create(user=request.user, defaults={"secret": new_secret()})
    if device.confirmed:
        return redirect("two_factor_verify")
    error = None
    if request.method == "POST":
        error = check_code(request, device, allow_recovery=False)
        if not error:
            codes = [secrets.token_hex(5) for _ in range(8)]
            device.confirmed = True
            device.recovery_codes = [hash_code(c) for c in codes]
            device.save(update_fields=["confirmed", "recovery_codes"])
            finish(request, device)
            audit(request.user, "2fa-enrol", entity="user")
            messages.success(request, "Two-factor authentication is on.")
            return render(request, "registration/recovery_codes.html", {
                "codes": [f"{c[:5]}-{c[5:]}" for c in codes], "next": destination(request), "hide_nav": True})
    name = quote(request.user.get_username())
    return render(request, "registration/two_factor_setup.html", {
        "error": error, "next": destination(request), "hide_nav": True,
        "secret": " ".join(device.secret[i:i + 4] for i in range(0, len(device.secret), 4)),
        "uri": f"otpauth://totp/Forum%20Secretariat:{name}?secret={device.secret}&issuer=Forum%20Secretariat"})
