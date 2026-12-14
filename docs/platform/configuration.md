# Configuration

## Environment variables

The authoritative list is `.env.example` and
[`../infra/coolify-env-mapping.md`](../infra/coolify-env-mapping.md). The
important ones:

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Django secret **and the key-encryption key (KEK)** for encrypted integration secrets. |
| `DJANGO_SETTINGS_MODULE` | `config.settings.production` in deployed environments. |
| `DATABASE_URL` | PostgreSQL connection URL. |
| `REDIS_URL` / cache URLs | Cache and Celery broker/result backend. |
| `TAILWIND_CSS_API` | Internal Go sidecar compiler URL (`http://go:6060/compile` in Compose). |
| `TAILWIND_CSS_API_TOKEN` | Non-empty token switches JIT to the Python-only transport; Coolify generates it as `SERVICE_HEX_64_TAILWINDJIT`. |
| `TAILWIND_CSS_TIMEOUT` | Compiler HTTP timeout in seconds (default 40). |
| `DJANGO_AWS_*`, `AWS_*` | Media storage and private exports storage. |
| `STRIPE_*` (optional bootstrap) | Legacy environment bootstrap; runtime Stripe keys are database settings. |

Model/service API keys (Stripe, Whereby, Daily, GetPronto, SMTP) are **not**
environment variables in normal operation — they are Wagtail settings edited in
the admin and encrypted at rest. See the
[secrets runbook](../infra/secrets-runbook.md) for storage and rotation.

## Dependency hygiene

Direct dependencies are kept only when this repository, tests or CI call them.
The evidence for removals and retained packages:

| Dependency | Evidence | Action |
|---|---|---|
| `django-cors-headers` | App and middleware only; no `CORS_*` settings or origins were configured. | Removed. |
| `django-filter` | No direct `django_filters` imports; Wagtail uses it transitively via `wagtail.admin.filters`. | Direct pin removed. |
| `django-model-utils` | No imports or model bases. | Removed. |
| `python-slugify` | No imports; the codebase uses Django’s `slugify` and Wagtail’s `cautious_slugify`. | Removed. |
| `flower` | Only the local compose stack and local image use it. | Moved to the dev dependency group; production no longer ships it. |
| `django-auditlog` | App is installed but no models are registered anywhere in repo history. | Retained to avoid orphaning audit tables/data; revisit with a data-retention decision. |
| `django-smart-ratelimit` | Used for client-IP extraction and calendar OAuth/manual-sync endpoint throttling. | Retained. |
| `faker` | `neuromancers_network.core.demo_data` imports it for demo data. | Retained. |

## Encrypted settings

`core/models/settings.py` uses `EncryptedCharField` (`core/fields.py`) for:

- `StripeSettings.secret_key`, `webhook_secret`, `client_id`
- `EmailSettings.password`
- `IntegrationSettings.getpronto_api_key`, `whereby_api_key`, `daily_api_key`,
  `whereby_webhook_secret`, `daily_webhook_secret`, `google_client_secret`,
  `microsoft_client_secret`
- `CalendarConnection.access_token`, `refresh_token`, `public_feed_url`

