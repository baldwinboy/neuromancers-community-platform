# ROADMAP

## Status legend

- **Ready** — unblocked and ready to start.
- **Blocked** — cannot start until blocking stories are complete.
- **In progress** — implementation started.
- **Done** — acceptance criteria and verification complete.

# Epic: Email campaigns and template coverage

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| EMAIL-1 | Support one user, many users, one/many audiences and all users | Ready | — |
| EMAIL-2 | Seed every auth and notification email template | Blocked | — |
| EMAIL-3 | Email verification and release gate | Blocked | EMAIL-1, EMAIL-2 |

---

## EMAIL-1 — Support one user, many users, one/many audiences and all users

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** EMAIL-3

### Task

Extend one-time campaign recipient selection and add CMS sending.

### Acceptance criteria

- [ ] One user, many users, one audience, many audiences and all users are supported.
- [ ] CMS can send a one-off campaign.
- [ ] Sending is idempotent and logged.
- [ ] Many audiences use `EmailCampaign.audiences` (shipped in daisIE 4.0.0); no upstream work is required.

---

## EMAIL-2 — Seed every auth and notification email template

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** EMAIL-3

### Task

Audit and seed every allauth email and notification event type.

### Acceptance criteria

- [ ] Every allauth email has a seeded template.
- [ ] Every `NotificationEventType` has a seeded template.
- [ ] Templates use the theme and standard user-friendly body copy.
- [ ] Missing-template fallbacks are not used in normal operation.

---

## EMAIL-3 — Email verification and release gate

**Status:** Blocked (not started)
**Blocked by:** EMAIL-1, EMAIL-2
**Blocks:** Release

### Task

Verify campaign recipient selection, sending and template coverage.

### Acceptance criteria

- [ ] Focused tests pass.
- [ ] Template coverage audit passes.

---

# Epic: Calendar management, external sync and conflict alerts

## Locked decisions

- The read-only ICS feed remains the outbound “add to calendar” path for every provider.
- Google Calendar and Microsoft 365/Outlook use **read-only OAuth** connections.
- Apple Calendar and other public calendars use a **public ICS link** (`webcal://` normalised to `https://`); no Apple OAuth.
- Sync is **pull-only**: fetch external busy windows, detect overlaps, notify the member. No outbound event creation or two-way sync.
- Only busy/tentative windows and opaque provider event ids are stored. Event titles, descriptions, attendees and locations are never stored.
- One connection per provider per member.
- Public calendar links and OAuth tokens are secrets: encrypted at rest, masked in the UI and never logged.
- Manual “Sync now” is available for every connection and is queued through Celery.
- Conflict alerts use the existing inbox event bus and email bridge, and respect member notification preferences.
- Public-link fetching must be SSRF-protected: HTTPS only, public IPs only, redirect re-validation, size/time limits and content-type checks.
- No new runtime dependency: stdlib `urllib.request`, existing `icalendar`, and `python-dateutil` (already an `icalendar` dependency).
- Apple/public-link conflict detection is limited by what the published calendar exposes; no remote revoke is possible.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| CAL-1 | Harden the ICS feed and add participant-safe downloads | Ready | — |
| CAL-2 | Build the calendar management page and feed UX | Blocked | CAL-1, CAL-3 |
| CAL-3 | Harden token rotation, revocation and audit | Ready | — |
| CAL-4 | Add calendar integration settings and connection models | Ready | — |
| CAL-5 | Implement Google OAuth connect and disconnect | Blocked | CAL-4 |
| CAL-6 | Implement Microsoft OAuth connect and disconnect | Blocked | CAL-4 |
| CAL-7 | Implement Apple/public-link connect, validation and ICS parsing | Blocked | CAL-4 |
| CAL-8 | Build connected-calendar cards and the manual “Sync now” action | Blocked | CAL-2, CAL-5, CAL-6, CAL-7 |
| CAL-9 | Implement scheduled and on-demand busy-block sync | Blocked | CAL-5, CAL-6, CAL-7 |
| CAL-10 | Detect calendar conflicts and notify members | Blocked | CAL-8, CAL-9 |
| CAL-11 | Seed the dashboard text, public-link notice and help content | Blocked | CAL-2, CAL-8 |
| CAL-12 | Handle lifecycle, privacy, retention and documentation | Blocked | CAL-7, CAL-9, CAL-10 |
| CAL-13 | End-to-end verification and release gate | Blocked | CAL-1 to CAL-12 |

---

## CAL-1 — Harden the ICS feed and add participant-safe downloads

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** CAL-2

### Task

As a member, I want a standards-compliant calendar feed that includes every session I am part of, so that Google, Outlook and Apple Calendar can subscribe reliably.

### Acceptance criteria

- [ ] `build_ics()` includes bookings where the member is the seeker **or** the meeting peer.
- [ ] Only active bookings (`PENDING`, `PAID`) and published meetings are included.
- [ ] One event is emitted per active approved/paid session.
- [ ] Each event includes `DTSTAMP`, a stable domain-qualified `UID`, `STATUS:CONFIRMED`, `TRANSP:OPAQUE`, `SEQUENCE`, `CALSCALE:GREGORIAN`, `PRODID` and `X-WR-CALNAME`.
- [ ] Timestamps are normalised to UTC; floating or naive datetimes never leak into the feed.
- [ ] Sessions with a missing start, zero duration or negative window are skipped.
- [ ] Cancelled sessions and archived meetings are excluded.
- [ ] The feed is served `inline` by default for subscriptions.
- [ ] `?download=1` returns `Content-Disposition: attachment` with a stable filename.
- [ ] Feed responses send `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.
- [ ] Unknown or inactive tokens return `404` without revealing token state.
- [ ] A participant-scoped single-booking download is available at `/calendar/bookings/<pk>.ics`.
- [ ] Single-booking downloads authorise through `meetings.selectors.booking_for_viewer`.
- [ ] Tests cover peer bookings, seeker bookings, metadata, UTC conversion, invalid windows, cancelled sessions and inactive tokens.

### Expected file changes

- `neuromancers_network/core/ical.py`
- `neuromancers_network/core/views/calendar.py`
- `config/urls.py`
- `neuromancers_network/core/tests/test_calendar_feed.py`

### Notes

No migration. The feed remains read-only and token-authenticated. Do not add event titles from external calendars to this feed.

---

## CAL-2 — Build the calendar management page and feed UX

**Status:** Blocked (not started)
**Blocked by:** CAL-1, CAL-3
**Blocks:** CAL-8, CAL-11

### Task

As a member, I want one page where I can copy, download, subscribe to, rotate and disconnect my calendar feed.

### Acceptance criteria

- [ ] `/dashboard/calendar/` is login-required and renders in the existing DaisyUI chrome.
- [ ] The page shows the member’s feed URL in a read-only field with a copy button.
- [ ] The page offers a “Download .ics” button.
- [ ] The page offers Google, Outlook and Apple subscription links using `webcal://`.
- [ ] Rotation is a POST form with a no-JS/CSP-safe confirmation.
- [ ] Disconnection is a POST form with a no-JS/CSP-safe confirmation.
- [ ] The page shows whether the feed is active or disconnected.
- [ ] The page includes a placeholder connected-calendars section for CAL-8.
- [ ] The page explains that the feed URL is a secret.
- [ ] The page is keyboard accessible and responsive.
- [ ] All new strings are wrapped in `{% trans %}`.
- [ ] Tests cover login requirement, feed visibility, download link, rotate/revoke forms and inactive state.

