"""Settings for a locally hosted, internal installation."""
import os
import secrets
import socket
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
# All records, files and backups live here. Keep it on an encrypted disk.
DATA_DIR = Path(os.environ.get("FORUM_DATA_DIR", BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

_key = DATA_DIR / "secret_key"
if not _key.exists():
    _key.write_text(secrets.token_urlsafe(50))
SECRET_KEY = _key.read_text().strip()

DEBUG = os.environ.get("FORUM_DEBUG") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", socket.gethostname(), socket.gethostname().lower()]
ALLOWED_HOSTS += [h for h in os.environ.get("FORUM_HOSTS", "").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "core",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.single_user.SingleUserMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "core.security.TwoFactorMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
        "core.permissions.context",
        "core.purposes.context",
    ]},
}]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATA_DIR / "forum.sqlite3",
                         "OPTIONS": {"timeout": 20, "init_command": "PRAGMA journal_mode=WAL"}}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
# One person on their own computer: no sign-in, local connections only. serve.py (network mode) requires sign-in.
SINGLE_USER = os.environ.get("FORUM_REQUIRE_LOGIN") != "1"
AUTHENTICATION_BACKENDS = ["core.security.ThrottledBackend"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
LANGUAGE_CODE = "en-gb"
TIME_ZONE = "Asia/Kolkata"
USE_TZ = True
STATIC_URL = "/static/"
MEDIA_ROOT = DATA_DIR / "files"  # never served directly; downloads are permission checked
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_AGE = 8 * 60 * 60
X_FRAME_OPTIONS = "DENY"
# Set by serve.py: cookies are then only ever sent over the encrypted connection.
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.environ.get("FORUM_HTTPS") == "1"

# Email. Without FORUM_SMTP_HOST, messages are written to data/outbox instead of being sent.
if os.environ.get("FORUM_SMTP_HOST"):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = os.environ["FORUM_SMTP_HOST"]
    EMAIL_PORT = int(os.environ.get("FORUM_SMTP_PORT", 587))
    EMAIL_HOST_USER = os.environ.get("FORUM_SMTP_USER", "")
    EMAIL_HOST_PASSWORD = os.environ.get("FORUM_SMTP_PASSWORD", "")
    EMAIL_USE_TLS = True
else:
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    EMAIL_FILE_PATH = DATA_DIR / "outbox"
DEFAULT_FROM_EMAIL = os.environ.get("FORUM_FROM_EMAIL", "secretariat@localhost")