Fernet keys are derived as `urlsafe_b64encode(sha256(DJANGO_SECRET_KEY))`
(`core/crypto.py`). Empty `DJANGO_SECRET_KEY` fails fast. Secret inputs are
masked; leaving one blank keeps the stored value. Rotating the KEK makes existing
ciphertext unreadable — `manage.py check` reports `core.E001` and the runbook
documents recovery ([rotation procedure](../infra/secrets-runbook.md#rotating-django_secret_key-encrypted-database-settings)).
Secret fields are excluded from Wagtail revisions (the settings models are not
revision-enabled).

## Runtime settings models

| Model | Controls |
|---|---|
| `StripeSettings` | Keys, charge type, application fee, tax mode, Connect country/onboarding URLs, subscriptions toggle. |
| `IntegrationSettings` | Meeting provider, room prefix, join-window lead, provider/webhook keys, calendar sync providers and bounds. |
| `LocalizationSettings` | Offered languages, default language, display currency, exchange-rate source and manual rates. |
| `AccountSettings` | Deletion grace and re-registration cooldown. |
| `ModerationSettings` | Blocked username defaults. |
| `NotificationSettings` | Default opt-outs and transactional events. |
| `ScriptsSetting` | Admin-authored head/body scripts. |
| `ConsentSettings` | Banner copy and policy version. |

## Calendar sync

Calendar conflict sync is off by default (`IntegrationSettings.calendar_sync_enabled`).
When enabled, members may connect one calendar per provider:

- **Google Calendar** — OAuth client with redirect URI
  `https://<canonical-domain>/calendar/connect/google/callback/`. Request
  `openid email` and `calendar.events.readonly`; use `access_type=offline` and
  `prompt=consent` so refresh tokens are issued.
- **Microsoft 365 / Outlook** — Entra app registration with redirect URI
  `https://<canonical-domain>/calendar/connect/microsoft/callback/`. Request
  `openid profile email offline_access` and `Calendars.Read`. The configured
  tenant (`common` by default) may require an administrator to grant consent.
- **Apple Calendar / public ICS** — no OAuth. Members paste a public
  `webcal://` or `https://` link. The link is validated against SSRF rules,
  fetched with a 10-second timeout and 5 MB cap, and stored encrypted.

`calendar_sync_interval_minutes` (5–1440, default 60) controls automatic sync.
`calendar_conflict_horizon_days` (1–90, default 30) bounds how far ahead busy
windows are fetched. The manual “Sync now” action is throttled per connection.
Only busy/tentative windows and opaque provider event ids are stored; titles,
descriptions, attendees and locations are never persisted.

## Atomised profile action keys

Profile settings use generated action keys:

- `settings.user_profile.<field>` for member fields, including calendar
  visibility (`show_calendar`, `show_peer_meeting_details`,
  `show_group_meeting_details`).
- `settings.peer_profile.<field>` for provider profile and review fields.
- `settings.user_profile.profile_picture` for the avatar upload.

`PROFILE_ACTION_CONFIG` in `users/profile_sections.py` is spread into
`WAGTAIL_DAISIE_ACTIONS`, so the Wagtail admin action dropdown, form builder,
Dashboard seeding and tests cannot drift apart. Do not hand-register these keys.

The grouped `settings.profile` and `settings.privacy` actions and the legacy
`profile.*` actions were removed. `profile.save_notification_preferences` is
retired; notification opt-outs use `settings.notifications` only.

## Migrations and seed data

Bootstrap is split by environment:

| Context | Entry point | What runs |
|---------|-------------|-----------|
| Local development | `compose/local/django/start` | `migrate`, `seed_app`, `ensure_superuser --require`, then `runserver_plus`. |
| Production web | `compose/production/django/start` | Gunicorn; static assets were collected at image build. |
| Production init | `compose/production/django/start-init` → `manage.py bootstrap` | `migrate`, `seed_app`, `ensure_superuser --require`, then the bootstrap state is marked complete. |

The production image runs `collectstatic` and `compilemessages` in the build
stage with `config.settings.build`, which needs no runtime secrets. The web
container therefore does not write `staticfiles` or translation catalogues at
startup.

Production `django-init` is a one-shot asynchronous Compose service. The web
health check covers liveness only; Ansible polls `/api/ready` after deployment
and fails the deploy when bootstrap does not complete. On a fresh database,
run the init synchronously once before the first deployment (see
[operator guide](../infra/operator-guide.md#fresh-database-exception)).

`seed_app` is the single code-owned content pipeline for local startup,
production bootstrap and `reset_content`. It converges themes, pages, forms,
feeds, menus, error pages, cookies, auth pages, help rows, the Dashboard body
and email templates to the committed values, and validates detail pages.
Admin edits to those code-owned objects are overwritten; user-owned data is
never touched. `seed_pages` remains available for targeted, non-force runs.
`seed_themes`, `seed_error_pages`, `seed_cookies` and `seed_periodic_tasks`
reconcile the remaining code-owned content, and `validate_detail_pages`
checks the detail-page structure after seeding.
Admin edits to overwritten content are lost on deploy.

## Email address validation

`django-email-validators==0.8.0` is applied through
`neuromancers_network/users/email_validators.py`. The policy is:

- reject disposable domains on signup, add-email and admin create/edit;
- reject likely provider typos (for example `gmai.com`);
- enforce case-insensitive uniqueness, Gmail dot-insensitivity and
  `+tag` subaddress-insensitivity against both `User` and allauth
  `EmailAddress`;
- keep MX deliverability checks off by default.

Settings:

- `EMAIL_VALIDATION_CHECK_MX` — default `False`. When enabled, validation
  performs a DNS MX lookup and can add latency; failures fail open.
- `EMAIL_VALIDATION_DOT_INSENSITIVE` — default `True`.
- `EMAIL_VALIDATION_SUBADDRESS_INSENSITIVE` — default `True`.

Existing users are not revalidated. Raw ORM writes and management commands
(`objects.create()`, `save()`, seeds and purge tombstones) bypass model
validators; forms and `full_clean()` paths enforce them. Signup duplicate
variants use allauth's enumeration-safe flow rather than showing an
“already exists” error.

The atomised profile release adds one destructive migration
(`users.0003_delete_profile_edit_form_page`). Take a database backup first.
Normal deployment applies it through `manage.py bootstrap`, which runs
`migrate` followed by `seed_app` (including `seed_dashboard --force`); if
applying it manually, run `migrate`, then `seed_dashboard --force`, then
`fixtree`. The migration deletes `ProfileEditFormPage` page rows, revisions and
form submissions irreversibly; a rollback recreates empty tables only.

## Feature flags and settings of note

- `IntegrationSettings.meeting_provider` — `whereby` or `daily`.
- `IntegrationSettings.joining_lead_minutes` — join window lead.
- `StripeSettings.subscription_enabled` — server-enforced subscribe gate.
- `StripeSettings.charge_type` — `direct` or `destination` (`separate` retired).
- `PeerProfile.reviews_require_approval` / `accepts_reviews` — per-peer review
  policy.
- `ConsentSettings.policy_version` — bump to re-ask for consent.