### Expected file changes

- `neuromancers_network/core/views/calendar.py`
- `neuromancers_network/core/templates/core/calendar_management.html` (new)
- `config/urls.py`
- `neuromancers_network/core/tests/test_calendar_feed.py` or a new `test_calendar_views.py`

### Notes

The management page is the single home for calendar controls. The seeded dashboard tab should link to it rather than duplicate every action.

---

## CAL-3 — Harden token rotation, revocation and audit

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** CAL-2

### Task

As a member, I want rotating or disconnecting my feed to immediately invalidate the old link and leave an audit trail.

### Acceptance criteria

- [ ] Rotation replaces the UUID, sets `is_active=True`, and the previous URL returns `404`.
- [ ] Rotation creates a token when none exists.
- [ ] Revocation is idempotent and never raises when the token is already inactive.
- [ ] Revocation leaves the existing token row intact but inactive.
- [ ] Rotation writes an `AccountAuditLog` row with action `calendar.feed.rotate`.
- [ ] Revocation writes an `AccountAuditLog` row with action `calendar.feed.revoke`.
- [ ] Audit entries never store the token value.
- [ ] Both actions return a user-facing success message.
- [ ] Anonymous access is denied.
- [ ] Tests cover rotation, old-link invalidation, idempotent revocation, missing tokens and audit rows.

### Expected file changes

- `neuromancers_network/core/actions.py`
- `neuromancers_network/core/audience.py` if predicate adjustments are needed
- `neuromancers_network/core/tests/test_calendar_actions.py`

### Notes

The actions already exist; this story hardens behaviour, adds audit coverage and removes the current already-revoked `PermissionDenied` path.

---

## CAL-4 — Add calendar integration settings and connection models

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** CAL-5, CAL-6, CAL-7, CAL-9

### Task

As an operator, I want calendar sync to be configurable and connection secrets stored safely.

### Acceptance criteria

- [ ] `IntegrationSettings` adds `calendar_sync_enabled`, default `False`.
- [ ] It adds Google client id and encrypted client secret.
- [ ] It adds Microsoft client id, encrypted client secret and tenant, default `common`.
- [ ] It adds bounded `calendar_sync_interval_minutes` and `calendar_conflict_horizon_days`.
- [ ] The settings panel includes the exact Google and Microsoft redirect URIs.
- [ ] `CalendarConnection` supports providers `google`, `microsoft` and `apple`.
- [ ] OAuth tokens and `public_feed_url` use encrypted fields.
- [ ] `CalendarConnection` has `status`, `last_synced_at`, `last_sync_requested_at`, `last_error` and `sync_cursor`.
- [ ] `CalendarConnection` enforces one connection per `(user, provider)`.
- [ ] `CalendarBusyBlock` stores only provider event id, start, end, all-day flag and availability.
- [ ] `CalendarConflict` links user, meeting request, connection and busy block.
- [ ] `CalendarConflict` has status, overlap window, `notified_at`, `resolved_at` and `event_ref`.
- [ ] Unique constraints and indexes match the plan.
- [ ] Models are exported from `core/models/__init__.py`.
- [ ] `makemigrations --check` reports no pending changes after the migration is generated.
- [ ] The migration contains only additive tables/fields and is reversible.

### Expected file changes

- `neuromancers_network/core/models/settings.py`
- `neuromancers_network/core/models/calendar.py`
- `neuromancers_network/core/models/__init__.py`
- New migration under `neuromancers_network/core/migrations/`
- `neuromancers_network/core/tests/test_secrets.py` or a new calendar model test

### Verification handovers

```text
HANDOVER
Purpose:   Generate the calendar settings and connection migrations.
Command:   just manage makemigrations core
Cwd:       /Users/giraffe/neuromancers_network
Env:       local compose environment
Expected:  one additive calendar migration
Verify:    inspect the migration and run just manage makemigrations --check
Blocked on: Migration review before migrate.
```

### Notes

Do not enable sync by default. Do not store titles, descriptions, attendees or locations.

---

## CAL-5 — Implement Google OAuth connect and disconnect

**Status:** Blocked (not started)
**Blocked by:** CAL-4
**Blocks:** CAL-8, CAL-9

### Task

As a member, I want to connect Google Calendar so that overlapping sessions can be flagged.

### Acceptance criteria

- [ ] `GET /calendar/connect/google/` is login-required.
- [ ] The endpoint refuses when sync is disabled or credentials are missing.
- [ ] OAuth uses a single-use state bound to the member, provider and 10-minute expiry.
- [ ] OAuth uses PKCE with an S256 challenge.
- [ ] Google requests `openid email` and `calendar.events.readonly`.
- [ ] Google requests `access_type=offline` and `prompt=consent`.
- [ ] `GET /calendar/connect/google/callback/` validates and pops state exactly once.
- [ ] The callback exchanges the code, fetches the account email and stores encrypted tokens.
- [ ] Reconnecting replaces the existing Google connection rather than creating a duplicate.
- [ ] A successful connect queues an immediate sync and redirects to `/dashboard/calendar/`.
- [ ] `POST /calendar/disconnect/google/` is owner-only and CSRF-protected.
- [ ] Disconnect attempts remote revocation with a timeout and always deletes the local connection.
- [ ] Disconnect cascades busy blocks and conflicts and writes an audit row.
- [ ] Authorization codes, tokens and raw provider responses never appear in logs or HTML.
- [ ] Connect and callback endpoints are rate limited.
- [ ] Tests cover denied consent, expired/reused state, missing config, successful connect, reconnect and disconnect.

