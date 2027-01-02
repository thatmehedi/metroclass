"""Shared Django settings for MetroClass (used by local.py and production.py)."""

import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

# BASE_DIR points to the project root (one level above metroclass/settings/).
BASE_DIR = Path(__file__).resolve().parent.parent.parent


def _load_dotenv(env_path):
    """Load key=value pairs from .env without requiring extra packages."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env_list(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return list(default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def parse_database_url(database_url, base_dir=BASE_DIR):
    """Parse DATABASE_URL (PostgreSQL or SQLite) using Python stdlib only.

    Falls back to local SQLite when DATABASE_URL is not set (e.g. local dev or
    PythonAnywhere free tier, which does not include PostgreSQL).
    """
    url = (database_url or "").strip()
    if not url:
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": base_dir / "db.sqlite3",
        }

    parsed = urlparse(url)
    scheme = (parsed.scheme or "").lower()

    if scheme in ("postgres", "postgresql", "pgsql"):
        cfg = {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote((parsed.path or "").lstrip("/")),
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname or "localhost",
            "PORT": str(parsed.port or 5432),
            "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        }
        qs = parse_qs(parsed.query)
        if "sslmode" in qs and qs["sslmode"]:
            cfg["OPTIONS"] = {"sslmode": qs["sslmode"][0]}
        return cfg

    if scheme == "sqlite":
        path = unquote(parsed.path or "").lstrip("/")
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": base_dir / path if path else base_dir / "db.sqlite3",
        }

    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": base_dir / "db.sqlite3",
    }


# Load private settings from .env if present (never committed to Git).
_load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "local-development-key-not-for-production",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "True").lower() == "true"

ALLOWED_HOSTS = _env_list(
    "DJANGO_ALLOWED_HOSTS",
    ["127.0.0.1", "localhost", "thatmehedi.pythonanywhere.com"],
)

CSRF_TRUSTED_ORIGINS = _env_list(
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    ["https://thatmehedi.pythonanywhere.com"],
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "accounts",
    "courses",
    "notifications",
    "gradebook",
    "attendance",
    "quiz",
    "classcalendar",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "metroclass.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "courses.context_processors.navigation_courses",
                "notifications.context_processors.notification_context",
            ],
        },
    },
]

WSGI_APPLICATION = "metroclass.wsgi.application"

# Database — auto-switches to PostgreSQL when DATABASE_URL is set, else SQLite.
DATABASES = {
    "default": parse_database_url(os.environ.get("DATABASE_URL", "")),
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "login"

# Email configuration (Gmail SMTP when credentials are set; console backend otherwise).
EMAIL_HOST = os.environ.get("EMAIL_HOST", "smtp.gmail.com")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", "True").lower() == "true"
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "").strip()
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "").replace(" ", "")
EMAIL_TIMEOUT = 10

_default_email_backend = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST_USER and EMAIL_HOST_PASSWORD
    else "django.core.mail.backends.console.EmailBackend"
)
EMAIL_BACKEND = os.environ.get("EMAIL_BACKEND", _default_email_backend)
DEFAULT_FROM_EMAIL = os.environ.get(
    "DEFAULT_FROM_EMAIL",
    f"MetroClass <{EMAIL_HOST_USER}>"
    if EMAIL_HOST_USER
    else "MetroClass <no-reply@metroclass.local>",
)
# Optional HTTPS email APIs (Resend / Brevo) — bypass Render Free Tier's blocked SMTP port 587.
RESEND_API_KEY = os.environ.get("RESEND_API_KEY", "").strip()
RESEND_FROM_EMAIL = os.environ.get(
    "RESEND_FROM_EMAIL", "MetroClass <onboarding@resend.dev>"
).strip()
BREVO_API_KEY = os.environ.get("BREVO_API_KEY", "").strip()

# Explicit primary key default keeps Django 4/5 (PythonAnywhere) and Django 6 aligned.
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
