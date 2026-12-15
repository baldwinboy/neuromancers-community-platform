# ruff: noqa: E501
import logging
from urllib.parse import urlparse

import sentry_sdk
from botocore.config import Config as BotoConfig
from django.core.exceptions import ImproperlyConfigured
from sentry_sdk.integrations.celery import CeleryIntegration
from sentry_sdk.integrations.django import DjangoIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.logging import ignore_logger
from sentry_sdk.integrations.redis import RedisIntegration

from .base import *  # noqa: F403
from .base import DATABASES
from .base import INSTALLED_APPS
from .base import REDIS_URL
from .base import env

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secret-key
SECRET_KEY = env("DJANGO_SECRET_KEY")
# Gate non-health traffic until the production bootstrap is complete.
BOOTSTRAP_GATE_ENABLED = True
# https://docs.djangoproject.com/en/dev/ref/settings/#allowed-hosts
SERVER_HOST = env("HETZNER_SSH_HOST", default=None)
CANONICAL_DOMAIN = (
    env("CANONICAL_DOMAIN", default="").strip().lower().rstrip(".") or None
)
CUSTOM_DNS = env("CUSTOM_DNS", default=None)
TS_APP_DOMAIN = env("TS_APP_DOMAIN", default=None)
DYNAMIC_ALLOWED_HOSTS = [SERVER_HOST, CUSTOM_DNS, TS_APP_DOMAIN, CANONICAL_DOMAIN]
DJANGO_ALLOWED_HOSTS = [
    *env.list(
        "DJANGO_ALLOWED_HOSTS",
        default=["localhost", "django", "127.0.0.1"],
    ),
]
ALLOWED_HOSTS = [
    *DJANGO_ALLOWED_HOSTS,
    *[
        host
        for host in DYNAMIC_ALLOWED_HOSTS
        if host and host not in DJANGO_ALLOWED_HOSTS
    ],
    # Always allow loopback so in-container healthchecks and probes keep
    # working even when DJANGO_ALLOWED_HOSTS is overridden at runtime.
    *[host for host in ("localhost", "127.0.0.1") if host not in DJANGO_ALLOWED_HOSTS],
]

# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-trusted-origins
CSRF_TRUSTED_ORIGINS = [f"https://{CANONICAL_DOMAIN}"] if CANONICAL_DOMAIN else []
# Derive the public admin URL from the canonical host. An explicit
# WAGTAILADMIN_BASE_URL still wins when one is supplied.
WAGTAILADMIN_BASE_URL = env(
    "WAGTAILADMIN_BASE_URL",
    default=f"https://{CANONICAL_DOMAIN}" if CANONICAL_DOMAIN else "",
)

# Optional override supplied through Bitwarden Secrets Manager. Leave
# Wagtail's default in place when the secret is absent.
_wagtail_notification_from_email = env(
    "WAGTAILADMIN_NOTIFICATION_FROM_EMAIL",
    default="",
).strip()
if _wagtail_notification_from_email:
    WAGTAILADMIN_NOTIFICATION_FROM_EMAIL = _wagtail_notification_from_email

# DATABASES
# ------------------------------------------------------------------------------
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
# Revalidate persistent connections once per request so a database restart does
# not leave a worker reusing a dead socket.
DATABASES["default"]["CONN_HEALTH_CHECKS"] = True

# CACHES
# ------------------------------------------------------------------------------
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            # Mimicking memcache behavior.
            # https://github.com/jazzband/django-redis#memcached-exceptions-behavior
            "IGNORE_EXCEPTIONS": True,
            # Bound how long a request waits for Redis; a miss or timeout falls
            # back to the database for cached_db sessions and cached values.
            "SOCKET_CONNECT_TIMEOUT": 2,
            "SOCKET_TIMEOUT": 2,
        },
    },
}