### Expected file changes

- `neuromancers_network/core/calendar_sync/http.py` (new)
- `neuromancers_network/core/calendar_sync/providers/google.py` (new)
- `neuromancers_network/core/calendar_sync/services.py` (new)
- `neuromancers_network/core/views/calendar.py`
- `config/urls.py`
- `neuromancers_network/core/tests/test_calendar_oauth.py` (new)

### Notes

Use stdlib `urllib.request` with explicit timeouts. Do not log provider error bodies at info level.

---

## CAL-6 — Implement Microsoft OAuth connect and disconnect

**Status:** Blocked (not started)
**Blocked by:** CAL-4
**Blocks:** CAL-8, CAL-9

### Task

As a member, I want to connect Microsoft 365 or Outlook so that overlapping sessions can be flagged.

### Acceptance criteria

- [ ] `GET /calendar/connect/microsoft/` is login-required and refuses unconfigured sync.
- [ ] OAuth uses state, PKCE and the configured tenant.
- [ ] Microsoft requests `openid profile email offline_access` and `Calendars.Read`.
- [ ] The callback validates single-use state and exchanges the code.
- [ ] The callback fetches the account email and stores encrypted tokens.
- [ ] Reconnecting replaces the existing Microsoft connection.
- [ ] A successful connect queues an immediate sync and redirects to `/dashboard/calendar/`.
- [ ] Disconnect is owner-only, CSRF-protected and deletes cached blocks/conflicts.
- [ ] The UI explains that Microsoft has no standard token-revoke endpoint and that the member may remove consent in their Microsoft account.
- [ ] Tokens and codes never appear in logs or HTML.
- [ ] Connect and callback endpoints are rate limited.
- [ ] Tests cover tenant selection, denied consent, expired state, connect, reconnect and disconnect.

### Expected file changes

- `neuromancers_network/core/calendar_sync/providers/microsoft.py` (new)
- Shared `core/calendar_sync/http.py` and `services.py`
- `neuromancers_network/core/views/calendar.py`
- `config/urls.py`
- `neuromancers_network/core/tests/test_calendar_oauth.py`

### Notes

Microsoft consent can require a tenant administrator. Document that in CAL-12.

---

## CAL-7 — Implement Apple/public-link connect, validation and ICS parsing

**Status:** Blocked (not started)
**Blocked by:** CAL-4
**Blocks:** CAL-8, CAL-9, CAL-12

### Task

As a member whose calendar is a public Apple Calendar link, I want to paste that link and sync it so that my sessions can be checked for overlaps.

### Acceptance criteria

- [ ] The connect form accepts `webcal://`, `webcals://` and `https://` calendar links.
- [ ] `webcal://` and `webcals://` are normalised to `https://`.
- [ ] `http://`, URLs with credentials, fragments and non-standard ports are rejected.
- [ ] The fetcher rejects loopback, private, link-local, multicast and metadata addresses.
- [ ] Redirects are capped and re-validated against the same SSRF rules.
- [ ] Requests have a 10-second timeout and a 5 MB response cap.
- [ ] The response must be `text/calendar` or start with `BEGIN:VCALENDAR`.
- [ ] HTML login/error pages produce a safe “This does not look like a calendar link” error.
- [ ] The public URL is stored encrypted and masked after saving.
- [ ] A successful connect stores the connection with status `active`.
- [ ] Parsing ignores `STATUS:CANCELLED` and `TRANSP:TRANSPARENT` events.
- [ ] `RRULE` occurrences are expanded and `EXDATE` is applied.
- [ ] Per-event occurrence count and total VEVENT count are capped.
- [ ] Timezone-aware events are converted to UTC; floating times use the member profile timezone, then UTC.
- [ ] All-day events are stored with `is_all_day=True`.
- [ ] Only busy/tentative blocks and opaque event ids are persisted.
- [ ] Invalid or unreachable links set `status=needs_reauth` with a safe member-facing message.
- [ ] Replacing the link refreshes blocks and clears the error.
- [ ] Disconnect deletes the link, blocks and conflicts, and explains that sharing must be turned off in Apple Calendar.
- [ ] Tests cover webcal normalisation, SSRF attempts, redirects, size limits, invalid content, recurring events, EXDATE, timezones and disconnect.

### Expected file changes

- `neuromancers_network/core/calendar_sync/providers/apple.py` (new)
- `neuromancers_network/core/calendar_sync/http.py`
- `neuromancers_network/core/calendar_sync/services.py`
- `neuromancers_network/core/views/calendar.py`
- `config/urls.py`
- `neuromancers_network/core/tests/test_calendar_apple.py` (new)

### Notes

`python-dateutil` is already an `icalendar` dependency. Do not use `requests`. Public links are secrets: never log them or show them in full after save.

---

## CAL-8 — Build connected-calendar cards and the manual “Sync now” action

**Status:** Blocked (not started)
**Blocked by:** CAL-2, CAL-5, CAL-6, CAL-7
**Blocks:** CAL-10, CAL-11

### Task

As a member, I want to see each connected calendar, its status and a button to re-sync it.

### Acceptance criteria

- [ ] The management page shows separate Google, Microsoft and Apple/public-link cards.
- [ ] Unconfigured OAuth providers show a disabled “Not configured by an administrator” state.
- [ ] Each card shows connection status, account email or masked public link, and last sync time.
- [ ] `needs_reauth` shows a “Reconnect” or “Replace link” action.
- [ ] `POST /calendar/connections/<pk>/sync/` is owner-only and CSRF-protected.
- [ ] Manual sync is rate limited per connection, e.g. once every five minutes.
- [ ] Manual sync sets `last_sync_requested_at` and enqueues `sync_calendar_connection`.
- [ ] The page shows “Sync started” or a queued status without blocking the request.
- [ ] The Apple card includes the public-link form, privacy warning and “Sync now” button.
- [ ] The page shows upcoming conflicts when CAL-10 is implemented.
- [ ] No token, refresh token or full public URL is rendered.
- [ ] Tests cover ownership, CSRF, rate limit, enqueueing and disabled-provider states.

### Expected file changes

