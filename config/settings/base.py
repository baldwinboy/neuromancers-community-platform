# ruff: noqa: E501
"""Base settings to build other settings files upon."""

import ssl
from pathlib import Path

import environ
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _

from neuromancers_network.users.profile_sections import PROFILE_ACTION_CONFIG

BASE_DIR = Path(__file__).resolve(strict=True).parent.parent.parent
# neuromancers_network/
APPS_DIR = BASE_DIR / "neuromancers_network"
env = environ.Env()

READ_DOT_ENV_FILE = env.bool("DJANGO_READ_DOT_ENV_FILE", default=False)
if READ_DOT_ENV_FILE:
    # OS environment variables take precedence over variables from .env
    env.read_env(str(BASE_DIR / ".env"))

# GENERAL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#debug
DEBUG = env.bool("DJANGO_DEBUG", False)

# Demo/test data tooling. Enabled by default; disable explicitly in production
# with DEMO_DATA_ENABLED=false when the operations panel is not wanted.
DEMO_DATA_ENABLED = env.bool("DEMO_DATA_ENABLED", default=DEBUG)
DEMO_DATA_PASSWORD = env("DEMO_DATA_PASSWORD", default="")
# Build revision baked into the production image by CI. Exposed by /api/health
# so a deployment can be proven to run the expected commit.
GIT_COMMIT_SHA = env("GIT_COMMIT_SHA", default="unknown")
# Deployment bootstrap state shared through a Docker volume. Production init
# writes it; the web gate, readiness endpoint, and Celery wait read it.
BOOTSTRAP_STATE_DIR = env("BOOTSTRAP_STATE_DIR", default="/var/lib/bootstrap")
BOOTSTRAP_GATE_ENABLED = False
# Celery worker/beat wait this long for the one-shot bootstrap before failing.
BOOTSTRAP_WAIT_TIMEOUT_SECONDS = env.int(
    "BOOTSTRAP_WAIT_TIMEOUT_SECONDS",
    default=900,
)
# Freeze /status/ into the private bootstrap snapshot on publish.
BOOTSTRAP_FREEZE_ENABLED = env.bool("BOOTSTRAP_FREEZE_ENABLED", default=True)
BOOTSTRAP_SNAPSHOT_MAX_BYTES = env.int(
    "BOOTSTRAP_SNAPSHOT_MAX_BYTES",
    default=2_000_000,
)
# Local time zone. Choices are
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# though not all of them may be available with every OS.
# In Windows, this must be set to your system time zone.
TIME_ZONE = "UTC"
# https://docs.djangoproject.com/en/dev/ref/settings/#language-code
LANGUAGE_CODE = "en-GB"
# https://docs.djangoproject.com/en/dev/ref/settings/#languages
# Code-level supported superset. The admin curates the offered subset at runtime
# via LocalizationSettings; Wagtail reads this list at startup, so any language
# the admin may enable must be present here.
LANGUAGES = [
    ("en", _("English")),
    ("fr", _("French")),
    ("de", _("German")),
    ("es", _("Spanish")),
    ("pt", _("Portuguese")),
]
WAGTAIL_CONTENT_LANGUAGES = LANGUAGES
# https://docs.djangoproject.com/en/dev/ref/settings/#site-id
SITE_ID = 1
# https://docs.djangoproject.com/en/dev/ref/settings/#use-i18n
USE_I18N = True
# https://docs.djangoproject.com/en/dev/ref/settings/#use-tz
USE_TZ = True
# https://docs.djangoproject.com/en/dev/ref/settings/#locale-paths
LOCALE_PATHS = [str(BASE_DIR / "locale")]

# DATABASES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#databases
DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"]["ATOMIC_REQUESTS"] = True
# https://docs.djangoproject.com/en/stable/ref/settings/#std:setting-DEFAULT_AUTO_FIELD

# URLS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#root-urlconf
ROOT_URLCONF = "config.urls"
# https://docs.djangoproject.com/en/dev/ref/settings/#wsgi-application
WSGI_APPLICATION = "config.wsgi.application"

# APPS
# ------------------------------------------------------------------------------
DJANGO_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",  # Handy template tags
    "django.contrib.admin",
    "django.contrib.postgres",
    "django.forms",
]
THIRD_PARTY_APPS = [
    "crispy_forms",
    "crispy_bootstrap5",
    "colorfield",
    "django_celery_beat",
    "django_email_validators",
    "auditlog",
    "django_fsm",
    "djstripe",
    "rules",
    "wagtailcharts",
]

ALLAUTH_APPS = [
    "allauth",
    "allauth.account",
    "allauth.usersessions",
]

WAGTAIL_APPS = [
    "wagtail.contrib.forms",
    "wagtail.contrib.redirects",
    "wagtail.contrib.settings",
    "wagtail.contrib.simple_translation",
    "wagtail.contrib.table_block",
    "wagtail.embeds",
    "wagtail.sites",
    "config.apps.CustomUsersAppConfig",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
    "django_htmx",
    "draftail_text_utils",
]

# wagtail_daisIE must initialise before allauth and the project apps.
DAISIE_APPS = [
    "wagtail_daisIE",
    "wagtail_daisIE.assets",
    "wagtail_daisIE.menus",
    "wagtail_daisIE.feeds",
    "wagtail_daisIE.errors",
    "wagtail_daisIE.notifications",
    "wagtail_daisIE.allauth_ui",
    "wagtail_daisIE.allauth_emails",
]

LOCAL_APPS = [
    "neuromancers_network.core",
    "neuromancers_network.users",
    # Your stuff: custom apps go here
    "neuromancers_network.peers",
    "neuromancers_network.meetings",
    "neuromancers_network.payments",
    "neuromancers_network.taxonomy",
    "neuromancers_network.inbox",
    "neuromancers_network.moderation",
    "neuromancers_network.analytics",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#installed-apps
INSTALLED_APPS = [
    *DJANGO_APPS,
    *THIRD_PARTY_APPS,
    *WAGTAIL_APPS,
    *DAISIE_APPS,
    *ALLAUTH_APPS,
    *LOCAL_APPS,
]

# MIGRATIONS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#migration-modules
MIGRATION_MODULES = {"sites": "neuromancers_network.contrib.sites.migrations"}

# AUTHENTICATION
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#authentication-backends
AUTHENTICATION_BACKENDS = [
    "rules.permissions.ObjectPermissionBackend",
    "neuromancers_network.users.backends.SigninGuardModelBackend",
    "neuromancers_network.users.backends.SigninGuardAllauthBackend",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-user-model
AUTH_USER_MODEL = "users.User"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-redirect-url
LOGIN_REDIRECT_URL = "/dashboard/"
# https://docs.djangoproject.com/en/dev/ref/settings/#login-url
LOGIN_URL = "account_login"

# PASSWORDS
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#password-hashers
PASSWORD_HASHERS = [
    # https://docs.djangoproject.com/en/dev/topics/auth/passwords/#using-argon2-with-django
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
]
# https://docs.djangoproject.com/en/dev/ref/settings/#auth-password-validators
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# MIDDLEWARE
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#middleware
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.csp.ContentSecurityPolicyMiddleware",
    "neuromancers_network.core.middleware.BootstrapGateMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "neuromancers_network.core.middleware.LocalizationMiddleware",
    "neuromancers_network.core.middleware.ConsentVaryMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "allauth.usersessions.middleware.UserSessionsMiddleware",
    "wagtail.contrib.redirects.middleware.RedirectMiddleware",
]
# htmx support for daisIE feeds, actions and form blocks.
MIDDLEWARE.append("django_htmx.middleware.HtmxMiddleware")
# Runtime Tailwind compilation for rendered content.
MIDDLEWARE.append("neuromancers_network.core.css_jit.JITCSSMiddleware")
# IP-ban enforcement (shadow mode until enabled in Ban Settings).
MIDDLEWARE.append("neuromancers_network.moderation.middleware.BanMiddleware")

SESSION_ENGINE = "django.contrib.sessions.backends.cached_db"
# ``cached_db`` still stores and deletes ``django_session`` rows, which the
# active-session/revocation tooling depends on. ``default`` is the project's
# Redis cache in production and the in-memory cache in tests.
SESSION_CACHE_ALIAS = "default"

# STATIC
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#static-root
STATIC_ROOT = str(BASE_DIR / "staticfiles")
# https://docs.djangoproject.com/en/dev/ref/settings/#static-url
STATIC_URL = "/static/"
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#std:setting-STATICFILES_DIRS
STATICFILES_DIRS = [str(APPS_DIR / "static")]
# https://docs.djangoproject.com/en/dev/ref/contrib/staticfiles/#staticfiles-finders
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# MEDIA
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#media-root
MEDIA_ROOT = str(APPS_DIR / "media")
# https://docs.djangoproject.com/en/dev/ref/settings/#media-url
MEDIA_URL = "/media/"

# STORAGES
# ------------------------------------------------------------------------------
# Private data exports use a dedicated storage so they never land in the public
# media bucket. Development and tests use the local filesystem; production maps
# the ``exports`` alias onto the private backups bucket (see production.py).
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
    "exports": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": str(APPS_DIR / "exports"),
            "base_url": "/exports/",
        },
    },
    # Private bootstrap snapshot. Served only through the bootstrap gate; never
    # exposed as a public URL. Production maps this onto the private bucket in
    # production.py.
    "bootstrap": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {
            "location": str(APPS_DIR / "bootstrap-snapshots"),
        },
    },
}