# SECURITY
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-proxy-ssl-header
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-ssl-redirect
SECURE_SSL_REDIRECT = env.bool("DJANGO_SECURE_SSL_REDIRECT", default=True)
# Never redirect the in-container healthcheck, which is served over plain
# HTTP on the container network.
SECURE_REDIRECT_EXEMPT = [r"^api/health$", r"^api/ready$"]
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-secure
SESSION_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-name
SESSION_COOKIE_NAME = "__Secure-sessionid"
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-secure
CSRF_COOKIE_SECURE = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-name
CSRF_COOKIE_NAME = "__Secure-csrftoken"
# https://docs.djangoproject.com/en/dev/topics/security/#ssl-https
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-seconds
# One year is the minimum preload-valid value; do not use the historical
# 60-second placeholder together with preload.
SECURE_HSTS_SECONDS = env.int(
    "DJANGO_SECURE_HSTS_SECONDS",
    default=31_536_000,
)
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-include-subdomains
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool(
    "DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS",
    default=True,
)
# https://docs.djangoproject.com/en/dev/ref/settings/#secure-hsts-preload
# Opt in explicitly only once the whole domain tree is HTTPS-only.
SECURE_HSTS_PRELOAD = env.bool("DJANGO_SECURE_HSTS_PRELOAD", default=False)
# https://docs.djangoproject.com/en/dev/ref/middleware/#x-content-type-options-nosniff
SECURE_CONTENT_TYPE_NOSNIFF = env.bool(
    "DJANGO_SECURE_CONTENT_TYPE_NOSNIFF",
    default=True,
)

# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#settings
AWS_ACCESS_KEY_ID = env("DJANGO_AWS_ACCESS_KEY_ID")
# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#settings
AWS_SECRET_ACCESS_KEY = env("DJANGO_AWS_SECRET_ACCESS_KEY")
# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#settings
AWS_STORAGE_BUCKET_NAME = env("DJANGO_AWS_STORAGE_BUCKET_NAME")
# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#settings
AWS_QUERYSTRING_AUTH = False
# DO NOT change these unless you know what you're doing.
_AWS_EXPIRY = 60 * 60 * 24 * 7
# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#settings
AWS_S3_OBJECT_PARAMETERS = {
    "CacheControl": f"max-age={_AWS_EXPIRY}, s-maxage={_AWS_EXPIRY}, must-revalidate",
}
# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#settings
AWS_S3_MAX_MEMORY_SIZE = env.int(
    "DJANGO_AWS_S3_MAX_MEMORY_SIZE",
    default=25_000_000,  # 25MB
)
# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#settings
AWS_S3_REGION_NAME = env("DJANGO_AWS_S3_REGION_NAME", default=None)
AWS_S3_ENDPOINT_URL = env("DJANGO_AWS_S3_ENDPOINT_URL", default=None)
# https://django-storages.readthedocs.io/en/latest/backends/amazon-S3.html#cloudfront
AWS_S3_CUSTOM_DOMAIN = env("DJANGO_AWS_S3_CUSTOM_DOMAIN", default=None)
AWS_S3_ADDRESSING_STYLE = env("DJANGO_AWS_S3_ADDRESSING_STYLE", default=None)
aws_s3_domain = AWS_S3_CUSTOM_DOMAIN or f"{AWS_STORAGE_BUCKET_NAME}.s3.amazonaws.com"

# The custom domain is the public media host for the bucket. The endpoint URL is
# the S3 API host and must not be reused here, or every media URL will point at
# the wrong host.
if not AWS_S3_CUSTOM_DOMAIN:
    message = "DJANGO_AWS_S3_CUSTOM_DOMAIN must be set for public media URLs."
    raise ImproperlyConfigured(message)
if "://" in AWS_S3_CUSTOM_DOMAIN or "/" in AWS_S3_CUSTOM_DOMAIN:
    message = (
        "DJANGO_AWS_S3_CUSTOM_DOMAIN must be a bare hostname, without a scheme "
        "or trailing slash."
    )
    raise ImproperlyConfigured(message)