- `neuromancers_network/core/templates/core/calendar_management.html`
- `neuromancers_network/core/views/calendar.py`
- `config/urls.py`
- `neuromancers_network/core/tests/test_calendar_views.py`

### Notes

The manual sync is asynchronous to avoid tying up web workers. The periodic sync remains the fallback.

---

## CAL-9 — Implement scheduled and on-demand busy-block sync

**Status:** Blocked (not started)
**Blocked by:** CAL-5, CAL-6, CAL-7
**Blocks:** CAL-10, CAL-12

### Task

As the system, I want to refresh each connection on a schedule and on demand so that conflict checks use current external availability.

### Acceptance criteria

- [ ] `sync_calendar_connections` selects due active/error connections and dispatches one task per connection.
- [ ] `sync_calendar_connection(connection_id)` refreshes the token when it expires within five minutes.
- [ ] Token refresh uses `select_for_update` to prevent concurrent refresh races.
- [ ] The sync window is bounded, e.g. `now - 1 day` to `now + calendar_conflict_horizon_days`.
- [ ] Busy blocks for the window are replaced transactionally with `bulk_create`.
- [ ] Successful sync sets `last_synced_at` and clears `last_error`.
- [ ] `401`/`403` and invalid refresh tokens set `needs_reauth` without retrying forever.
- [ ] `429`, `5xx` and timeouts retry with bounded backoff.
- [ ] Other failures set `error` and store a truncated, non-secret message.
- [ ] A periodic-task data migration schedules the sync using the existing `django_celery_beat` pattern.
- [ ] `prune_calendar_data` removes blocks and resolved conflicts outside the retention window.
- [ ] The manual sync endpoint and the periodic task share the same service.
- [ ] Tests cover replacement, idempotency, reauth, retry, pruning and group/1:1 windows.

### Expected file changes

- `neuromancers_network/core/tasks.py`
- `neuromancers_network/core/calendar_sync/services.py`
- New core migration for `PeriodicTask`
- `neuromancers_network/core/tests/test_calendar_sync.py` (new)

### Verification handovers

```text
HANDOVER
Purpose:   Apply the calendar migrations and periodic task.
Command:   just manage migrate
Cwd:       /Users/giraffe/neuromancers_network
Env:       local compose environment
Expected:  calendar tables and the sync PeriodicTask exist
Verify:    just manage showmigrations core
Blocked on: Focused sync tests.
```

### Notes

Sync is `PERF-SENSITIVE` at connection × event scale. Keep the window bounded and pagination capped; do not claim measured performance without a benchmark.

---

## CAL-10 — Detect calendar conflicts and notify members

**Status:** Blocked (not started)
**Blocked by:** CAL-8, CAL-9
**Blocks:** CAL-12, CAL-13

### Task

As a member, I want to be told when a booked session overlaps another calendar commitment so that I can act before the session starts.

### Acceptance criteria

- [ ] Detection considers approved/paid sessions where the member is seeker or meeting peer.
- [ ] 1:1 sessions use `requested_start_time` and `requested_duration_minutes`.
- [ ] Group sessions fall back to `meeting.scheduled_at` and `meeting.duration_minutes`.
- [ ] Overlap uses half-open intervals: `session.start < block.end and block.start < session.end`.
- [ ] All-day blocks are stored but excluded from alerts by default.
- [ ] `CalendarConflict` rows are unique per meeting request and busy block.
- [ ] Conflicts resolve when the overlap disappears or the session is cancelled/completed.
- [ ] Dismissed conflicts do not reopen for the same unchanged block.
- [ ] Reappearing conflicts respect a cooldown before notifying again.
- [ ] `CALENDAR_CONFLICT = "calendar_conflict"` is added to `NotificationEventType`.
- [ ] The payload includes meeting id, request id, title, session window, provider, conflict count and calendar URL.
- [ ] One notification is emitted per session and connection per sync, not one per overlapping event.
- [ ] The event ref is stable, e.g. `calendar.conflict.<session_pk>.<connection_pk>`.
- [ ] `notified_at` is written when the notification is emitted.
- [ ] The notification respects member opt-out preferences.
- [ ] `calendar_conflict` is added to `WAGTAIL_DAISIE_NOTIFICATION_BRIDGES`.
- [ ] A curated email template is added to `core/seeds/email/content.yaml`.
- [ ] The management page lists open conflicts and offers a dismiss action.
- [ ] Tests cover creation, resolution, dismissal, dedupe, opt-out and cooldown.

### Expected file changes

- `neuromancers_network/core/calendar_sync/services.py`
- `neuromancers_network/inbox/models/event_type.py`
- `neuromancers_network/inbox/payloads.py`
- `config/settings/base.py`
- `neuromancers_network/core/seeds/email/content.yaml`
- `neuromancers_network/core/templates/core/calendar_management.html`
- `neuromancers_network/inbox/tests/test_calendar_conflicts.py` (new)

### Notes

Use `channel_preferences` for conflict alerts. Do not make conflict alerts transactional.

---

## CAL-11 — Seed the dashboard text, public-link notice and help content

**Status:** Blocked (not started)
**Blocked by:** CAL-2, CAL-8
**Blocks:** CAL-13

### Task

As a member, I want the dashboard and help content to explain when I need to sync, especially if my calendar is a public Apple Calendar link.

### Acceptance criteria

- [ ] The seeded Dashboard Calendar tab no longer presents the raw feed URL as the primary control.
- [ ] The tab includes short text explaining automatic Google/Microsoft checks.
- [ ] The tab includes the notice: “If your calendar is an Apple Calendar public link, open Manage calendar, paste the public link and press Sync now.”
- [ ] The tab includes a “Manage calendar” button pointing to `/dashboard/calendar/`.
- [ ] The `/dashboard/calendar/` intro repeats the public-link sync notice.
- [ ] The help article “Your diary & calendar feed” explains:
  - copy/download/subscribe;
  - rotation and disconnection;
  - Google/Microsoft connections;
  - finding an Apple public calendar link;
  - public-link privacy;
  - when to press “Sync now”;
  - how to stop sharing.
- [ ] Seed tests assert the new text and URL.
- [ ] Bootstrap’s existing `seed_dashboard --force` applies the change on deploy.
- [ ] `seed_help_guide --force` applies the help change.

### Expected file changes

- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/help_seed.yaml`
- `neuromancers_network/core/templates/core/calendar_management.html`
- `neuromancers_network/core/tests/test_seed_pages.py`

### Verification handovers

```text
HANDOVER
Purpose:   Refresh the seeded dashboard and help content.
Command:   just manage seed_dashboard --force
           just manage seed_help_guide --force
Cwd:       /Users/giraffe/neuromancers_network
Env:       local compose environment
Expected:  Calendar tab shows the Manage calendar button and public-link notice
Verify:    open /dashboard/ and /dashboard/calendar/
Blocked on: Seed regression tests.
```

### Notes

Do not hard-code a member-specific connection state in the seed. The generic notice is static; the management page can conditionally show a stronger prompt when no Apple connection exists.

---

## CAL-12 — Handle lifecycle, privacy, retention and documentation

**Status:** Blocked (not started)
**Blocked by:** CAL-7, CAL-9, CAL-10
**Blocks:** CAL-13

### Task

As an operator, I want calendar connections and conflict data handled safely across account deactivation, deletion, export and documentation.

### Acceptance criteria

- [ ] Account deactivation disables or deletes calendar connections and cached blocks/conflicts.
- [ ] Account deletion purges connections, blocks and conflicts.
- [ ] The data export includes connection provider/status metadata and conflict metadata, never tokens or public links.
- [ ] The retention/prune policy is documented.
- [ ] `docs/platform/configuration.md` documents OAuth setup, redirect URIs, tenant consent, sync interval and horizon.
- [ ] `docs/platform/data-model.md` documents `CalendarConnection`, `CalendarBusyBlock` and `CalendarConflict`.
- [ ] `docs/platform/providers/index.md` gains a calendar-sync section.
- [ ] Member help explains the difference between ICS subscription and conflict sync.
- [ ] Logs, Sentry events and audit rows never contain tokens, public links or provider response bodies.
- [ ] Tests cover deactivation cleanup, deletion cleanup and export redaction.

### Expected file changes

- `neuromancers_network/users/services.py`
- `neuromancers_network/moderation/export.py`
- `docs/platform/configuration.md`
- `docs/platform/data-model.md`
- `docs/platform/providers/index.md`
- `neuromancers_network/users/tests/test_deactivation.py`
- `neuromancers_network/core/tests/test_exports.py`

### Notes

The public calendar link is a credential. Treat it with the same care as an OAuth refresh token in exports and logs.

---

## CAL-13 — End-to-end verification and release gate

**Status:** Blocked (not started)
**Blocked by:** CAL-1 to CAL-12
**Blocks:** Release

### Task

As a maintainer, I want proof that feed download, rotation, OAuth sync, Apple public-link sync and conflict alerts work together without regressions.

### Acceptance criteria

- [ ] Focused calendar, inbox, user and seed tests pass.
- [ ] Full test suite passes.
- [ ] `manage.py check` passes.
- [ ] `ruff` passes.
- [ ] `mypy` passes.
- [ ] `makemigrations --check` reports no pending changes.
- [ ] Migrations have run in the target environment.
- [ ] `seed_dashboard --force`, `seed_help_guide --force` and `seed_email_templates` have run.
- [ ] Manual smoke test: download the ICS feed and subscribe in Google, Outlook and Apple Calendar.
- [ ] Manual smoke test: rotate the feed; the old URL returns 404 and the new URL works.
- [ ] Manual smoke test: disconnect the feed; the URL returns 404.
- [ ] Manual smoke test: connect Google and Microsoft; confirm the account email and last-sync status.
- [ ] Manual smoke test: connect an Apple public calendar link; press Sync now; confirm busy blocks and conflicts.
- [ ] Manual smoke test: an invalid/expired public link shows a safe reconnect prompt.
- [ ] Manual smoke test: an overlapping session produces one in-app notification and, when enabled, an email.
- [ ] Manual smoke test: resolving/dismissing a conflict removes it from the open list.
- [ ] Manual smoke test: deactivating an account disables or removes connections and stops sync.
- [ ] Security check: DB stores ciphertext for OAuth tokens and public links; HTML and logs never show them.
- [ ] Release notes call out the new Integration Settings, migrations and seed commands.

### Expected file changes

- Test files only, unless verification uncovers defects.

### Verification handovers

```text
HANDOVER
Purpose:   Run focused calendar, inbox, user and seed regression tests.
Command:   just pytest neuromancers_network/core/tests \
             neuromancers_network/inbox/tests \
             neuromancers_network/users/tests
Cwd:       /Users/giraffe/neuromancers_network
Env:       test database available
Expected:  all selected tests pass
Verify:    exit code 0
Blocked on: Full-suite and lint/type-check handovers.
```

```text
HANDOVER
Purpose:   Apply migrations and refresh seeded calendar content.
Command:   just manage migrate
           just manage seed_dashboard --force
           just manage seed_help_guide --force
           just manage seed_email_templates
Cwd:       /Users/giraffe/neuromancers_network
Env:       staging/local environment with a database backup
Expected:  calendar tables, periodic task and seeded content are present
Verify:    just manage showmigrations core
           open /dashboard/ and /dashboard/calendar/
Blocked on: Manual OAuth and public-link smoke tests.
```

```text
HANDOVER
Purpose:   Lint, type-check and run Django checks.
Command:   uv run ruff check neuromancers_network/core neuromancers_network/inbox neuromancers_network/users config/settings/base.py
           uv run ruff format --check neuromancers_network/core neuromancers_network/inbox neuromancers_network/users config/settings/base.py
           uv run mypy neuromancers_network/core neuromancers_network/inbox neuromancers_network/users
           uv run manage.py check
           uv run manage.py makemigrations --check
