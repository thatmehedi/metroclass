"""Auto-select local or production settings while staying compatible with existing WSGI."""

import os

from .base import _load_dotenv, BASE_DIR

_load_dotenv(BASE_DIR / ".env")

_env = os.environ.get("DJANGO_ENV", "").strip().lower()
_debug_raw = os.environ.get("DJANGO_DEBUG", "True").strip().lower()

if _env == "production" or _debug_raw == "false":
    from .production import *  # noqa: F401,F403
else:
    from .local import *  # noqa: F401,F403
