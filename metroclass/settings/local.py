"""Local development settings for MetroClass."""

from .base import *  # noqa: F401,F403

DEBUG = os.environ.get("DJANGO_DEBUG", "True").lower() == "true"  # noqa: F405
