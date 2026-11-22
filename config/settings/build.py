"""Settings for image build-time asset and translation steps.

Production settings require runtime secrets that are only injected when the
container starts. ``collectstatic`` and ``compilemessages`` must run while the
image is built, so this module reuses the base settings and overrides only what
those commands need.
"""

from .base import *  # noqa: F403
from .base import STORAGES
from .base import env

SECRET_KEY = env("DJANGO_SECRET_KEY", default="build-only")
DEBUG = False
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": ":memory:",
    },
}
STORAGES = {
    **STORAGES,
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}