Cwd:       /Users/giraffe/neuromancers_network
Env:       local virtualenv; no secrets
Expected:  no lint, format, type, check or pending-migration errors
Verify:    paste the output
Blocked on: Release gate review.
```

---

## Calendar epic backlog (not scheduled in this release)

- Outbound event creation in Google/Microsoft calendars.
- Two-way event sync and external edit conflict resolution.
- Multiple public links or multiple calendars per provider.
- Apple CalDAV with app-specific passwords.
- Selecting non-primary external calendars.
- Incremental sync tokens and provider push notifications/webhooks.
- Storing external event titles for conflict display.
- Conflict-aware rescheduling suggestions.
- Admin operations view of connections, sync health and failures.
- Per-session manual sync and per-conflict snooze.

---

# Epic: Bootstrap gate served from an admin-designed S3 page

## Locked decisions

- `/status/` is a public Wagtail page managed by admins.
- The S3 snapshot lives in the **private** bucket. Users never access S3 directly.
- The snapshot is raw, self-contained HTML with JIT-compiled CSS inlined.
- `BootstrapGateMiddleware` returns that HTML if available, otherwise the existing **plain-text** 503.
- No redirect, presigned URL, public object, DB query, JIT call or sidecar call on the gate path.
- Freeze on **publish** only, in Celery, with bounded retries. Publishing never fails because CSS/S3 failed.
- The previous snapshot is retained unless a new snapshot is fully compiled, validated and uploaded.
- The page is text-only: no images, embeds, forms, scripts, reusable blocks or external font links.
- `wagtail_daisIE` JIT and the Go sidecar are external prerequisites. The exact JIT API is `UNVERIFIED`; `core/css_jit.py` is the only adapter.
- Not in scope: `django-freeze`, `django-hurricane`, Podman. Do not add them.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| BOOT-1 | Add the admin `ServiceStatusPage` model and editor | Ready | — |
| BOOT-2 | Add the private S3 `bootstrap` storage alias | Ready | — |
| BOOT-3 | Add the JIT CSS adapter and self-contained snapshot renderer | Blocked | BOOT-1 |
| BOOT-4 | Freeze on publish via Celery and add the operator command | Blocked | BOOT-1, BOOT-2, BOOT-3 |
| BOOT-5 | Serve the S3 snapshot from `BootstrapGateMiddleware` with plain-text fallback | Blocked | BOOT-2, BOOT-4 |
| BOOT-6 | Cache bootstrap state in-process | Ready | — |
| BOOT-7 | Add sidecar health, compile concurrency and streaming limits | Blocked | — |
| BOOT-8 | End-to-end bootstrap verification and release gate | Blocked | BOOT-1 to BOOT-7 |

---

## BOOT-1 — Add the admin `ServiceStatusPage` model and editor

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** BOOT-3, BOOT-4

### Task

Give admins a publishable `/status/` page whose content is suitable for a self-contained bootstrap snapshot.

### Acceptance criteria

- [ ] `ServiceStatusPage` exists under Home, `max_count=1`, slug `status`, no subpages.
- [ ] Body blocks are limited to `header`, `text`, `rich_text`, `list`, `link_list`, `divider`.
- [ ] Image, embed, card, action, form, script and reusable blocks are unavailable.
- [ ] `page_theme` is inherited from `StyledPageMixin`.
- [ ] `last_frozen_at` is present and read-only in the editor.
- [ ] The editor shows help text explaining the S3 freeze, plain-text fallback and text-only constraints.
- [ ] `"core.ServiceStatusPage"` is added to `HomePage.subpage_types`.
- [ ] `status` is not added to `WAGTAIL_RESERVED_ROUTES`.
- [ ] The page renders at `/status/` while the site is up.
- [ ] `manage.py check` and migration apply cleanly.

### Expected file changes

- `neuromancers_network/core/models/pages.py`
- `neuromancers_network/core/models/__init__.py`
- `neuromancers_network/core/page_blocks.py`
- `neuromancers_network/core/templates/core/service_status_page.html`
- `neuromancers_network/core/templates/core/includes/service_status_body.html`
- one new `core` migration

### Verification

- Handover: `just makemigrations core`
- Handover: `just manage migrate`
- Handover: `just manage check`

---

## BOOT-2 — Add the private S3 `bootstrap` storage alias

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** BOOT-4, BOOT-5

### Task

Store the snapshot in the existing private bucket without adding secrets or public exposure.

### Acceptance criteria

- [ ] `STORAGES["bootstrap"]` uses `FileSystemStorage` locally/tests and `S3Storage` in production.
- [ ] Production uses `AWS_S3_BUCKET_NAME`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_ENDPOINT_URL_S3`, `AWS_REGION`.
- [ ] `location="bootstrap"`, `file_overwrite=True`, `querystring_auth=True`.
- [ ] S3 connect/read timeouts are 2 seconds; retries capped at 1.
- [ ] No public ACL, no custom domain, no presigned URL.
- [ ] `bootstrap-snapshots/` is gitignored.
- [ ] `docs/infra/storage.md` documents the private prefix and retention behaviour.
- [ ] No new environment variables or secrets are required.

### Expected file changes

- `config/settings/base.py`
- `config/settings/production.py`
- `.gitignore`
- `docs/infra/storage.md`

### Verification

- Handover: write and read a test object through `storages["bootstrap"]` on staging.
- Handover: confirm the object is not publicly reachable.

---

## BOOT-3 — Add the JIT CSS adapter and self-contained snapshot renderer

**Status:** Blocked (not started)
**Blocked by:** BOOT-1
**Blocks:** BOOT-4

### Task

Render the admin page with the same JIT CSS pipeline used by normal pages, then inline the compiled CSS into a fully self-contained HTML document.

### Acceptance criteria

- [ ] `core/css_jit.py` exposes `compile_css_for_html(html, *, theme=None) -> str`.
- [ ] This module is the only place that imports the upgraded DaisIE JIT API.
- [ ] The adapter returns complete CSS including theme variables and the page’s utility classes.
- [ ] The adapter enforces a timeout and a maximum CSS size; partial CSS is never returned.
- [ ] `render_service_status_snapshot(page, revision=None)` renders without request context processors.
- [ ] The snapshot renderer injects the CSS into a single `<style>` element.
- [ ] The output contains no `<link rel="stylesheet">`, `<script>`, `src=`, `/static/`, `go:6060`, `http://` or `https://`.
- [ ] The output starts with `<!DOCTYPE html` or `<html>` and is at most 2 MB.
- [ ] Theme fonts use system fallbacks; no font CDN links.
- [ ] Tests use a fake JIT adapter and assert inline CSS, size and absence of external references.

### Expected file changes

- `neuromancers_network/core/css_jit.py` (new)
- `neuromancers_network/core/bootstrap_page.py` (new)
- `neuromancers_network/core/templates/core/service_status_page_frozen.html` (new)
- `neuromancers_network/core/tests/test_css_jit.py`
- `neuromancers_network/core/tests/test_bootstrap_page.py`

### Notes

