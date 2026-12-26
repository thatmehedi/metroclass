"""Production settings for MetroClass (PythonAnywhere / Render / PostgreSQL)."""

import importlib.util

from .base import *  # noqa: F401,F403

DEBUG = False

# Render automatically sets RENDER_EXTERNAL_HOSTNAME on every Web Service.
_render_host = os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()  # noqa: F405
if _render_host:
    if _render_host not in ALLOWED_HOSTS:  # noqa: F405
        ALLOWED_HOSTS = list(ALLOWED_HOSTS) + [_render_host]  # noqa: F405
    _render_origin = f"https://{_render_host}"
    if _render_origin not in CSRF_TRUSTED_ORIGINS:  # noqa: F405
        CSRF_TRUSTED_ORIGINS = list(CSRF_TRUSTED_ORIGINS) + [_render_origin]  # noqa: F405

# Serve static files via WhiteNoise on Render (skipped safely if not installed on PythonAnywhere).
if importlib.util.find_spec("whitenoise") is not None:
    MIDDLEWARE = [  # noqa: F405
        MIDDLEWARE[0],  # noqa: F405
        "whitenoise.middleware.WhiteNoiseMiddleware",
        *MIDDLEWARE[1:],  # noqa: F405
    ]
    STORAGES = {
        "default": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
        },
        "staticfiles": {
            "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
        },
    }

# HTTPS & browser security hardening
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