# TEMPLATES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#templates
TEMPLATES = [
    {
        # https://docs.djangoproject.com/en/dev/ref/settings/#std:setting-TEMPLATES-BACKEND
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        # https://docs.djangoproject.com/en/dev/ref/settings/#dirs
        "DIRS": [str(APPS_DIR / "templates")],
        # https://docs.djangoproject.com/en/dev/ref/settings/#app-dirs
        "APP_DIRS": True,
        "OPTIONS": {
            # https://docs.djangoproject.com/en/dev/ref/settings/#template-context-processors
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "wagtail.contrib.settings.context_processors.settings",
                "neuromancers_network.users.context_processors.allauth_settings",
                "neuromancers_network.core.context_processors.localization",
                "neuromancers_network.core.context_processors.site_chrome",
                "neuromancers_network.core.context_processors.site_scripts",
                "neuromancers_network.core.context_processors.consent_banner",
            ],
        },
    },
]

# https://docs.djangoproject.com/en/dev/ref/settings/#form-renderer
FORM_RENDERER = "django.forms.renderers.TemplatesSetting"

# http://django-crispy-forms.readthedocs.io/en/latest/install.html#template-packs
CRISPY_TEMPLATE_PACK = "bootstrap5"
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap5"

# FIXTURES
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#fixture-dirs
FIXTURE_DIRS = (str(APPS_DIR / "fixtures"),)

# SECURITY
# ------------------------------------------------------------------------------
# Report-only first: the seeded theme and admin chrome still use inline CSS and
# scripts. Enforce only after violations are collected and nonces are wired.
SECURE_CSP_REPORT_ONLY = {
    "default-src": ["'self'"],
    "script-src": ["'self'", "'unsafe-inline'"],
    "style-src": ["'self'", "'unsafe-inline'"],
    "img-src": ["'self'", "data:", "https:"],
    "font-src": ["'self'", "data:", "https:"],
    "connect-src": ["'self'"],
    "frame-ancestors": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "report-uri": ["/csp-report/"],
}
# https://docs.djangoproject.com/en/dev/ref/settings/#session-cookie-httponly
SESSION_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/ref/settings/#csrf-cookie-httponly
CSRF_COOKIE_HTTPONLY = True
# https://docs.djangoproject.com/en/dev/ref/settings/#x-frame-options
X_FRAME_OPTIONS = "DENY"

# EMAIL
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#email-backend
EMAIL_BACKEND = env(
    "DJANGO_EMAIL_BACKEND",
    default="neuromancers_network.core.mailer.WagtailEmailBackend",
)
# https://docs.djangoproject.com/en/dev/ref/settings/#email-timeout
EMAIL_TIMEOUT = 5
# https://docs.djangoproject.com/en/dev/ref/settings/#default-from-email
DEFAULT_FROM_EMAIL = env(
    "DJANGO_DEFAULT_FROM_EMAIL",
    default="Our Care Network <support@ourcarenetwork.org>",
)
EMAIL_SUBJECT_PREFIX = env(
    "DJANGO_EMAIL_SUBJECT_PREFIX",
    default="Our Care Network -",
)
ACCOUNT_EMAIL_SUBJECT_PREFIX = EMAIL_SUBJECT_PREFIX

# ADMIN
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#admins
ADMINS = [
    env("DJANGO_SERVER_EMAIL", default="hello@neuromancers.org.uk"),
]
# https://docs.djangoproject.com/en/dev/ref/settings/#managers
MANAGERS = ADMINS

# LOGGING
# ------------------------------------------------------------------------------
# https://docs.djangoproject.com/en/dev/ref/settings/#logging
# See https://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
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
    },
    "root": {"level": "INFO", "handlers": ["console"]},
}

REDIS_URL = env("REDIS_URL", default="redis://redis:6379/0")
REDIS_SSL = REDIS_URL.startswith("rediss://")

# Tailwind CSS
# ------------------------------------------------------------------------------
# Compiler endpoint used by the server-side JIT adapter. When
# TAILWIND_CSS_API_TOKEN is set the URL is Python-only and is never sent to a
# browser; this is the supported deployment mode. Without a token DaisIE falls
# back to its browser-facing transport for callers that still use it.
TAILWIND_CSS_API = env("TAILWIND_CSS_API", default="")
TAILWIND_CSS_API_TOKEN = env("TAILWIND_CSS_API_TOKEN", default="")
TAILWIND_CSS_TIMEOUT = env.float("TAILWIND_CSS_TIMEOUT", default=40)
# Freezing runs in Celery, away from the request path, so it can wait longer.
TAILWIND_CSS_FREEZE_TIMEOUT = env.float("TAILWIND_CSS_FREEZE_TIMEOUT", default=120)

# Server-side JIT compilation and the waiting-page loader.
CSS_JIT_ENABLED = env.bool("CSS_JIT_ENABLED", default=True)
CSS_JIT_SPINNER_TIMEOUT_MS = env.int(
    "CSS_JIT_SPINNER_TIMEOUT_MS",
    default=20000,
)

# Celery
# ------------------------------------------------------------------------------
if USE_TZ:
    # https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-timezone
    CELERY_TIMEZONE = TIME_ZONE
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-broker_url
CELERY_BROKER_URL = REDIS_URL
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#redis-backend-use-ssl
CELERY_BROKER_USE_SSL = (
    {
        "ssl_cert_reqs": ssl.CERT_REQUIRED,
        "ssl_ca_certs": env("REDIS_SSL_CA_CERTS", default=None),
    }
    if REDIS_SSL
    else None
)
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-result_backend
CELERY_RESULT_BACKEND = REDIS_URL
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#redis-backend-use-ssl
CELERY_REDIS_BACKEND_USE_SSL = CELERY_BROKER_USE_SSL
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#result-extended
CELERY_RESULT_EXTENDED = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#result-backend-always-retry
# https://github.com/celery/celery/pull/6122
CELERY_RESULT_BACKEND_ALWAYS_RETRY = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#result-backend-max-retries
CELERY_RESULT_BACKEND_MAX_RETRIES = 10
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-accept_content
CELERY_ACCEPT_CONTENT = ["json"]
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-task_serializer
CELERY_TASK_SERIALIZER = "json"
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std:setting-result_serializer
CELERY_RESULT_SERIALIZER = "json"
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#task-time-limit
# TODO: set to whatever value is adequate in your circumstances
CELERY_TASK_TIME_LIMIT = 5 * 60
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#task-soft-time-limit
# TODO: set to whatever value is adequate in your circumstances
CELERY_TASK_SOFT_TIME_LIMIT = 60
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#beat-scheduler
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#worker-send-task-events
CELERY_WORKER_SEND_TASK_EVENTS = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#std-setting-task_send_sent_event
CELERY_TASK_SEND_SENT_EVENT = True
# https://docs.celeryq.dev/en/stable/userguide/configuration.html#worker-hijack-root-logger
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
# django-allauth
# ------------------------------------------------------------------------------
# Decoy field for spam detection
# Requires a field not used on sign up
ACCOUNT_SIGNUP_FORM_HONEYPOT_FIELD = "is_staff"
ACCOUNT_ALLOW_REGISTRATION = env.bool("DJANGO_ACCOUNT_ALLOW_REGISTRATION", True)
# https://docs.allauth.org/en/latest/account/configuration.html
ACCOUNT_LOGIN_METHODS = {"username", "email"}
ACCOUNT_LOGIN_BY_CODE_ENABLED = True
ACCOUNT_LOGIN_BY_CODE_SUPPORTS_RESEND = True
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
ACCOUNT_LOGIN_ON_PASSWORD_RESET = True
ACCOUNT_EMAIL_NOTIFICATIONS = True
ACCOUNT_PRESERVE_USERNAME_CASING = False
# Username badlist is admin-managed (ModerationSettings); keep this empty.
ACCOUNT_USERNAME_BLACKLIST: list[str] = []
ACCOUNT_CHANGE_EMAIL = True
ACCOUNT_UNIQUE_EMAIL = True