The DaisIE 4.0.0 entry point is `wagtail_daisIE.tailwindcss.server.compile_css_for_html(html, *, theme=None, fragment=False)`: it returns the complete CSS including theme variables, raises `TailwindCompilationError` on failure, timeout or oversized output, and never returns partial CSS. Make the adapter a thin wrapper around it. Do not implement the Go WebSocket protocol in this repo.

---

## BOOT-4 — Freeze on publish via Celery and add the operator command

**Status:** Blocked (not started)
**Blocked by:** BOOT-1, BOOT-2, BOOT-3
**Blocks:** BOOT-5

### Task

Freeze the published page asynchronously, retry transient CSS/S3 failures, and give operators a manual rebuild/status path.

### Acceptance criteria

- [ ] `page_published` for `ServiceStatusPage` schedules the freeze with `transaction.on_commit`.
- [ ] The freeze task is idempotent and has at most 3 retries with backoff.
- [ ] It renders the published revision, not a later draft.
- [ ] It writes `bootstrap/service-status.html` as raw UTF-8 HTML.
- [ ] It updates `last_frozen_at` only after a successful upload.
- [ ] Render/JIT/S3 failure leaves the previous object and timestamp unchanged.
- [ ] Publish succeeds even when the sidecar or S3 is unavailable.
- [ ] `manage.py freeze_bootstrap_page` rebuilds the latest live page or `--page-id`.
- [ ] `--status` prints page ID, title, `last_frozen_at`, S3 modified time and byte size.
- [ ] The Celery worker joins `go_internal` in Coolify and production compose.
- [ ] The previous snapshot remains if the new snapshot fails validation.

### Expected file changes

- `neuromancers_network/core/tasks.py`
- `neuromancers_network/core/apps.py`
- `neuromancers_network/core/signals.py`
- `neuromancers_network/core/management/commands/freeze_bootstrap_page.py`
- `docker-compose.coolify.yml`
- `docker-compose.production.yml`

### Verification

- Handover: publish a staging page and run `just manage freeze_bootstrap_page --status`.
- Handover: stop the Go sidecar, publish, confirm the old snapshot is retained.

---

## BOOT-5 — Serve the S3 snapshot from `BootstrapGateMiddleware`

**Status:** Blocked (not started)
**Blocked by:** BOOT-2, BOOT-4
**Blocks:** BOOT-8

### Task

Return the self-contained snapshot while bootstrap is incomplete; fall back to plain text if it is unavailable.

### Acceptance criteria

- [ ] Gate disabled, exempt paths and `COMPLETE` state pass through.
- [ ] Pending/failed state returns the S3 bytes with `503`, `text/html; charset=utf-8`, `Retry-After: 30`, `Cache-Control: no-store`.
- [ ] Missing, empty, oversized or invalid object returns exactly the existing plain-text 503.
- [ ] No `Location` header, no S3 host, no presigned URL.
- [ ] The gate calls no DB, JIT adapter or Go sidecar.
- [ ] S3 reads are cached for 30 seconds per worker; failures are cached as `None` for 30 seconds.
- [ ] `/api/health`, `/api/ready`, `/static/`, `/media/` and `/favicon.ico` remain exempt.
- [ ] The gate path executes `django_assert_num_queries(0)`.

### Expected file changes

- `neuromancers_network/core/middleware.py`
- `neuromancers_network/core/bootstrap_page.py`
- `neuromancers_network/core/tests/test_bootstrap_gate.py`

### Verification

- Handover: staging `MIGRATING`, restart web, `curl -i` a normal page.
- Handover: remove the staging S3 object, confirm plain-text fallback.

---

## BOOT-6 — Cache bootstrap state in-process

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** BOOT-8

### Task

Remove the per-request `state.json` read while preserving fast visibility of bootstrap completion.

### Acceptance criteria

- [ ] `COMPLETE` is cached indefinitely per `(state_dir, revision)`.
- [ ] `PENDING` and `FAILED_*` are cached for 1 second.
- [ ] `write_status()` invalidates the current process cache.
- [ ] `reset_status_cache()` exists for tests.
- [ ] `read_status()` remains pure.
- [ ] Tests cover complete, pending TTL, write invalidation and revision change.
- [ ] Operator docs explain that simulating `MIGRATING` requires restarting the web container.

### Expected file changes

- `neuromancers_network/core/bootstrap_state.py`
- `neuromancers_network/core/tests/test_bootstrap_state.py`
- `docs/infra/operator-guide.md`

### Verification

- Handover: focused pytest for bootstrap state.
- Handover: staging `MIGRATING` after web restart.

---

## BOOT-7 — Add sidecar health, compile concurrency and streaming limits

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** BOOT-8

### Task

Make the Go CSS sidecar observable and bounded before normal pages and freeze depend on it.

### Acceptance criteria

- [ ] `GET /healthz` returns `200` when the Tailwind binary is available.
- [ ] The `go` service has a healthcheck.
- [ ] Concurrent compiles are capped by a semaphore sized to the sidecar’s CPU budget.
- [ ] Saturation returns a distinct “busy” error rather than spawning unbounded Tailwind processes.
- [ ] Generated CSS is streamed from the output file, not fully loaded into memory first.
- [ ] The Django adapter uses a short timeout for live requests and a longer one for freeze.
- [ ] The sidecar remains non-root (`USER 1001`) and keeps the Red Hat `hi` runtime.
- [ ] Tests/verification cover health, saturation and a large streamed output.

### Expected file changes

- `go/tailwind/main.go`
- `compose/production/go/Dockerfile` if runtime changes are needed
- `docker-compose.coolify.yml`
- `docker-compose.production.yml`
- `neuromancers_network/core/css_jit.py`

### Notes

This story exists because JIT compilation is more expensive than serving a static stylesheet. Do not ship JIT without a cache and a concurrency cap.

---

## BOOT-8 — End-to-end bootstrap verification and release gate

**Status:** Blocked (not started)
**Blocked by:** BOOT-1 to BOOT-7
**Blocks:** Release

### Task

Prove the complete publish → freeze → bootstrap → fallback path and document rollback.

### Acceptance criteria

- [ ] Publishing `/status/` produces a self-contained snapshot with inline CSS.
- [ ] The snapshot contains no external URL, stylesheet link, script, image or sidecar reference.
- [ ] `MIGRATING` serves the HTML snapshot with the required headers.
- [ ] Missing/invalid S3 object serves exact plain text.
- [ ] JIT failure, sidecar failure and S3 failure all leave the previous snapshot intact.
- [ ] Publish succeeds in every failure case.
- [ ] Gate path performs no DB query and never calls JIT/sidecar.
- [ ] Rollback to the previous gate code restores plain-text 503.
- [ ] Docs cover operator commands, failure modes and reverse-migration data loss.
- [ ] `manage.py check` and focused tests pass.