if AWS_S3_ENDPOINT_URL:
    parsed_endpoint = urlparse(AWS_S3_ENDPOINT_URL)
    endpoint_host = parsed_endpoint.netloc or parsed_endpoint.path.split("/", 1)[0]
    if endpoint_host == AWS_S3_CUSTOM_DOMAIN:
        message = (
            "DJANGO_AWS_S3_CUSTOM_DOMAIN must be the bucket's public custom "
            "domain, not the S3 endpoint host."
        )
        raise ImproperlyConfigured(message)

# STATIC & MEDIA
# ------------------------
STORAGES = {
    "default": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "location": "media",
            "file_overwrite": False,
        },
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
    # Private data exports: the private backups bucket, under an ``exports/``
    # prefix, never the public media bucket. Credentials are the root ``AWS_*``
    # backup credentials, not the ``DJANGO_AWS_*`` media ones.
    "exports": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("AWS_S3_BUCKET_NAME", default=None),
            "access_key": env("AWS_ACCESS_KEY_ID", default=None),
            "secret_key": env("AWS_SECRET_ACCESS_KEY", default=None),
            "endpoint_url": env("AWS_ENDPOINT_URL_S3", default=None),
            "region_name": env("AWS_REGION", default=None),
            "location": "exports",
            "file_overwrite": False,
            "querystring_auth": True,
        },
    },
    # Private bootstrap snapshot. The gate reads the bytes and never exposes a
    # URL, so this alias has no public custom domain or public ACL.
    "bootstrap": {
        "BACKEND": "storages.backends.s3.S3Storage",
        "OPTIONS": {
            "bucket_name": env("AWS_S3_BUCKET_NAME", default=None),
            "access_key": env("AWS_ACCESS_KEY_ID", default=None),
            "secret_key": env("AWS_SECRET_ACCESS_KEY", default=None),
            "endpoint_url": env("AWS_ENDPOINT_URL_S3", default=None),
            "region_name": env("AWS_REGION", default=None),
            "location": "bootstrap",
            "file_overwrite": True,
            "querystring_auth": True,
            "custom_domain": None,
            "default_acl": None,
            "client_config": BotoConfig(
                connect_timeout=2,
                read_timeout=2,
                retries={"max_attempts": 1},
            ),
        },
    },
}
MEDIA_URL = f"https://{aws_s3_domain}/media/"
# Reuse the media alias so renditions inherit location="media" and
# file_overwrite=False. Instantiating S3Storage here would use django-storages
# defaults (bucket root, file_overwrite=True).
WAGTAILIMAGES_RENDITION_STORAGE = "default"

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#default-from-email
DEFAULT_FROM_EMAIL = env(
    "DJANGO_DEFAULT_FROM_EMAIL",
    default="Our Care Network <support@ourcarenetwork.org>",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#server-email
SERVER_EMAIL = env("DJANGO_SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)
# https://docs.djangoproject.com/en/dev/ref/settings/#email-subject-prefix
EMAIL_SUBJECT_PREFIX = env(
    "DJANGO_EMAIL_SUBJECT_PREFIX",
    default="Our Care Network -",
)
ACCOUNT_EMAIL_SUBJECT_PREFIX = EMAIL_SUBJECT_PREFIX

# Anymail
# ------------------------------------------------------------------------------
# https://anymail.readthedocs.io/en/stable/installation/#installing-anymail
INSTALLED_APPS += ["anymail"]
# EMAIL_BACKEND is env-driven in base.py (DJANGO_EMAIL_BACKEND); its default,
# core.mailer.WagtailEmailBackend, reads the admin EmailSettings model and falls
# back to the SMTP settings defined in settings.py.
ANYMAIL: dict[str, object] = {}

# LOGGING
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#logging
# See https://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.

LOGGING = {
    "version": 1,
    "disable_existing_loggers": True,
    "formatters": {
        "verbose": {
            "format": "%(levelname)s %(asctime)s %(module)s %(process)d %(thread)d %(message)s",
        },
    },
    "handlers": {
        "console": {
            "level": "DEBUG",
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
        "jail": {
            "level": "DEBUG",
            "class": "logging.handlers.RotatingFileHandler",
            "formatter": "verbose",
            # Defer opening the file until the first emit so processes that do
            # not mount /var/log/django (django-init, Celery) can configure
            # logging on a read-only filesystem. The web container, which is
            # the only one that logs DisallowedHost, still writes jail.log.
            "delay": True,
            # 2 MB
            "maxBytes": 2 * 1024 * 1024,
            "filename": "/var/log/django/jail.log",
            "backupCount": 5,
        },
    },
    "root": {"level": "INFO", "handlers": ["console"]},
    "loggers": {
        "django.db.backends": {
            "level": "ERROR",
            "handlers": ["console"],
            "propagate": False,
        },
        # Errors logged by the SDK itself
        "sentry_sdk": {"level": "ERROR", "handlers": ["console"], "propagate": False},
        "django.security.DisallowedHost": {
            "level": "WARNING",
            "handlers": ["jail"],
            "propagate": False,
        },
    },
}

# Sentry
# ------------------------------------------------------------------------------
SENTRY_DSN = env("SENTRY_DSN", default="").strip()
SENTRY_LOG_LEVEL = env.int("DJANGO_SENTRY_LOG_LEVEL", logging.INFO)
ignore_logger("django.security.DisallowedHost")
if SENTRY_DSN:
    sentry_logging = LoggingIntegration(
        level=SENTRY_LOG_LEVEL,  # Capture info and above as breadcrumbs
        event_level=logging.ERROR,  # Send errors as events
    )
    integrations = [
        sentry_logging,
        DjangoIntegration(),
        CeleryIntegration(),
        RedisIntegration(),
    ]
    sentry_sdk.init(
        dsn=SENTRY_DSN,
        integrations=integrations,
        environment=env("SENTRY_ENVIRONMENT", default="production"),
        traces_sample_rate=env.float("SENTRY_TRACES_SAMPLE_RATE", default=0.0),
    )

# Django Smart Ratelimit
# ------------------------------------------------------------------------------
RATELIMIT_BACKEND = "django_smart_ratelimit.backends.RedisBackend"
RATELIMIT_REDIS = {"url": REDIS_URL}

_PRIVATE_PROXY_RANGES = [
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "127.0.0.1/32",
    "::1/128",
    "fd00::/8",
]
# Trust forwarded headers only from the private Compose network. An empty
# environment value falls back to the safe default rather than trusting
# client-supplied headers.
RATELIMIT_TRUSTED_PROXIES = (
    env.list("RATELIMIT_TRUSTED_PROXIES", default=_PRIVATE_PROXY_RANGES)
    or _PRIVATE_PROXY_RANGES
)

# Rate limits for the calendar views are applied with the library decorator and
# the RATELIMIT_BACKEND/RATELIMIT_REDIS settings above. The global
# RateLimitMiddleware is intentionally not installed; do not add an inert
# RATELIMIT_MIDDLEWARE dict here.

# django-allauth
# ------------------------------------------------------------------------------
# allauth performs its own client-IP extraction for login/signup rate limits.
# Cloudflare overwrites this header at the edge; cloudflared forwards it.
ALLAUTH_TRUSTED_CLIENT_IP_HEADER = "CF-Connecting-IP"
ACCOUNT_RATE_LIMITS = {
    "change_password": "1/m/user",
    "change_phone": "1/m/user",
    "manage_email": "1/m/user",
    "reset_password": "1/m/ip,1/m/key",
    "reauthenticate": "1/m/user",
    "reset_password_from_key": "1/m/ip",
    "signup": "1/m/ip",
    "login": "1/m/ip",
    "login_failed": "1/m/ip,1/5m/key",
    "confirm_email": "1/3m/key",
}
ACCOUNT_EMAIL_NOTIFICATIONS = True