# Users can request email confirmation mails via the email management view, and, implicitly, when logging in with an unverified account. This rate limit prevents users from sending too many of these mails.
# https://docs.allauth.org/en/latest/account/configuration.html
ACCOUNT_SIGNUP_FIELDS = [
    "username*",
    "email*",
    "email2*",
    "password1*",
    "password2*",
]
# https://docs.allauth.org/en/latest/account/configuration.html
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# https://docs.allauth.org/en/latest/account/configuration.html
ACCOUNT_ADAPTER = "neuromancers_network.users.adapters.AccountAdapter"
# https://docs.allauth.org/en/latest/account/forms.html
ACCOUNT_FORMS = {
    "signup": "neuromancers_network.users.forms.UserSignupForm",
    "add_email": "neuromancers_network.users.forms.AddEmailForm",
}

# Project policy for django-email-validators. MX checks perform DNS lookups and
# are opt-in so signup/admin saves stay fast and test data remains usable.
EMAIL_VALIDATION_CHECK_MX = False
EMAIL_VALIDATION_DOT_INSENSITIVE = True
EMAIL_VALIDATION_SUBADDRESS_INSENSITIVE = True

USERSESSIONS_TRACK_ACTIVITY = True

# dj-stripe
# ------------------------------------------------------------------------------
# https://dj-stripe.dev/dj-stripe/2.11/reference/settings/#djstripe_foreign_key_to_field
DJSTRIPE_FOREIGN_KEY_TO_FIELD = "id"

# Wagtail
# -----------------------------------------------------------------------------
# https://docs.wagtail.org/en/stable/getting_started/integrating_into_django.html
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10_000
WAGTAIL_SITE_NAME = "Our Care Network"
WAGTAILADMIN_BASE_URL = env(
    "WAGTAILADMIN_BASE_URL",
    default="https://network.neuromancers.org.uk",
)
WAGTAILDOCS_EXTENSIONS = [
    "csv",
    "docx",
    "key",
    "odt",
    "pdf",
    "pptx",
    "rtf",
    "txt",
    "xlsx",
    "zip",
]
WAGTAILADMIN_LOGIN_URL = reverse_lazy("account_login")
# Content i18n is toggled at runtime from LocalizationSettings.enabled (0.11);
# Wagtail reads this flag at startup, so it is set here and the middleware syncs
# the active locale per request.
WAGTAIL_I18N_ENABLED = True
WAGTAILSEARCH_BACKENDS = {
    "default": {"BACKEND": "wagtail.search.backends.database"},
}
# Wagtail will not be able to create pages with the following routes
WAGTAIL_RESERVED_ROUTES = [
    "2fa",
    "3rdparty",
    ".well-known",
    "admin",
    "account",
    "accounts",
    "api",
    "clients",
    "cms",
    "confirm-email",
    "csp-report",
    "daisie",
    "device",
    "documents",
    "email",
    "health",
    "identity",
    "idp",
    "inactive",
    "login",
    "logout",
    "media",
    "oauth",
    "oidc",
    "password",
    "phone",
    "reauthenticate",
    "revoke",
    "static",
    "stripe",
    "signup",
    "social",
    "subscribe",
    "token",
    "unsubscribe",
    "userinfo",
]