### Expected file changes

- `docs/infra/operator-guide.md`
- `docs/infra/deployment-pipeline.md`
- `docs/infra/storage.md`
- release notes

### Verification handovers

- Focused pytest for `test_bootstrap_*`, `test_css_jit` and `test_freeze_command`.
- Staging deploy with `MIGRATING` and S3 object present/absent.
- Staging publish with the sidecar stopped.
- `just manage freeze_bootstrap_page --status`.

---

# Epic: Client handover and Cloudflare frontend caching

## Locked decisions

- The frontend cache uses a zone-scoped Cloudflare token with only `Zone → Cache Purge`.
- Staging does not enable the frontend cache.
- Handover is complete only when the client can deploy, roll back and operate every service without maintainer credentials.
- No secret values are stored in the repository or docs.
- New content and periodic-task data belong in seeds/commands, not hand-written migrations.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| HANDOVER-1 | Enable Wagtail frontend cache with Cloudflare | Ready | — |
| HANDOVER-2 | Hand over all third-party services, including Tailscale | Blocked | HANDOVER-1 |

---

## HANDOVER-1 — Enable Wagtail frontend cache with Cloudflare

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** HANDOVER-2

### Task

As an operator, I want Wagtail to purge Cloudflare's cache when pages change so visitors see fresh content without disabling caching.

### Acceptance criteria

- [ ] `wagtail.contrib.frontend_cache` is in `INSTALLED_APPS`.
- [ ] `WAGTAILFRONTENDCACHE` uses `CloudflareBackend`, `BEARER_TOKEN`, `ZONEID`, and `HOSTNAMES=[CANONICAL_DOMAIN]`.
- [ ] The token is a zone-scoped Cloudflare API token with only `Zone → Cache Purge`; no global API key.
- [ ] `WAGTAILFRONTENDCACHE_LANGUAGES` covers the configured content languages.
- [ ] Staging has no frontend cache configuration.
- [ ] `CLOUDFLARE_ZONE_ID` and `CLOUDFLARE_CACHE_PURGE_TOKEN` are production-only Bitwarden secrets; the token is pushed to Coolify by Ansible.
- [ ] Do not set `PURGE_BATCH_SIZE`; installed Wagtail 8.0.1 uses a fixed batch size of 30.
- [ ] A Cloudflare Cache Rule caches eligible anonymous HTML for the canonical host and bypasses `/admin`, `/accounts`, `/api`, `/notifications`, `/dashboard`, `/cart`, `/provider-bookings` and `/my-bookings`.
- [ ] Authenticated responses and responses with session cookies are never cached.
- [ ] Page publish, unpublish and delete purge the page URL.
- [ ] Tests mock `requests.post` and assert the purge URL, bearer header and `{"files": [...]}` body.
- [ ] A test asserts no cache backend is configured when the token or zone is absent.
- [ ] Manual: publish a page, confirm the updated content appears and `cf-cache-status` is `MISS` then `HIT` on the next request.
- [ ] Rollback: unset the token/zone or disable the Cache Rule; document stale-cache TTL.
- [ ] No secret appears in the repository or logs.

### Expected file changes

- `config/settings/base.py`
- `config/settings/production.py`
- `infra/playbooks/deploy_application.yml`
- `infra/inventory/hosts.yml`
- `neuromancers_network/core/tests/test_frontend_cache.py` (new)
- `docs/infra/cloudflare-tunnel.md`
- `docs/infra/secrets-runbook.md`
- `docs/infra/coolify-env-mapping.md`
- `.env.example`

---

## HANDOVER-2 — Hand over all third-party services, including Tailscale

**Status:** Blocked (not started)
**Blocked by:** HANDOVER-1
**Blocks:** Release

### Task

As the client, I want ownership, credentials and operating documentation for every third-party service so that I can run the platform without the maintainer.

### Acceptance criteria

- [ ] Inventory covers Hetzner, Coolify, Cloudflare, IONOS, Tailscale, Bitwarden, GitHub/GHCR, S3/Tigris, Stripe, ProtonMail, Sentry, Gatus/Discord, and any other service.
- [ ] For each service: owner, billing, admin account, 2FA/recovery, API tokens, renewal date and runbook link.
- [ ] Tailscale: transfer tailnet ownership; document ACL policy, OAuth clients, tags, auth keys, node expiry, MagicDNS, HTTPS certificates, tsdproxy and device removal.
- [ ] Cloudflare: transfer zone/account; rotate API tokens; confirm tunnel ownership, Access policies, DNS records and cache rules.
- [ ] IONOS: transfer registrar access; document nameserver control and renewal.
- [ ] Hetzner: transfer project/server ownership; rotate SSH keys; confirm billing and backups.
- [ ] Coolify: transfer admin ownership; rotate API tokens; confirm server connection and deployment source.
- [ ] Bitwarden: transfer organization ownership; rotate machine accounts and BWS tokens; confirm collections/projects.
- [ ] GitHub: transfer repository and GHCR packages; rotate Actions secrets and environments; confirm branch protections and deploy keys.
- [ ] Stripe: transfer account ownership; rotate API keys and webhook secrets; confirm payout details.
- [ ] Email/DNS: transfer ProtonMail/DNS control; confirm SPF, DKIM and DMARC; test delivery.
- [ ] S3/Tigris: transfer bucket ownership/credentials; confirm backups and exports.
- [ ] Sentry/Gatus/Discord: transfer ownership and alert routing.
- [ ] Client completes staging deploy, production deploy, rollback, backup restore, DNS check, tunnel check and secret rotation without maintainer credentials.
- [ ] Maintainer access is removed only after written client sign-off.
- [ ] No secret values are stored in the repository or handover documents.

### Expected file changes

- `docs/infra/handover.md` (new)
- `docs/infra/secrets-runbook.md`
- `docs/infra/operator-guide.md`
- `docs/infra/rollback-plan.md`

---

## Handover epic backlog (not scheduled in this release)

- Consolidate periodic-task scheduling from data migrations into a `seed_periodic_tasks` command.
- Keep schema migrations generated by Django; reserve hand-written data migrations for transformations that must be atomic with a schema change.
