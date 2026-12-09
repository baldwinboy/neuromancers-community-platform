# Architecture

## Stack

- **Django 6** with **Wagtail 8** for the admin, pages, snippets and search.
- **wagtail-daisIE 3.5** provides the design system, blocks, feeds, form pages,
  detail pages, actions, audiences and notification bridges.
- **PostgreSQL** for data; **Redis** for cache and Celery; **S3-compatible**
  storage for media and private exports.
- **Celery** (with `django_celery_beat`) for recurring tasks and webhook-adjacent
  work.
- Containers are built from `compose/` and deployed via Coolify (see
  [`../infra/deployment-pipeline.md`](../infra/deployment-pipeline.md)).

## Application layout

`LOCAL_APPS` in `config/settings/base.py` lists the project apps:

| App | Responsibility |
|---|---|
| `core` | Site pages/detail pages, settings models, search, consent/scripts, help, audit, uploads. |
| `users` | Custom user, profiles, identity controls, sessions, signup. |
| `peers` | Peer profiles/applications, subscriptions, availability, calendar. |
| `meetings` | Meetings, bookings, requests, reviews, refunds, join logic, selectors/actions. |
| `payments` | Stripe Connect, charges, webhook sync, secrets-aware helpers. |
| `taxonomy` | Tags/groups, languages, countries. |
| `inbox` | Event bus, notification materialisation, email bridges, reminders. |
| `moderation` | Bans, blocks, support tickets, exports, account deletion, visibility. |
| `analytics` | Ledgers, metrics, admin dashboard, API and chart block. |

Settings are split under `config/settings/` (`base.py`, `local.py`, `test.py`,
`production.py`). Environment-driven values are documented in
[Configuration](configuration.md).

## Request flow

1. Middleware (`config/settings/base.py`): security, sessions, locale, the
   project `LocalizationMiddleware`, `ConsentVaryMiddleware`, htmx/daIsIE
   middleware.
2. Wagtail serves pages; generated `ModelDetailPage` subclasses in
   `core/models/pages.py` live under admin-only `GeneratedPagesIndexPage`
   containers, render the shared `ModelDetailTemplate` body, resolve their own
   source and enforce visibility in `core/wagtail_hooks.py`. Public URLs omit
   the generated-index segment.
3. Admin-authored data components use daisIE feeds/actions; action handlers live
   in each app's `actions.py` (registered in `WAGTAIL_DAISIE_ACTIONS`).
4. Domain writes go through models/services; side effects are emitted onto the
   inbox event bus and to daisIE email bridges.

## Profile settings pipeline

Atomised profile settings are driven by one pure registry:

1. `users/profile_sections.py` declares the six Profile headers and 23 fields.
2. The registry generates `PROFILE_ACTION_CONFIG`, which `config/settings/base.py`
   spreads into `WAGTAIL_DAISIE_ACTIONS`.
3. `users/profile_forms.py` builds one cached single-field `ModelForm` per
   section with `modelform_factory`; JSON and avatar sections use dedicated
   fields/forms.
4. `users/settings.py` maps every action key to a form factory and exposes the
   shared `/dashboard/forms/<key>/` endpoint.
5. `templates/users/settings/_section.html` renders the form; the Dashboard
   wrapper htmx-loads it when the section is revealed.

The endpoint checks authentication, rejects unknown keys with 404, and returns
404 for provider-only sections when the member has no `PeerProfile`. It saves
only the section's own field and returns the saved fragment for htmx or a
redirect for non-htmx posts.

## Layering conventions

- **Models** own data and invariants (`clean`, transitions, `display_title`).
- **Selectors** (`*/selectors.py`) are read-only and viewer-scoped.
- **Actions** (`*/actions.py`) handle POSTed daisIE actions and authorise.
- **Services** (`*/services.py`) coordinate multi-step writes and remote calls.
- **Signals** (`*/signals.py`) emit events and keep projections in sync —
  failure-isolated by design.

## Migrations and block serialization

Migrations are committed with each change. daisIE 3.5 serialises blocks by a
stable registry key, so page-body migrations are smaller; new blocks still
require `makemigrations` for every app whose StreamFields inherit the shared
block list (see [daisIE integration](daisie.md)).