# Wagtail daisIE
# ------------------------------------------------------------------------------
# https://pypi.org/project/wagtail-daisie/
# htmx integration (django-htmx) for feeds, actions and form blocks.
WAGTAIL_DAISIE_HTMX = True
WAGTAIL_DAISIE_HTMX_VERSION = 2
# Render allauth pages (login/signup/etc.) with the DaisyUI theme overrides.
WAGTAIL_DAISIE_ALLAUTH_UI = True
# Chrome used to render allauth pages (read by wagtail_daisIE >= 2.0.0).
WAGTAIL_DAISIE_ALLAUTH_BASE_TEMPLATE = "allauth_base.html"
WAGTAIL_DAISIE_HEADER_MENU = "Navigation"
WAGTAIL_DAISIE_FOOTER_MENU = "Footer"
# Content page types allowed in the generic page-tree feeds. Forms, indexes,
# detail pages and system pages are implicitly excluded by this allowlist.
WAGTAIL_DAISIE_PAGE_FEEDS_CONTENT_TYPES = [
    "core.StandardPage",
]
# Shared by the generic page-tree feed context models. Filter labels are plain
# str (not gettext_lazy) so they stay JSON-safe for the admin.
_PAGE_FEED_FILTERS = {
    "search": {
        "type": "search",
        "field": "title",
        "fields": ["title", "search_description"],
        "label": "Search",
    },
    "published": {
        "type": "date_range",
        "field": "first_published_at",
        "label": "Published",
    },
    "sort": {
        "type": "sort",
        "label": "Sort",
        "choices": [
            ("-first_published_at", "Newest first"),
            ("first_published_at", "Oldest first"),
            ("title", "Title A-Z"),
            ("-title", "Title Z-A"),
        ],
    },
}
# Feed filters for meetings and care-provider profiles. ISO codes/slugs are
# offered as choices; the `query` callables resolve them and preserve the
# faceted search semantics. Per-tag-group filters are appended at runtime
# (neuromancers_network.taxonomy.selectors.install_tag_group_filters).
_MEETING_FILTERS = {
    "search": {
        "type": "search",
        "field": "title",
        "fields": ["title", "description"],
        "label": "Search",
    },
    "language": {
        "type": "choice",
        "field": "languages",
        "multi": True,
        "autocomplete": True,
        "label": "Language",
        "choices": "neuromancers_network.taxonomy.selectors.language_choices",
        "query": "neuromancers_network.taxonomy.selectors.meeting_language_query",
    },
    "country": {
        "type": "choice",
        "field": "countries",
        "multi": True,
        "autocomplete": True,
        "label": "Country",
        "choices": "neuromancers_network.taxonomy.selectors.country_choices",
        "query": "neuromancers_network.taxonomy.selectors.meeting_country_query",
    },
    "tag": {
        "type": "choice",
        "field": "tags",
        "multi": True,
        "autocomplete": True,
        "label": "Tag",
        "choices": "neuromancers_network.taxonomy.selectors.tag_choices",
        "query": "neuromancers_network.taxonomy.selectors.meeting_tag_query",
    },
    "meeting_type": {
        "type": "choice",
        "field": "meeting_type",
        "label": "Meeting type",
        "choices": [("1:1", "1:1"), ("group", "Group")],
    },
    "pricing_type": {
        "type": "choice",
        "field": "pricing_type",
        "multi": True,
        "label": "Pricing type",
        "choices": [
            ("per_hour", "Per hour"),
            ("fixed", "Fixed price"),
            ("sliding_scale", "Sliding scale"),
            ("duration_tiers", "Duration tiers"),
        ],
    },
    "schedule": {
        "type": "date_range",
        "field": "scheduled_at",
        "label": "Schedule",
    },
    "amount": {
        "type": "number_range",
        "field": "price",
        "label": "Price",
        "query": "neuromancers_network.taxonomy.selectors.meeting_amount_query",
    },
    "sort": {
        "type": "sort",
        "label": "Sort",
        "choices": [
            ("-created_at", "Newest first"),
            ("created_at", "Oldest first"),
            ("title", "Title A-Z"),
            ("-title", "Title Z-A"),
            ("price", "Lowest price"),
            ("-price", "Highest price"),
        ],
    },
}
_BOOKING_FILTERS = {
    "status": {
        "type": "choice",
        "field": "status",
        "multi": True,
        "label": "Status",
        "choices": [
            ("pending", "Pending"),
            ("paid", "Paid"),
            ("cancelled", "Cancelled"),
            ("refunded", "Refunded"),
        ],
    },
    "sort": {
        "type": "sort",
        "label": "Sort",
        "choices": [
            ("-created_at", "Newest first"),
            ("created_at", "Oldest first"),
            ("total_amount", "Lowest amount"),
            ("-total_amount", "Highest amount"),
        ],
    },
}
_REQUEST_FILTERS = {
    "status": {
        "type": "choice",
        "field": "status",
        "label": "Status",
        "choices": [
            ("pending_approval", "Pending approval"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("completed", "Completed"),
            ("cancelled", "Cancelled"),
            ("refunded", "Refunded"),
        ],
    },
    "sort": {
        "type": "sort",
        "label": "Sort",
        "choices": [
            ("-created_at", "Newest first"),
            ("created_at", "Oldest first"),
        ],
    },
}
_REVIEW_FILTERS = {
    "status": {
        "type": "choice",
        "field": "status",
        "label": "Status",
        "choices": [
            ("pending_approval", "Pending approval"),
            ("published", "Published"),
            ("hidden", "Hidden"),
        ],
    },
    "sort": {
        "type": "sort",
        "label": "Sort",
        "choices": [
            ("-created_at", "Newest first"),
            ("created_at", "Oldest first"),
            ("rating", "Lowest rating"),
            ("-rating", "Highest rating"),
        ],
    },
}
_REFUND_FILTERS = {
    "status": {
        "type": "choice",
        "field": "status",
        "label": "Status",
        "choices": [
            ("pending", "Pending"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("refunded", "Refunded"),
        ],
    },
    "sort": {
        "type": "sort",
        "label": "Sort",
        "choices": [
            ("-created_at", "Newest first"),
            ("created_at", "Oldest first"),
        ],
    },
}
_PEER_FILTERS = {
    "search": {
        "type": "search",
        "field": "bio",
        "fields": ["bio"],
        "label": "Search",
    },
    "language": {
        "type": "choice",
        "field": "languages",
        "multi": True,
        "autocomplete": True,
        "label": "Language",
        "choices": "neuromancers_network.taxonomy.selectors.language_choices",
        "query": "neuromancers_network.taxonomy.selectors.peer_language_query",
    },
    "country": {
        "type": "choice",
        "field": "countries",
        "multi": True,
        "autocomplete": True,
        "label": "Country",
        "choices": "neuromancers_network.taxonomy.selectors.country_choices",
        "query": "neuromancers_network.taxonomy.selectors.peer_country_query",
    },
    "tag": {
        "type": "choice",
        "field": "tags",
        "multi": True,
        "autocomplete": True,
        "label": "Tag",
        "choices": "neuromancers_network.taxonomy.selectors.tag_choices",
        "query": "neuromancers_network.taxonomy.selectors.peer_tag_query",
    },
    "sort": {
        "type": "sort",
        "label": "Sort",
        "choices": [
            ("-created_at", "Newest first"),
            ("created_at", "Oldest first"),
            ("user", "Member A-Z"),
            ("-user", "Member Z-A"),
        ],
    },
}
# Context models authors may bind into content (block fields, feeds, pages).
WAGTAIL_DAISIE_CONTEXT_MODELS = {
    "user": {
        "label": _("User"),
        "model": "users.User",
        "source": "request.user",
    },
    "meeting": {
        "label": _("Meeting"),
        "model": "meetings.Meeting",
        "source": "url",
        "lookup_field": "meeting_pk",
        "queryset": "neuromancers_network.meetings.selectors.published_meetings",
        "select_related": ["peer"],
        "prefetch_related": ["languages", "countries", "tags"],
        "filters": _MEETING_FILTERS,
    },
    # The edit form page binds the signed-in member's own meeting from ?pk=.
    # A separate binding keeps the public "meeting" binding scoped to
    # published detail pages.
    "editable_meeting": {
        "label": _("Editable meeting"),
        "model": "meetings.Meeting",
        "source": "url",
        "lookup_field": "pk",
        "queryset": "neuromancers_network.meetings.selectors.editable_meetings",
        "select_related": ["peer"],
        "prefetch_related": ["languages", "countries", "tags"],
    },
    "peer_profile": {
        "label": _("Care provider"),
        "model": "peers.PeerProfile",
        "source": "url",
        "lookup_field": "peer_pk",
        "queryset": "neuromancers_network.peers.selectors.approved_peers",
        "select_related": ["user"],
        "prefetch_related": ["languages", "countries", "tags"],
        "filters": _PEER_FILTERS,
    },
    "my_meeting": {
        "label": _("My meetings"),
        "model": "meetings.Meeting",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.my_meetings",
        "select_related": ["peer"],
        "prefetch_related": ["languages", "countries", "tags"],
    },
    "my_availability": {
        "label": _("My availability"),
        "model": "peers.PeerAvailability",
        "source": "request.user",
        "queryset": "neuromancers_network.peers.selectors.my_availability",
    },
    "blocked_user": {
        "label": _("Blocked member"),
        "model": "users.User",
        "source": "request.user",
        "queryset": "neuromancers_network.moderation.selectors.blocked_users",
    },
    "calendar_event": {
        "label": _("Calendar event"),
        "model": "peers.CalendarEvent",
        "source": "request.user",
        "queryset": "neuromancers_network.peers.selectors.peer_calendar_events",
    },
    "review": {
        "label": _("Review"),
        "model": "meetings.Review",
        "source": "url",
        "lookup_field": "review_pk",
        "queryset": "neuromancers_network.meetings.selectors.published_reviews",
    },
    "my_reviews": {
        "label": _("My reviews"),
        "model": "meetings.Review",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.my_reviews",
        "select_related": ["reviewer", "meeting_request__meeting"],
        "filters": _REVIEW_FILTERS,
    },
    "my_authored_reviews": {
        "label": _("Reviews I wrote"),
        "model": "meetings.Review",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.my_authored_reviews",
        "select_related": ["peer", "meeting_request__meeting"],
        "filters": _REVIEW_FILTERS,
    },
    "my_pending_reviews": {
        "label": _("My pending reviews"),
        "model": "meetings.Review",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.my_pending_reviews",
        "select_related": ["reviewer", "meeting_request__meeting"],
    },
    "my_published_reviews": {
        "label": _("My published reviews"),
        "model": "meetings.Review",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.my_published_reviews",
        "select_related": ["reviewer", "meeting_request__meeting"],
    },
    "my_hidden_reviews": {
        "label": _("My hidden reviews"),
        "model": "meetings.Review",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.my_hidden_reviews",
        "select_related": ["reviewer", "meeting_request__meeting"],
    },
    "user_profile": {
        "label": _("Member profile"),
        "model": "users.UserProfile",
        "source": "url",
        "lookup_field": "user__username",
        "queryset": "neuromancers_network.users.selectors.visible_user_profiles",
        "select_related": ["user"],
    },
    "bookmarked_peer": {
        "label": _("Bookmarked care provider"),
        "model": "peers.PeerProfile",
        "source": "request.user",
        "queryset": "neuromancers_network.peers.selectors.bookmarked_peers",
        "select_related": ["user"],
        "prefetch_related": ["languages", "countries", "tags"],
        "filters": _PEER_FILTERS,
    },
    "bookmarked_meeting": {
        "label": _("Bookmarked meeting"),
        "model": "meetings.Meeting",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.bookmarked_meetings",
        "select_related": ["peer"],
        "prefetch_related": ["languages", "countries", "tags"],
        "filters": _MEETING_FILTERS,
    },
    "booking": {
        "label": _("Booking"),
        "model": "meetings.Booking",
        "source": "url",
        "lookup_field": "pk",
        "queryset": "neuromancers_network.meetings.selectors.bookings_for_context",
        "select_related": ["meeting", "meeting__peer", "support_seeker"],
    },
    "my_bookings": {
        "label": _("My bookings"),
        "model": "meetings.Booking",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.user_bookings",
        "select_related": ["meeting", "meeting__peer"],
        "filters": _BOOKING_FILTERS,
    },
    "unpaid_bookings": {
        "label": _("Unpaid bookings"),
        "model": "meetings.Booking",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.unpaid_bookings",
        "select_related": ["meeting", "meeting__peer"],
        "filters": {
            "currency": {
                "type": "choice",
                "field": "meeting__currency",
                "label": "Currency",
                "choices": (
                    "neuromancers_network.meetings.selectors."
                    "unpaid_booking_currency_choices"
                ),
            },
        },
    },
    "host_meeting": {
        "label": _("Host meeting"),
        "model": "meetings.Meeting",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.my_meetings",
        "filters": _MEETING_FILTERS,
    },
    "host_bookings": {
        "label": _("Provider bookings"),
        "model": "meetings.Booking",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.host_bookings",
        "select_related": ["meeting", "meeting__peer", "support_seeker"],
        "filters": _BOOKING_FILTERS,
    },
    "host_request": {
        "label": _("Host booking request"),
        "model": "meetings.MeetingRequest",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.host_requests",
        "select_related": ["meeting", "support_seeker"],
        "filters": _REQUEST_FILTERS,
    },
    "host_refund": {
        "label": _("Host refund request"),
        "model": "meetings.RefundRequest",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.host_refunds",
        "filters": _REFUND_FILTERS,
    },
    "my_refunds": {
        "label": _("My refund requests"),
        "model": "meetings.RefundRequest",
        "source": "request.user",
        "queryset": "neuromancers_network.meetings.selectors.user_refunds",
        "select_related": ["meeting_request__meeting"],
        "filters": _REFUND_FILTERS,
    },
    "peer_application": {
        "label": _("Peer application"),
        "model": "peers.PeerApplication",
        "source": "neuromancers_network.peers.selectors.user_peer_application",
        "form_fields_exclude": [
            "user",
            "status",
            "is_approved",
            "reviewed_by",
            "reviewed_at",
            "acknowledged_at",
            "created_at",
            "updated_at",
        ],
    },
    "peer_application_question": {
        "label": _("Peer application question"),
        "model": "peers.PeerApplicationQuestion",
        "source": "request.user",
        "queryset": (
            "neuromancers_network.peers.selectors.user_peer_application_questions"
        ),
        "select_related": ["asked_by", "answered_by"],
    },
    "refund_request": {
        "label": _("Refund request"),
        "model": "meetings.RefundRequest",
        "source": "url",
        "lookup_field": "pk",
        "queryset": "neuromancers_network.meetings.selectors.refunds_for_context",
        "select_related": [
            "meeting_request__meeting",
            "meeting_request__support_seeker",
        ],
    },
    "notification_preference": {
        "label": _("Notification preferences"),
        "model": "inbox.NotificationPreference",
        "source": "neuromancers_network.inbox.selectors.user_notification_preference",
    },
    "notification": {
        "label": _("Notification"),
        "model": "inbox.Notification",
        "source": "request.user",
        "queryset": "neuromancers_network.inbox.selectors.user_notifications",
        "filters": {
            "unread": {
                "type": "boolean",
                "field": "read_at",
                "label": "Unread",
                "query": "neuromancers_network.inbox.selectors.notification_unread_query",
            },
        },
    },
    "support_ticket": {
        "label": _("Support ticket"),
        "model": "moderation.SupportTicket",
        "source": "request.user",
        "queryset": "neuromancers_network.moderation.selectors.user_support_tickets",
    },
    "tag": {
        "label": _("Tag"),
        "model": "taxonomy.AllowedTag",
        "source": "url",
        "lookup_field": "slug",
        "lookup_in": "path",
    },
    "host_page": {
        "label": _("Current page"),
        "model": "wagtailcore.Page",
        "source": "page",
        "queryset": "neuromancers_network.core.selectors.host_page_only",
    },
    "page_sitewide": {
        "label": _("Every page"),
        "model": "wagtailcore.Page",
        "source": "page",
        "queryset": "neuromancers_network.core.selectors.sitewide_pages",
        "filters": _PAGE_FEED_FILTERS,
    },
    "page_all": {
        "label": _("All descendants"),
        "model": "wagtailcore.Page",
        "source": "page",
        "queryset": "neuromancers_network.core.selectors.all_descendants",
        "filters": _PAGE_FEED_FILTERS,
    },
    "page_children": {
        "label": _("Child pages"),
        "model": "wagtailcore.Page",
        "source": "page",
        "queryset": "neuromancers_network.core.selectors.immediate_children",
        "filters": _PAGE_FEED_FILTERS,
    },
    "page_deeper": {
        "label": _("Deeper pages"),
        "model": "wagtailcore.Page",
        "source": "page",
        "queryset": "neuromancers_network.core.selectors.deeper_descendants",
        "filters": _PAGE_FEED_FILTERS,
    },
    "tag_page_children": {
        "label": _("Tag pages"),
        "model": "core.TagDetailPage",
        "source": "page",
        "queryset": "neuromancers_network.core.selectors.tag_page_children",
        "filters": _PAGE_FEED_FILTERS,
    },
}
# Business notifications are delivered through the internal inbox event bus and
# rendered by admin-authored daisIE EmailTemplates.
WAGTAIL_DAISIE_NOTIFICATION_FROM_EMAIL = DEFAULT_FROM_EMAIL
WAGTAIL_DAISIE_UNSUBSCRIBE_URL_PROVIDER = (
    "neuromancers_network.core.newsletter.unsubscribe_url_for_recipient"
)
# One bridge per inbox event type. `template` matches an EmailTemplate by name
# or template_key (admin-authored); the shared builders resolve the payload and
# the opted-in recipients.
_NOTIFICATION_EVENT_KEYS = [
    "account_created",
    "account_deleted",
    "account_degraded",
    "account_deactivated",
    "account_reactivated",
    "account_deletion_scheduled",
    "account_deletion_cancelled",
    "email_changed",
    "username_changed",
    "user_blocked",
    "user_unblocked",
    "ip_banned",
    "ip_unbanned",
    "email_banned",
    "email_unbanned",
    "report_created",
    "report_resolved",
    "report_rejected",
    "data_export_requested",
    "data_export_ready",
    "peer_published_meeting",
    "peer_approved",
    "peer_application_approved",
    "peer_application_rejected",
    "booking_requested",
    "booking_approved",
    "booking_rejected",
    "booking_paid",
    "booking_completed",
    "booking_cancelled",
    "refund_requested",
    "refund_approved",
    "refund_rejected",
    "refund_refunded",
    "review_created",
    "review_pending_approval",
    "review_published",
    "review_hidden",
    "subscription_created",
    "subscription_cancelled",
    "subscription_paused",
    "subscription_resumed",
    "payment_succeeded",
    "payment_failed",
    "payment_reminder_due",
    "meeting_upcoming",
    "meeting_cancelled",
    "meeting_unpublished",
    "meetings_unpublished",
    "meetings_deleted",
    "session_reminder_1d",
    "session_reminder_1h",
    "calendar_conflict",
]
WAGTAIL_DAISIE_NOTIFICATION_BRIDGES = {
    key: {
        "label": key.replace("_", " ").title(),
        "template": key,
        "context": "neuromancers_network.inbox.bridges.context_from_payload",
        "recipients": "neuromancers_network.inbox.bridges.recipients_from_payload",
    }
    for key in _NOTIFICATION_EVENT_KEYS
}
# Labels must be JSON-serialisable: daisIE injects this dict into the admin via
# json.dumps() (wagtail_daisIE/wagtail_hooks.py). Do not use gettext_lazy here.
WAGTAIL_DAISIE_AUDIENCE_RULES = {
    "not_logged_in": {
        "label": "Not signed in",
        "rule": "neuromancers_network.core.audience.is_not_logged_in",
    },
    "is_newsletter_subscriber": {
        "label": "Newsletter subscriber",
        "rule": "neuromancers_network.core.newsletter.is_newsletter_subscriber",
    },
    "is_not_newsletter_subscriber": {
        "label": "Not a newsletter subscriber",
        "rule": "neuromancers_network.core.newsletter.is_not_newsletter_subscriber",
    },
    "cart_currency_filtered": {
        "label": "Cart filtered by currency",
        "rule": "neuromancers_network.core.audience.cart_currency_filtered",
    },
    "authenticated": {
        "label": "Signed-in members",
        "rule": "neuromancers_network.core.audience.is_authenticated",
        "queryset": "neuromancers_network.core.audience.authenticated_users",
    },
    "peer": {
        "label": "Care providers",
        "rule": "neuromancers_network.core.audience.is_peer",
        "queryset": "neuromancers_network.core.audience.peer_users",
    },
    "is_not_peer": {
        "label": "Signed-in members who are not care providers",
        "rule": "neuromancers_network.core.audience.is_not_peer",
    },
    "verified_peer": {
        "label": "Verified care providers",
        "rule": "neuromancers_network.core.audience.is_verified_peer",
        "queryset": "neuromancers_network.core.audience.verified_peer_users",
    },
    "moderator": {
        "label": "Moderators",
        "rule": "neuromancers_network.core.audience.is_moderator",
        "queryset": "neuromancers_network.core.audience.moderator_users",
    },
    "deactivated": {
        "label": "Deactivated members",
        "rule": "neuromancers_network.core.audience.is_deactivated",
        "queryset": "neuromancers_network.core.audience.deactivated_users",
    },
    "needs_tos_acceptance": {
        "label": "Members yet to accept the Terms",
        "rule": "neuromancers_network.core.audience.needs_tos_acceptance",
        "queryset": ("neuromancers_network.core.audience.needs_tos_acceptance_users"),
    },
    "meeting_host": {
        "label": "Meeting host",
        "rule": "neuromancers_network.core.audience.is_meeting_host",
    },
    "meeting_seeker": {
        "label": "Meeting seeker",
        "rule": "neuromancers_network.core.audience.is_meeting_seeker",
    },
    "meeting_participant": {
        "label": "Meeting participant",
        "rule": "neuromancers_network.core.audience.is_meeting_participant",
    },
    "joining_meeting_host": {
        "label": "Joining an upcoming meeting (host)",
        "rule": (
            "neuromancers_network.core.audience.is_joining_upcoming_meeting_as_host"
        ),
    },
    "joining_meeting_guest": {
        "label": "Joining an upcoming meeting (guest)",
        "rule": (
            "neuromancers_network.core.audience.is_joining_upcoming_meeting_as_guest"
        ),
    },
    "own_profile": {
        "label": "Own profile",
        "rule": "neuromancers_network.core.audience.is_own_profile",
    },
    "own_profile_and_peer": {
        "label": "Care providers viewing their own profile",
        "rule": "neuromancers_network.core.audience.is_peer_owner",
    },
    "own_profile_or_moderator": {
        "label": "Own profile or moderator",
        "rule": "neuromancers_network.core.audience.is_own_profile_or_moderator",
    },
    "bookmark_owner": {
        "label": "Bookmark owner",
        "rule": "neuromancers_network.core.audience.is_bookmark_owner",
    },
    "has_form_submission": {
        "label": "Members with a peer application",
        "rule": "neuromancers_network.core.audience.has_form_submission",
    },
    "has_no_form_submission": {
        "label": "Members without a peer application",
        "rule": "neuromancers_network.core.audience.has_no_form_submission",
    },
    "is_deleting_account": {
        "label": "Members with a pending account deletion",
        "rule": "neuromancers_network.core.audience.is_deleting_account",
    },
    "can_delete_account": {
        "label": "Members who can delete their account",
        "rule": "neuromancers_network.core.audience.can_delete_account",
    },
    "can_cancel_account_deletion": {
        "label": "Members who can cancel a pending deletion",
        "rule": "neuromancers_network.core.audience.can_cancel_account_deletion",
    },
    "can_deactivate_account": {
        "label": "Members who can deactivate their account",
        "rule": "neuromancers_network.core.audience.can_deactivate_account",
    },
    "can_reactivate_account": {
        "label": "Members who can reactivate their account",
        "rule": "neuromancers_network.core.audience.can_reactivate_account",
    },
    "has_peer_profile": {
        "label": "Care providers with a profile",
        "rule": "neuromancers_network.core.audience.has_peer_profile",
    },
    "has_peer_application": {
        "label": "Members with a provider application",
        "rule": "neuromancers_network.core.audience.has_peer_application",
    },
    "peer_application_pending": {
        "label": "Provider applications pending",
        "rule": "neuromancers_network.core.audience.peer_application_pending",
        "queryset": (
            "neuromancers_network.core.audience.peer_application_pending_users"
        ),
    },
    "peer_application_additional_information_needed": {
        "label": "Provider applications awaiting additional information",
        "rule": (
            "neuromancers_network.core.audience."
            "peer_application_additional_information_needed"
        ),
        "queryset": (
            "neuromancers_network.core.audience."
            "peer_application_additional_information_needed_users"
        ),
    },
    "peer_application_rejected": {
        "label": "Provider applications rejected",
        "rule": "neuromancers_network.core.audience.peer_application_rejected",
        "queryset": (
            "neuromancers_network.core.audience.peer_application_rejected_users"
        ),
    },
    "no_peer_application": {
        "label": "Members with no provider application",
        "rule": "neuromancers_network.core.audience.no_peer_application",
        "queryset": "neuromancers_network.core.audience.no_peer_application_users",
    },
    "peer_application_approved_unacknowledged": {
        "label": "Approved providers yet to acknowledge approval",
        "rule": (
            "neuromancers_network.core.audience."
            "peer_application_approved_unacknowledged"
        ),
        "queryset": (
            "neuromancers_network.core.audience."
            "peer_application_approved_unacknowledged_users"
        ),
    },
    "can_apply_as_peer": {
        "label": "Members who can apply as a care provider",
        "rule": "neuromancers_network.core.audience.can_apply_as_peer",
    },
    "has_accepted_provider_agreement": {
        "label": "Care providers who accepted the agreement",
        "rule": "neuromancers_network.core.audience.has_accepted_provider_agreement",
    },
    "can_accept_provider_agreement": {
        "label": "Care providers who can accept the agreement",
        "rule": "neuromancers_network.core.audience.can_accept_provider_agreement",
    },
    "has_connected_stripe": {
        "label": "Care providers with a connected Stripe account",
        "rule": "neuromancers_network.core.audience.has_connected_stripe",
    },
    "has_completed_kyc": {
        "label": "Care providers with completed KYC",
        "rule": "neuromancers_network.core.audience.has_completed_kyc",
    },
    "has_active_plan": {
        "label": "Care providers with an active plan",
        "rule": "neuromancers_network.core.audience.has_active_plan",
    },
    "has_paused_plan": {
        "label": "Care providers with a paused plan",
        "rule": "neuromancers_network.core.audience.has_paused_plan",
    },
    "has_past_due_plan": {
        "label": "Care providers with a past-due plan",
        "rule": "neuromancers_network.core.audience.has_past_due_plan",
    },
    "has_cancelled_plan": {
        "label": "Care providers with a plan cancelling at period end",
        "rule": "neuromancers_network.core.audience.has_cancelled_plan",
    },
    "has_plan": {
        "label": "Care providers with a current plan",
        "rule": "neuromancers_network.core.audience.has_plan",
    },
    "can_start_plan": {
        "label": "Care providers who can start a plan",
        "rule": "neuromancers_network.core.audience.can_start_plan",
    },
    "can_connect_stripe": {
        "label": "Care providers who can connect Stripe",
        "rule": "neuromancers_network.core.audience.can_connect_stripe",
    },
    "can_open_stripe_dashboard": {
        "label": "Care providers who can open the Stripe dashboard",
        "rule": "neuromancers_network.core.audience.can_open_stripe_dashboard",
    },
    "can_disconnect_stripe": {
        "label": "Care providers who can disconnect Stripe",
        "rule": "neuromancers_network.core.audience.can_disconnect_stripe",
    },
    "has_active_calendar_feed": {
        "label": "Members with an active calendar feed",
        "rule": "neuromancers_network.core.audience.has_active_calendar_feed",
    },
    "can_rotate_calendar_feed": {
        "label": "Members who can rotate their calendar feed",
        "rule": "neuromancers_network.core.audience.can_rotate_calendar_feed",
    },
    "can_revoke_calendar_feed": {
        "label": "Members who can turn off their calendar feed",
        "rule": "neuromancers_network.core.audience.can_revoke_calendar_feed",
    },
    "has_active_data_export": {
        "label": "Members with an export in progress",
        "rule": "neuromancers_network.core.audience.has_active_data_export",
    },
    "has_recent_data_export": {
        "label": "Members with a recent data export",
        "rule": "neuromancers_network.core.audience.has_recent_data_export",
    },
    "can_request_data_export": {
        "label": "Members who can request a data export",
        "rule": "neuromancers_network.core.audience.can_request_data_export",
    },
}
# Only consulted when a page's audience denial behaviour is "redirect".
WAGTAIL_DAISIE_AUDIENCE_DENIED_HOOK = (
    "neuromancers_network.core.audience.audience_denied_url"
)
WAGTAIL_DAISIE_FORM_FIELD_TYPES = {
    "document": {
        "label": _("Document upload"),
        "field": "django.forms.FileField",
        "widget": "django.forms.ClearableFileInput",
        "css": "file-input w-full",
        "is_upload": True,
        "handler": "neuromancers_network.core.uploads.store_document",
        "validators": ["neuromancers_network.core.validators.validate_document"],
    },
    "image": {
        "label": _("Image upload"),
        "field": "django.forms.ImageField",
        "widget": "django.forms.ClearableFileInput",
        "css": "file-input w-full",
        "is_upload": True,
        "handler": "neuromancers_network.users.avatar.store_image",
        "validators": ["neuromancers_network.core.validators.validate_image"],
    },
    "attachments": {
        "label": _("Attachments"),
        "display": "attachments",
        "multiple": True,
        "is_upload": True,
        "handler": "neuromancers_network.core.uploads.store_document",
        "validators": ["neuromancers_network.core.validators.validate_document"],
        "collection_validators": [
            "neuromancers_network.core.validators.validate_attachments",
        ],
    },
    "autocomplete": {
        "label": _("Autocomplete"),
        "field": "django.forms.MultipleChoiceField",
        "widget": "wagtail_daisIE.widgets.DaisieAutocompleteSelectMultiple",
        "choices": "neuromancers_network.taxonomy.selectors.tag_choices",
        "css": "select w-full",
    },
    "duration_tiers": {
        "label": _("Duration tiers"),
        "field": "neuromancers_network.meetings.tier_fields.DurationTiersField",
        "widget": "neuromancers_network.meetings.tier_fields.DurationTiersWidget",
    },
}
WAGTAIL_DAISIE_FORM_UPLOAD_HANDLER = "neuromancers_network.core.uploads.store_document"
WAGTAIL_DAISIE_APPROVAL_WORKFLOWS = {
    "peer_application": {
        "label": "Peer application",
        "model": "peers.PeerApplication",
        "approval_field": "is_approved",
        "handler": "neuromancers_network.peers.workflows.approve_peer_application",
    },
}
WAGTAIL_DAISIE_ACTIONS = {
    "meetings.create": {
        "label": _("Create meeting"),
        "handler": "neuromancers_network.meetings.actions.meetings_create",
    },
    "meetings.publish": {
        "label": _("Publish meeting"),
        "handler": "neuromancers_network.meetings.actions.meetings_publish",
    },
    "meetings.unpublish": {
        "label": _("Unpublish meeting"),
        "handler": "neuromancers_network.meetings.actions.meetings_unpublish",
    },
    "meetings.archive": {
        "label": _("Archive meeting"),
        "handler": "neuromancers_network.meetings.actions.meetings_archive",
    },
    "meetings.delete": {
        "label": _("Delete meeting"),
        "handler": "neuromancers_network.meetings.actions.meetings_delete",
    },
    "meetings.unpublish_all": {
        "label": _("Unpublish all meetings"),
        "handler": "neuromancers_network.meetings.actions.meetings_unpublish_all",
    },
    "meetings.delete_all": {
        "label": _("Delete all meetings"),
        "handler": "neuromancers_network.meetings.actions.meetings_delete_all",
    },
    "meetings.restore_default_terms": {
        "label": _("Restore default terms"),
        "handler": "neuromancers_network.meetings.actions.meetings_restore_default_terms",
    },
    "meetings.apply_terms_template": {
        "label": _("Apply terms template"),
        "handler": "neuromancers_network.meetings.actions.meetings_apply_terms_template",
    },
    "availability.create": {
        "label": _("Add availability"),
        "handler": "neuromancers_network.peers.actions.availability_create",
    },
    "availability.delete": {
        "label": _("Remove availability"),
        "handler": "neuromancers_network.peers.actions.availability_delete",
    },
    "bookings.checkout": {
        "label": _("Book and pay"),
        "handler": "neuromancers_network.meetings.actions.bookings_checkout",
    },
    "bookings.checkout_many": {
        "label": _("Pay for selected bookings"),
        "handler": "neuromancers_network.meetings.actions.bookings_checkout_many",
    },
    "bookings.checkout_all": {
        "label": _("Pay all bookings in this currency"),
        "handler": "neuromancers_network.meetings.actions.bookings_checkout_all",
    },
    "bookings.approve": {
        "label": _("Approve booking"),
        "handler": "neuromancers_network.meetings.actions.bookings_approve",
    },
    "bookings.reject": {
        "label": _("Reject booking"),
        "handler": "neuromancers_network.meetings.actions.bookings_reject",
    },
    "bookings.revoke": {
        "label": _("Revoke booking"),
        "handler": "neuromancers_network.meetings.actions.bookings_revoke",
    },
    "refunds.approve": {
        "label": _("Approve refund"),
        "handler": "neuromancers_network.meetings.actions.refunds_approve",
    },
    "refunds.reject": {
        "label": _("Reject refund"),
        "handler": "neuromancers_network.meetings.actions.refunds_reject",
    },
    "review.approve": {
        "label": _("Approve review"),
        "handler": "neuromancers_network.meetings.actions.review_approve",
    },
    "review.hide": {
        "label": _("Hide review"),
        "handler": "neuromancers_network.meetings.actions.review_hide",
    },
    "bookings.request": {
        "label": _("Request booking"),
        "handler": "neuromancers_network.meetings.actions.bookings_request",
    },
    "bookings.request_refund": {
        "label": _("Request refund"),
        "handler": "neuromancers_network.meetings.actions.bookings_request_refund",
    },
    "bookmark.toggle_peer": {
        "label": _("Bookmark care provider"),
        "handler": "neuromancers_network.bookmarks.actions.toggle_peer",
    },
    "bookmark.toggle_meeting": {
        "label": _("Bookmark meeting"),
        "handler": "neuromancers_network.bookmarks.actions.toggle_meeting",
    },
    "peers.answer_question": {
        "label": _("Answer application question"),
        "handler": "neuromancers_network.peers.actions.peer_answer_question",
        "fields": [
            {
                "type": "textarea",
                "name": "answer",
                "label": _("Your answer"),
                "required": True,
                "rows": 6,
            },
        ],
    },
    "peer.connect_stripe": {
        "label": _("Connect Stripe"),
        "handler": "neuromancers_network.peers.actions.peer_connect_stripe",
    },
    "peer.subscribe": {
        "label": _("Subscribe as a care provider"),
        "handler": "neuromancers_network.peers.actions.peer_subscribe",
    },
    "peer.open_stripe_dashboard": {
        "label": _("Manage finances"),
        "handler": "neuromancers_network.peers.actions.peer_open_stripe_dashboard",
    },
    "peer.open_customer_portal": {
        "label": _("Manage subscription"),
        "handler": "neuromancers_network.peers.actions.peer_open_customer_portal",
    },
    "peer.accept_provider_agreement": {
        "label": _("Accept provider agreement"),
        "handler": "neuromancers_network.peers.actions.peer_accept_provider_agreement",
    },
    "peer.stripe_disconnect": {
        "label": _("Disconnect Stripe"),
        "handler": "neuromancers_network.peers.actions.peer_stripe_disconnect",
    },
    "accept_tos": {
        "label": _("Accept Terms and Conditions"),
        "handler": "neuromancers_network.users.actions.accept_tos",
    },
    "account.deactivate": {
        "label": _("Deactivate account"),
        "handler": "neuromancers_network.users.actions.account_deactivate",
    },
    "account.reactivate": {
        "label": _("Reactivate account"),
        "handler": "neuromancers_network.users.actions.account_reactivate",
    },
    "account.revoke_sessions": {
        "label": _("Sign out everywhere"),
        "handler": "neuromancers_network.users.actions.account_revoke_sessions",
    },
    "account.revoke_other_sessions": {
        "label": _("Sign out other devices"),
        "handler": "neuromancers_network.users.actions.account_revoke_other_sessions",
    },
    "account.logout": {
        "label": _("Sign out"),
        "handler": "neuromancers_network.users.actions.account_logout",
    },
    "calendar.revoke_token": {
        "label": _("Revoke calendar feed"),
        "handler": "neuromancers_network.core.actions.calendar_revoke_token",
    },
    "calendar.rotate_token": {
        "label": _("Rotate calendar feed"),
        "handler": "neuromancers_network.core.actions.calendar_rotate_token",
    },
    "account.delete_request": {
        "label": _("Delete my account"),
        "handler": "neuromancers_network.moderation.actions.account_delete_request",
    },
    "user.block": {
        "label": _("Block member"),
        "handler": "neuromancers_network.moderation.actions.user_block",
    },
    "user.unblock": {
        "label": _("Unblock member"),
        "handler": "neuromancers_network.moderation.actions.user_unblock",
    },
    "data.export_request": {
        "label": _("Request my data"),
        "handler": "neuromancers_network.moderation.actions.data_export_request",
    },
    # Settings-page sections (rendered by an app template override).
    "settings.account": {
        "label": _("Account settings"),
        "handler": "neuromancers_network.users.settings.action_handler",
    },
    "settings.notifications": {
        "label": _("Notification settings"),
        "handler": "neuromancers_network.users.settings.action_handler",
    },
    "notifications.mark_read": {
        "label": _("Mark notification read"),
        "handler": "neuromancers_network.inbox.actions.notifications_mark_read",
    },
    "notifications.mark_all_read": {
        "label": _("Mark all notifications read"),
        "handler": "neuromancers_network.inbox.actions.notifications_mark_all_read",
    },
    "notifications.delete": {
        "label": _("Delete notification"),
        "handler": "neuromancers_network.inbox.actions.notifications_delete",
    },
    **PROFILE_ACTION_CONFIG,
}
WAGTAIL_DAISIE_DETAIL_PAGES = {
    "meeting": {
        "label": "Meeting",
        "model": "meetings.Meeting",
        "page_type": "neuromancers_network.core.models.pages.MeetingDetailPage",
        "parent": "neuromancers_network.core.models.pages.MeetingIndexPage",
        "template_page": (
            "neuromancers_network.core.models.pages.MeetingDetailTemplate"
        ),
        "generated_index": (
            "neuromancers_network.core.models.pages.MeetingGeneratedPagesIndexPage"
        ),
        "lookup_field": "pk",
        "publish_field": "is_live",
        "title_source": "title",
        "slug_source": "title",
        "on_delete": "page",
    },
    "peer_profile": {
        "label": "Care provider",
        "model": "peers.PeerProfile",
        "page_type": "neuromancers_network.core.models.pages.PeerProfileDetailPage",
        "parent": "neuromancers_network.core.models.pages.PeerIndexPage",
        "template_page": "neuromancers_network.core.models.pages.PeerDetailTemplate",
        "generated_index": (
            "neuromancers_network.core.models.pages.PeerGeneratedPagesIndexPage"
        ),
        "lookup_field": "pk",
        "publish_field": "is_live",
        "title_source": "display_title",
        "slug_source": "username",
        "on_delete": "page",
    },
    "review": {
        "label": "Review",
        "model": "meetings.Review",
        "page_type": "neuromancers_network.core.models.pages.ReviewDetailPage",
        "parent": "neuromancers_network.core.models.pages.ReviewIndexPage",
        "template_page": (
            "neuromancers_network.core.models.pages.ReviewDetailTemplate"
        ),
        "generated_index": (
            "neuromancers_network.core.models.pages.ReviewGeneratedPagesIndexPage"
        ),
        "lookup_field": "pk",
        "publish_field": "is_live",
        "title_source": "display_title",
        "slug_source": "pk",
        "on_delete": "page",
    },
    "user_profile": {
        "label": "Member profile",
        "model": "users.User",
        "page_type": "neuromancers_network.core.models.pages.UserProfilePage",
        "parent": "neuromancers_network.core.models.pages.ProfileIndexPage",
        "template_page": (
            "neuromancers_network.core.models.pages.UserProfileDetailTemplate"
        ),
        "generated_index": (
            "neuromancers_network.core.models.pages.ProfileGeneratedPagesIndexPage"
        ),
        "lookup_field": "username",
        "publish_field": "",
        "title_source": "display_name",
        "slug_source": "username",
        "on_delete": "page",
    },
    "booking": {
        "label": "Booking",
        "model": "meetings.Booking",
        "page_type": "neuromancers_network.core.models.pages.BookingDetailPage",
        "parent": "neuromancers_network.core.models.pages.HomePage",
        "template_page": (
            "neuromancers_network.core.models.pages.BookingDetailTemplate"
        ),
        "generated_index": (
            "neuromancers_network.core.models.pages.BookingGeneratedPagesIndexPage"
        ),
        "lookup_field": "pk",
        "publish_field": "",
        "title_source": "display_title",
        "slug_source": "pk",
        "on_delete": "page",
    },
    "refund_request": {
        "label": "Refund request",
        "model": "meetings.RefundRequest",
        "page_type": ("neuromancers_network.core.models.pages.RefundRequestDetailPage"),
        "parent": "neuromancers_network.core.models.pages.HomePage",
        "template_page": (
            "neuromancers_network.core.models.pages.RefundRequestDetailTemplate"
        ),
        "generated_index": (
            "neuromancers_network.core.models.pages."
            "RefundRequestGeneratedPagesIndexPage"
        ),
        "lookup_field": "pk",
        "publish_field": "",
        "title_source": "display_title",
        "slug_source": "pk",
        "on_delete": "page",
    },
    "tag": {
        "label": "Tag",
        "model": "taxonomy.AllowedTag",
        "page_type": "neuromancers_network.core.models.pages.TagDetailPage",
        "parent": "neuromancers_network.core.models.pages.TagIndexPage",
        "template_page": "neuromancers_network.core.models.pages.TagDetailTemplate",
        "generated_index": (
            "neuromancers_network.core.models.pages.TagGeneratedPagesIndexPage"
        ),
        "lookup_field": "slug",
        "lookup_in": "path",
        "publish_field": "is_active",
        "title_source": "name",
        "slug_source": "slug",
        "on_delete": "page",
    },
}
# https://pypi.org/project/draftail-text-utils/
# Drive the Draftail editor's colour palette and font pickers from the default
# DaisyUI theme. COLORS uses a CALLABLE (daisIE exposes get_draftail_color_palette);
# FONT_FAMILIES/FONT_URLS use a MODULE because draftail_text_utils reads module-level
# list attributes, so core.draftail_palette lazily re-exports the daisIE font helpers.
DRAFTAIL_TEXT_UTILS = {
    "COLORS": {
        "CALLABLE": "wagtail_daisIE.utils.get_draftail_color_palette",
    },
    "FONT_FAMILIES": {
        "MODULE": "neuromancers_network.core.draftail_palette",
    },
    "FONT_URLS": {
        "MODULE": "neuromancers_network.core.draftail_palette",
    },
    # Let authors link text to a resolved context value (e.g. ``{{ user.url }}``);
    # daisIE feeds the editor's dynamic-link control and resolves them at render.
    "FEATURES": {"DYNAMIC_LINK": True},
}
