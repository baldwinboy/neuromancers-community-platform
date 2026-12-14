"""
With these settings, tests run faster.
"""

from .base import *  # noqa: F403
from .base import TEMPLATES
from .base import env

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env(
    "DJANGO_SECRET_KEY",
    default="teDEYOZ79M3Sq2YgkTMB2lbze4vhVCZx2cooa118XYroAuJ9sGiC2MtGOuiAfXq1",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#test-runner
TEST_RUNNER = "django.test.runner.DiscoverRunner"

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#password-hashers
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"

# DEBUGGING FOR TEMPLATES
# ------------------------------------------------------------------------------
TEMPLATES[0]["OPTIONS"]["debug"] = True  # type: ignore[index]

# Tailwind JIT
# ------------------------------------------------------------------------------
# Page renders in tests must not queue background compilation threads.
CSS_JIT_ENABLED = False
TAILWIND_CSS_API = ""
TAILWIND_CSS_API_TOKEN = ""

# Bootstrap snapshot freezing is disabled by default so page publishes in
# tests do not require a Celery broker. Tests that exercise the signal override
# this setting.
BOOTSTRAP_FREEZE_ENABLED = False

# MEDIA
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#media-url
MEDIA_URL = "http://media.testserver/"
# Your stuff...
# ------------------------------------------------------------------------------

# Demo data is a test/local tool; tests may still override this to False.
DEMO_DATA_ENABLED = True

# Tests should not execute background indexing tasks on every model/page save.
# Search tests that assert automatic indexing opt into ImmediateBackend.
TASKS = {
    "default": {
        "BACKEND": "django_tasks.backends.dummy.DummyBackend",
    },
}
