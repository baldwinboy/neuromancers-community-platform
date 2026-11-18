# ROADMAP — True session management with `allauth.usersessions`

## Locked decisions

- Auth-session management lives at `/account/sessions/`.
- The public `/sessions/` `MeetingIndexPage` remains unchanged.
- This is a local implementation only; no upstream PRs.
- `USERSESSIONS_TRACK_ACTIVITY = True` is accepted, including the per-authenticated-request write.
- Dashboard account links are corrected to use `reverse()`.
- Account deactivation revokes sessions.

## Status legend

- **Ready** — unblocked and ready to start.
- **Blocked** — cannot start until blocking stories are complete.
- **In progress** — implementation started.
- **Done** — acceptance criteria and verification complete.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| SESS-1 | Install and configure `allauth.usersessions` | Ready | — |
| SESS-2 | Mount session management at `/account/sessions/` | Blocked | SESS-1 |
| SESS-3 | Implement true session revocation service | Blocked | SESS-1 |
| SESS-4 | Add session endpoints, actions and logout cleanup | Blocked | SESS-2, SESS-3 |
| SESS-5 | Build sessions listing and dashboard entry point | Blocked | SESS-2, SESS-4 |
| SESS-6 | Revoke sessions on account deactivation | Blocked | SESS-3 |
| SESS-7 | Documentation, migration and operational notes | Blocked | SESS-1 to SESS-6 |
| SESS-8 | End-to-end verification and release gate | Blocked | SESS-1 to SESS-7 |

---

## SESS-1 — Install and configure `allauth.usersessions`

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** SESS-2, SESS-3

### Task

Install the allauth user-sessions app, enable tracking, and make the session backend explicit.

### Acceptance criteria

- [ ] `allauth.usersessions` is present in `ALLAUTH_APPS`.
- [ ] `allauth.usersessions.middleware.UserSessionsMiddleware` is installed after `allauth.account.middleware.AccountMiddleware`.
- [ ] `USERSESSIONS_TRACK_ACTIVITY = True`.
- [ ] `SESSION_ENGINE = "django.contrib.sessions.backends.db"` is explicit.
- [ ] `"account"` is present in `WAGTAIL_RESERVED_ROUTES`.
- [ ] `"sessions"` is **not** reserved; it remains the public `MeetingIndexPage`.
- [ ] `manage.py migrate` applies `usersessions.0001_initial`.
- [ ] `manage.py check` passes.
- [ ] An authenticated request creates a `UserSession` row.
- [ ] A Wagtail admin login creates a `UserSession` row on the next request.
- [ ] The public `/sessions/` page is unaffected.

### Expected file changes

- `config/settings/base.py`
- No project migration file; the package migration is applied with `migrate`.

### Verification

- Handover: `just manage migrate`
- Handover: `just manage showmigrations usersessions`
- Focused test coverage is added under SESS-3/SESS-4.

### Notes

`USERSESSIONS_TRACK_ACTIVITY=True` writes to `UserSession` on authenticated requests. This is accepted for complete coverage of Wagtail admin and pre-existing sessions. Treat as `PERF-SENSITIVE` and measure only if production latency requires it.

---

## SESS-2 — Mount session management at `/account/sessions/` without shadowing `/sessions/`

**Status:** Blocked (not started)
**Blocked by:** SESS-1
**Blocks:** SESS-4, SESS-5

### Task

Replace the blanket `allauth.urls` include with explicit allauth URLconfs so account routes stay at the root and user-sessions mount at `/account/sessions/` instead of `/sessions/`.

### Acceptance criteria

- [ ] `reverse("account_login")` remains `/login/`.
- [ ] `reverse("usersessions_list")` is `/account/sessions/`.
- [ ] `/sessions/` resolves to the existing `MeetingIndexPage`, not the allauth session list.
- [ ] `/account/sessions/` requires authentication.
- [ ] A comment documents that MFA/socialaccount URLconfs must be added explicitly if those apps are enabled.
- [ ] A regression test asserts the public `/sessions/` page is not shadowed.

### Expected file changes

- `config/urls.py`
- `neuromancers_network/users/tests/test_sessions.py` or `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

Do not include `allauth.urls` wholesale: it auto-mounts `path("sessions/", include("allauth.usersessions.urls"))`. The explicit include is intentional, not accidental duplication.

---

## SESS-3 — Implement true session revocation service

**Status:** Blocked (not started)
**Blocked by:** SESS-1
**Blocks:** SESS-4, SESS-6

### Task

Replace the capped `django_session` scan with services that end both allauth-tracked sessions and untracked DB-backed sessions.

### Acceptance criteria

- [ ] `end_sessions_for_user(user, *, request=None) -> int` ends all tracked `UserSession` rows via `allauth.usersessions.adapter.get_adapter().end_sessions(...)`.
- [ ] The same service ends untracked DB-backed sessions by decoding `_auth_user_id` and deleting through `SessionStore(key).delete()`.
- [ ] The 100-session cap is removed; scanning is batched/streamed with bounded memory.
- [ ] Corrupt/undecodable session rows are logged and skipped without breaking revocation.
- [ ] If `request` belongs to the target user, the current request is logged out through `allauth.account.internal.flows.logout.logout(request, show_message=False)`.
- [ ] If `request` belongs to another user, only the target user's sessions are ended.
- [ ] `end_other_sessions(request, user) -> int` excludes the current session key from both tracked and untracked deletion.
- [ ] Non-DB session engines are logged and skipped for the untracked fallback.
- [ ] The operation is idempotent and returns the number of sessions ended.
- [ ] Tests cover tracked sessions, untracked sessions, other users, current logout, current preservation for "other", and repeated calls.

### Expected file changes

- `neuromancers_network/users/sessions.py`
- `neuromancers_network/users/tests/test_sessions.py`

### Notes

`UserSession` is the primary, indexed source. The `django_session` fallback exists for sessions created before installation and for any login path that bypasses allauth; it should be removed only after a separate coverage review.

---

## SESS-4 — Add session endpoints, actions and logout cleanup

**Status:** Blocked (not started)
**Blocked by:** SESS-2, SESS-3
**Blocks:** SESS-5

### Task

Wire the revocation services into HTTP endpoints and clean up `UserSession` rows on logout.

### Acceptance criteria

- [ ] `RevokeAllSessionsView` is POST-only, login-required, CSRF-protected and acts only on `request.user`.
- [ ] `usersessions_revoke_all` resolves to `/account/sessions/revoke-all/`.
- [ ] `account_revoke_sessions` calls `end_sessions_for_user(user, request=request)` and redirects to `/`.
- [ ] `account_revoke_other_sessions` calls `end_other_sessions(request, user)` and redirects back.
- [ ] `account_logout` uses the allauth logout flow and redirects to `/`.
- [ ] A `user_logged_out` receiver deletes the current `UserSession` row by `request.session.session_key`.
- [ ] The receiver is connected with a stable `dispatch_uid` and logs DB failures without breaking logout.
- [ ] GET on the revoke-all endpoint returns 405.
- [ ] Anonymous POST redirects to login.
- [ ] CSRF is enforced.
- [ ] A double POST is safe/idempotent.

### Expected file changes

- `neuromancers_network/users/views.py` (new)
- `neuromancers_network/users/actions.py`
- `neuromancers_network/users/signals.py`
- `config/urls.py`
- `neuromancers_network/users/tests/test_sessions.py`

### Notes

The current `account_logout` uses bare Django `logout()`; move it to the allauth flow to clear login stages consistently.

---

## SESS-5 — Build sessions listing and dashboard entry point

**Status:** Blocked (not started)
**Blocked by:** SESS-2, SESS-4
**Blocks:** SESS-8

### Task

Render the allauth session list in the DaisIE chrome, add the "sign out everywhere" action, and make the page discoverable from the Dashboard.

### Acceptance criteria

- [ ] Local `usersessions/usersession_list.html` extends `usersessions/base_manage.html`.
- [ ] The page shows Started, IP, Browser, Last seen (when tracked) and a Current badge.
- [ ] The page never renders `session_key` or `session.data`.
- [ ] One form posts to `{% url 'usersessions_list' %}` for "Sign out other sessions".
- [ ] A separate form posts to `{% url 'usersessions_revoke_all' %}` for "Sign out everywhere".
- [ ] The destructive action has a no-JS/CSP-safe confirmation.
- [ ] The Dashboard Account tab includes "Sessions & devices" linked with `reverse("usersessions_list")`.
- [ ] The Dashboard "Manage email" link uses `reverse("account_email")`.
- [ ] The Dashboard "Change password" link uses `reverse("account_change_password")`.
- [ ] Seed tests assert the new link and corrected URLs.

### Expected file changes

- `neuromancers_network/templates/usersessions/usersession_list.html` (new)
- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

Production bootstrap runs `seed_dashboard --force`, so the Dashboard changes apply on deploy. Admin edits to the seeded Dashboard body are overwritten by that existing behavior.

---

## SESS-6 — Revoke sessions on account deactivation

**Status:** Blocked (not started)
**Blocked by:** SESS-3
**Blocks:** SESS-8

### Task

Revoke all sessions when an account is deactivated, including self-deactivation, moderator deactivation and account-deletion requests.

### Acceptance criteria

- [ ] `deactivate_account` calls `end_sessions_for_user(user, request=request)` after saving deactivation flags.
- [ ] Self-deactivation logs out the current request immediately.
- [ ] Moderator deactivation ends the target member's sessions but leaves the moderator signed in.
- [ ] `request_account_deletion` inherits revocation because it calls `deactivate_account`.
- [ ] Deactivation remains idempotent.
- [ ] Tests cover tracked and untracked target sessions, plus the moderator-session preservation case.

### Expected file changes

- `neuromancers_network/users/services.py`
- `neuromancers_network/users/tests/test_deactivation.py`

### Notes

Do not revoke the actor's sessions when a moderator deactivates another member. The service must compare the request user to the target user before logging out.

---

## SESS-7 — Documentation, migration and operational notes

**Status:** Blocked (not started)
**Blocked by:** SESS-1 to SESS-6
**Blocks:** SESS-8

### Task

Document the new session model, URL, tracking behavior, migration step and privacy/retention position.

### Acceptance criteria

- [ ] Architecture docs note that active session management is provided by `allauth.usersessions`.
- [ ] Configuration docs mention `USERSESSIONS_TRACK_ACTIVITY` and the explicit DB session engine.
- [ ] Data-model docs or a dedicated note mention that `UserSession` stores IP/user-agent as security metadata.
- [ ] The retention/PII position is explicit: currently not in the GDPR export, or add it in a follow-up.
- [ ] Migration/ops notes state that bootstrap applies `usersessions.0001_initial` automatically.
- [ ] The repo `ROADMAP.md` is updated from this staged file when implementation begins.

### Expected file changes

- `docs/platform/architecture.md`
- `docs/platform/configuration.md`
- `docs/platform/data-model.md` (optional but recommended)
- `ROADMAP.md` (repo copy of this plan)

### Notes

If session metadata is classified as personal data, adding a `sessions.csv` to the member data export should be a follow-up story rather than silently omitted.

---

## SESS-8 — End-to-end verification and release gate

**Status:** Blocked (not started)
**Blocked by:** SESS-1 to SESS-7
**Blocks:** Release

### Task

Prove the complete flow across membership pages, Wagtail admin, public pages and deactivation.

### Acceptance criteria

- [ ] Focused tests pass for sessions, deactivation and seed pages.
- [ ] Full test suite passes.
- [ ] `manage.py check` passes.
- [ ] `ruff` passes.
- [ ] `mypy` passes.
- [ ] Manual smoke test: two browsers signed in; `/account/sessions/` shows both; "Sign out other sessions" keeps the current one; "Sign out everywhere" signs out both.
- [ ] Manual smoke test: a Wagtail admin session appears in the list and is revoked by "Sign out everywhere".
- [ ] Manual smoke test: `/sessions/` still serves the public meeting index.
- [ ] Manual smoke test: self-deactivation logs the member out; moderator deactivation leaves the moderator signed in.
- [ ] Migration has run in the target environment.
- [ ] Dashboard seed has run and shows "Sessions & devices" with corrected account links.

### Expected file changes

- Test files only, unless verification uncovers defects.

### Verification handovers

```text
HANDOVER
Purpose:   Apply the new allauth.usersessions table.
Command:   just manage migrate
Cwd:       /Users/giraffe/neuromancers_network
Env:       local compose environment (.env)
Expected:  "Applying usersessions.0001_initial... OK"
Verify:    just manage showmigrations usersessions
Blocked on: Focused session tests.
```

```text
HANDOVER
Purpose:   Run focused session, deactivation and seed regression tests.
Command:   just pytest --create-db neuromancers_network/users/tests/test_sessions.py neuromancers_network/users/tests/test_deactivation.py neuromancers_network/core/tests/test_seed_pages.py
Cwd:       /Users/giraffe/neuromancers_network
Expected:  all selected tests pass, no migration errors
Verify:    exit code 0
Blocked on: Full-suite and lint/type-check handovers.
```

---

# Epic: Configurable demo-data generation controls

## Locked decisions

- Admins set counts for peers, seekers and total meetings per peer; 1:1 / Group / Approval
  types are split deterministically from the meeting total.
- Per-field maximum is `999`; minimum is `0`. No aggregate total-user cap.
- Defaults remain `peer_count=2`, `seeker_count=2`, `meetings_per_peer=3`, preserving
  today's seeded dataset exactly.
- No database migration; all changes are forms, service, view, command and tests.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| DEMO-1 | Add configurable count fields to `DemoSeedForm` | Ready | — |
| DEMO-2 | Pass counts from the admin view into the seed service | Blocked | DEMO-1 |
| DEMO-3 | Honor `meetings_per_peer` and harden seed service | Ready | — |
| DEMO-4 | Add CLI parity flags | Blocked | DEMO-3 |
| DEMO-5 | Test coverage for configurable seeding | Blocked | DEMO-1 to DEMO-4 |
| DEMO-6 | End-to-end verification and release gate | Blocked | DEMO-5 |

---

## DEMO-1 — Add configurable count fields to `DemoSeedForm`

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** DEMO-2, DEMO-5

### Task

As a superuser, I want to choose how many peers, seekers and meetings are generated so
that demo data matches the scenario I am testing.

### Acceptance criteria

- [ ] `DemoSeedForm` adds `peer_count`, `seeker_count` and `meetings_per_peer`.
- [ ] Each field is an `IntegerField` with `min_value=0`, `max_value=999`.
- [ ] Defaults are `2`, `2`, `3` respectively.
- [ ] Labels/help text explain that meetings split across 1:1 / Group / Approval and that
      extras become additional 1:1 meetings.
- [ ] `clean()` rejects `include_paused_peer=True` when `peer_count == 0`.
- [ ] No aggregate user cap is enforced.
- [ ] The existing `email_base`, `password` and `confirm` fields are unchanged.
- [ ] The admin template requires no change (`{{ seed_form.as_p }}`).

### Expected file changes

- `neuromancers_network/core/forms.py`

---

## DEMO-2 — Pass counts from the admin view into the seed service

**Status:** Blocked (not started)
**Blocked by:** DEMO-1
**Blocks:** DEMO-5

### Task

As a superuser, I want the count values I submit to be applied when demo data is seeded.

### Acceptance criteria

- [ ] `DemoDataView.seed()` passes `peer_count`, `seeker_count` and `meetings_per_peer`
      from `cleaned_data` to `seed_demo_data(...)`.
- [ ] Form errors still re-render the page with submitted values intact.
- [ ] The success message continues to report users and meetings.
- [ ] No change to superuser/feature-flag guards.

### Expected file changes

- `neuromancers_network/core/views/demo_data.py`

---

## DEMO-3 — Honor `meetings_per_peer` and harden the seed service

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** DEMO-4, DEMO-5

### Task

As a superuser, I want meetings split across the demo types and seeds to tolerate any
peer/seeker/meeting count so that configuration never crashes or silently misbehaves.

### Acceptance criteria

- [ ] `seed_demo_data()` accepts `meetings_per_peer: int = 3`.
- [ ] `0` meetings creates no meetings and no activity for that peer.
- [ ] `1` meeting = 1:1 pay-after-join; `2` = adds Group; `3` = adds Approval-required.
- [ ] `n > 3` adds `n - 3` extra 1:1 meetings with deterministic titles.
- [ ] Activity at the default `3` reproduces current bookings, requests, review, refund and
      pending-approval records exactly.
- [ ] Zero seekers create meetings only; no bookings/reviews/refunds and no exception.
- [ ] `seeker_count != 2` no longer raises: replace `seeker_a, seeker_b = seekers` with
      safe indexing.
- [ ] `pause_index = min(2, peer_count)` so `include_paused_peer` works with one peer and is
      a no-op with zero peers.
- [ ] Extra meetings receive deterministic `cs_demo_extra_<peer>_<n>` booking IDs.
- [ ] Counts outside `0..999` raise `DemoDataError` (service-level guard, not only the form).
- [ ] Re-seeding remains idempotent for existing records.

### Expected file changes

- `neuromancers_network/core/demo_data.py`

### Notes

Lowering counts on re-seed does not delete previously seeded records; use cleanup to reset.
This is existing behavior and is tracked in the backlog.

---

## DEMO-4 — Add CLI parity flags

**Status:** Blocked (not started)
**Blocked by:** DEMO-3
**Blocks:** DEMO-5

### Task

As an operator, I want the management command to expose the same controls as the admin form.

### Acceptance criteria

- [ ] `demo_data seed` accepts `--peers`, `--seekers` and `--meetings` (type `int`).
- [ ] Defaults are `2`, `2`, `3`.
- [ ] Values are passed through to `seed_demo_data(...)`.
- [ ] Out-of-range values surface as `CommandError` via `DemoDataError`.
- [ ] Existing `--email`, `--password`, `--no-paused`, `--dry-run`, `--yes` behavior is unchanged.

### Expected file changes

- `neuromancers_network/core/management/commands/demo_data.py`

---

## DEMO-5 — Test coverage for configurable seeding

**Status:** Blocked (not started)
**Blocked by:** DEMO-1 to DEMO-4
**Blocks:** DEMO-6

### Task

As a maintainer, I want tests proving each count is honored and each edge case is safe.

### Acceptance criteria

- [ ] Service test: `peer_count=3`, `seeker_count=1`, `meetings_per_peer=5` asserts users,
      peers, seekers, meetings and bookings; also guards the seeker-unpack regression.
- [ ] Service test: `meetings_per_peer=1` creates one meeting and no approval/refund.
- [ ] Service test: `seeker_count=0` creates meetings without activity.
- [ ] Service test: negative and `>999` counts raise `DemoDataError`.
- [ ] Service test: `peer_count=1` with `include_paused_peer=True` pauses the only peer.
- [ ] Existing default-path test remains unchanged and passes.
- [ ] View test: valid counts POST successfully; invalid `peer_count` re-renders with an error.
- [ ] Form test: paused peer with `peer_count=0` is rejected.

### Expected file changes

- `neuromancers_network/core/tests/test_demo_data.py`
- `neuromancers_network/core/tests/test_demo_data_view.py`

---

## DEMO-6 — End-to-end verification and release gate

**Status:** Blocked (not started)
**Blocked by:** DEMO-5
**Blocks:** Release

### Task

Prove the controls work from the admin UI and CLI without regressing existing demo data.

### Acceptance criteria

- [ ] Focused tests pass for demo data and the demo-data view.
- [ ] `ruff` passes on all changed files.
- [ ] `mypy` passes.
- [ ] `manage.py check` passes.
- [ ] No migration is created by `makemigrations --check`.
- [ ] Manual smoke test: seed with custom counts and confirm the status table matches.
- [ ] Manual smoke test: cleanup removes the seeded data.
- [ ] Manual smoke test: CLI `--peers/--seekers/--meetings` produces the same result.

### Expected file changes

- Test files only, unless verification uncovers defects.

### Verification handovers

```text
HANDOVER
Purpose:   Lint and type-check changed demo-data files.
Command:   uv run ruff check neuromancers_network/core/forms.py neuromancers_network/core/demo_data.py neuromancers_network/core/views/demo_data.py neuromancers_network/core/management/commands/demo_data.py
Cwd:       /Users/giraffe/neuromancers_network
Env:       —
Expected:  "All checks passed!"
Verify:    exit code 0
Blocked on: Focused demo-data tests.
```

```text
HANDOVER
Purpose:   Run focused demo-data tests.
Command:   uv run pytest neuromancers_network/core/tests/test_demo_data.py neuromancers_network/core/tests/test_demo_data_view.py -q
Cwd:       /Users/giraffe/neuromancers_network
Env:       test DB available
Expected:  all selected tests pass
Verify:    exit code 0
Blocked on: Full-suite and manual smoke tests.
```

---

## Epic backlog (not scheduled in this release)

- Delete previously seeded users/meetings when re-seeding with lower counts.
- Optional aggregate total-user guardrail (removed in favour of the `999` per-field ceiling).
- Batch or background large seeds; `999 × 999` meetings inside one atomic transaction is `PERF-SENSITIVE` and unmeasured.

---

# Epic: Member notification channels and feed

## Locked decisions

- `NotificationPreference.channel_preferences` replaces `disabled_event_types` and stores
  `{event_type: {"website": bool, "email": bool}}`.
- **Website** means the in-app notification feed; **email** means the daisIE
  `EmailTemplate` bridge.
- `/notifications/` is a seeded `StandardPage` using the existing `notifications` Feed
  and existing mark-read/delete actions.
- Notification settings render inline on the feed page; the seeded Dashboard
  Notifications tab is removed.
- The `notifications` Feed is code-owned and reconciled by `seed_pages`.
- Transactional events always deliver on both channels, regardless of member preferences.
- The feed page and its main-menu link require authentication.
- No new Wagtail page model; the only model migration is the preference field change.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| NOTIF-1 | Replace opt-out list with per-channel preferences | Ready | — |
| NOTIF-2 | Enforce website and email channel policy | Blocked | NOTIF-1 |
| NOTIF-3 | Resolve notification links and summaries | Blocked | NOTIF-2 |
| NOTIF-4 | Seed the notifications feed and `/notifications/` page | Blocked | NOTIF-3 |
| NOTIF-5 | Build member and admin channel preference UI | Blocked | NOTIF-1, NOTIF-2 |
| NOTIF-6 | Remove the Dashboard tab and add the main-menu link | Blocked | NOTIF-4 |
| NOTIF-7 | Documentation and operational notes | Blocked | NOTIF-1 to NOTIF-6 |
| NOTIF-8 | End-to-end verification and release gate | Blocked | NOTIF-1 to NOTIF-7 |

---

## NOTIF-1 — Replace opt-out list with per-channel preferences

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** NOTIF-2, NOTIF-5

### Task

As a member, I want to choose website and email delivery separately per notification,
so that I can keep an update on the site without receiving an email, or turn it off
completely.

### Acceptance criteria

- [ ] `NotificationPreference.channel_preferences` is a `JSONField(default=dict, blank=True)`.
- [ ] `disabled_event_types` is removed from the model after the data migration.
- [ ] The forward migration copies every legacy disabled event to
      `channel_preferences[event] = {"website": False, "email": False}`.
- [ ] The reverse migration rebuilds `disabled_event_types` from entries where both
      channels are false.
- [ ] The migration docstring states that one-channel choices cannot be represented
      on rollback.
- [ ] `explicit_channels(event_type)` returns a `{"website": bool, "email": bool}`
      mapping only when both stored values are real booleans; otherwise it returns `None`.
- [ ] Unknown event keys and malformed entries fall back to admin-default policy rather
      than silently opting a member out.
- [ ] `channel_preferences_display` returns a short admin-list summary such as
      “3 off, 2 website only, 1 email only”.
- [ ] `makemigrations --check` reports no pending model changes after the migration.
- [ ] `manage.py check` passes.

### Expected file changes

- `neuromancers_network/inbox/models/preferences.py`
- `neuromancers_network/inbox/migrations/0011_notificationpreference_channels.py` (new)
- `neuromancers_network/inbox/tests/test_preferences.py`

### Notes

This is a `BREAKING` data migration. Existing opt-outs remain effective because every
legacy disabled event is copied to both channels off. Users with no preference row keep
the current admin-default behaviour.

---

## NOTIF-2 — Enforce website and email channel policy

**Status:** Blocked (not started)
**Blocked by:** NOTIF-1
**Blocks:** NOTIF-3, NOTIF-5

### Task

As a member, I want my channel choices to decide whether an event appears in my feed
and whether it is emailed to me.

### Acceptance criteria

- [ ] `NotificationChannel` is a `TextChoices` enum with `WEBSITE` and `EMAIL`.
- [ ] `should_notify(user, event_type, channel=NotificationChannel.WEBSITE)` checks
      authentication, transactional events, explicit member preferences, then admin
      defaults, in that order.
- [ ] Transactional events return `True` for both channels before preferences are read.
- [ ] An explicit preference entry wins over `NotificationSettings.default_disabled_event_types`,
      allowing members to opt back in.
- [ ] `notification_policy()` returns one `(transactional, default_disabled)` snapshot.
- [ ] `channels_for(user, event_type, *, policy=None)` uses the snapshot and avoids one
      `NotificationSettings.load()` query per event.
- [ ] `persist_notifications` gates website rows with `NotificationChannel.WEBSITE`.
- [ ] `recipients_from_payload` gates email recipients with `NotificationChannel.EMAIL`.
- [ ] Both user querysets use `select_related("notification_preference")`.
- [ ] `skip_in_app` still suppresses website rows only.
- [ ] Tests cover website-only, email-only, both-off, transactional override,
      default-disabled opt-in, and malformed preference data.
- [ ] No broad `except Exception` fallback is introduced.

### Expected file changes

- `neuromancers_network/inbox/services.py`
- `neuromancers_network/inbox/events.py`
- `neuromancers_network/inbox/bridges.py`
- `neuromancers_network/inbox/tests/test_channels.py` (new)
- `neuromancers_network/inbox/tests/test_bus.py`

### Notes

This is a deliberate behaviour change: an explicit member save now overrides
`default_disabled_event_types`, matching the existing help text (“unless they opt back
in”). Transactional events remain non-negotiable.

---

## NOTIF-3 — Resolve notification links and summaries

**Status:** Blocked (not started)
**Blocked by:** NOTIF-2
**Blocks:** NOTIF-4

### Task

As a member, I want a notification to link me to the relevant booking, meeting,
review or account page so that I can act on it immediately.

### Acceptance criteria

- [ ] `inbox/links.py` exposes `notification_link(user, event_type, payload) -> str`
      and a single notifications-page URL constant/helper.
- [ ] `meeting` events use `Meeting.get_absolute_url()`.
- [ ] `review` events use `Review.get_absolute_url()` when available, otherwise the
      member’s reviews page.
- [ ] `meetingrequest`, `booking` and `refundrequest` events link providers to
      `/provider-bookings/` and everyone else to `/my-bookings/`.
- [ ] Account, identity, moderation, data-export and report events link to `/dashboard/`.
- [ ] The fallback link is the seeded `/notifications/` page.
- [ ] `Notification.url` returns `link_url` or the notifications-page fallback.
- [ ] `persist_notifications` populates `link_url` per recipient and `body` from
      `meta.meeting_title`, `meta.reason`, or an empty string.
- [ ] Expected lookup failures (`ObjectDoesNotExist`, `DetailPageConfigurationError`)
      fall back to the notifications page and are logged; they do not suppress row creation.
- [ ] Tests cover meeting, review, provider booking, seeker booking, account fallback,
      and an empty stored link.

### Expected file changes

- `neuromancers_network/inbox/links.py` (new)
- `neuromancers_network/inbox/models/notification.py`
- `neuromancers_network/inbox/events.py`
- `neuromancers_network/inbox/tests/test_links.py` (new)
- `neuromancers_network/inbox/tests/test_bus.py`

### Notes

Link resolution is best-effort. Meeting and review detail URLs can later 404 if the
target is unpublished or deleted; booking/refund links intentionally use stable list
pages. Historical notifications are not backfilled by this story.

---

## NOTIF-4 — Seed the notifications feed and `/notifications/` page

**Status:** Blocked (not started)
**Blocked by:** NOTIF-3
**Blocks:** NOTIF-6

### Task

As a member, I want a notifications page that shows all my notifications, lets me mark
them read or delete them, and gives me access to my notification settings.

### Acceptance criteria

- [ ] `seed_pages` creates a live `StandardPage` with slug `notifications`,
      title `Notifications`, audience `authenticated`, and denial behaviour `403`.
- [ ] The `notifications` Feed keeps context model `notification`.
- [ ] The Feed uses `page_size = 10`, `order_by = "-created_at"`, and empty message
      “You have no notifications yet.”
- [ ] The Feed item design shows title, body, a `View` button using
      `{{ notification.url }}`, `Mark as read`, and `Delete`.
- [ ] `Mark as read` posts to `notifications.mark_read` with target
      `{{ notification.pk }}`.
- [ ] `Delete` posts to `notifications.delete` with target `{{ notification.pk }}`.
- [ ] The Feed has the `unread` boolean filter labelled “Unread only”.
- [ ] The notifications Feed is reconciled on every `seed_pages` run because it is
      code-owned.
- [ ] The page body contains a header, `notifications.mark_all_read`, the notifications
      Feed block, a settings header, and the `settings.notifications` action form.
- [ ] The page body is seeded only when empty, preserving later admin edits.
- [ ] Tests assert the Feed configuration, item actions, filter, page existence,
      audience gating, and page-body contents.

### Expected file changes

- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

The notifications Feed is deliberately code-owned: admin edits to that Feed are
overwritten by `seed_pages`. The page body follows the existing “fill only when empty”
seed convention, so later editor changes are retained unless `--force` is used.

---

## NOTIF-5 — Build member and admin channel preference UI

**Status:** Blocked (not started)
**Blocked by:** NOTIF-1, NOTIF-2
**Blocks:** NOTIF-7

### Task

As a member, I want two channel choices per notification on the feed page; as an
operator, I want to inspect and correct a member’s channel settings.

### Acceptance criteria

- [ ] `NotificationForm` exposes `website_event_types` and `email_event_types`, both
      sourced from `member_optout_choices()`.
- [ ] Initial checked values use `channels_for()` with one policy snapshot per form.
- [ ] Saving writes a complete `channel_preferences` map for every offered event.
- [ ] Both channels unchecked = off; only website = website-only; only email =
      email-only; both checked = website and email.
- [ ] Entries for events outside the currently offered set are preserved.
- [ ] Help text explains the three states and that transactional messages are always sent.
- [ ] `NotificationPreferenceAdminForm` exposes both channel lists and round-trips the
      map without raw JSON.
- [ ] The admin viewset lists `channel_preferences_display` and edits both channel fields.
- [ ] `profile_save_notification_preferences` writes the new map, or is retired together
      with its action registration.
- [ ] Tests cover member-form initial values, save round-trip, POST to
      `/dashboard/forms/settings.notifications/`, anonymous rejection, admin-form
      round-trip, and unknown event rejection.

### Expected file changes

- `neuromancers_network/users/settings.py`
- `neuromancers_network/inbox/forms.py`
- `neuromancers_network/inbox/wagtail_hooks.py`
- `neuromancers_network/users/actions.py`
- `neuromancers_network/users/tests/test_notification_settings.py` (new)
- `neuromancers_network/inbox/tests/test_preferences.py`

### Notes

The endpoint remains `settings.notifications` because the feed page embeds the existing
htmx settings section. Only the Dashboard tab is removed (NOTIF-6).

---

## NOTIF-6 — Remove the Dashboard tab and add the main-menu link

**Status:** Blocked (not started)
**Blocked by:** NOTIF-4
**Blocks:** NOTIF-7

### Task

As a signed-in member, I want Notifications in the main menu and no duplicate
Notifications tab in my Dashboard.

### Acceptance criteria

- [ ] `dashboard_page_body` no longer contains a Notifications tab or the
      `settings.notifications` action form.
- [ ] The Navigation menu contains a `Notifications` link to the seeded page with
      audience `authenticated`.
- [ ] `_link_value` accepts an optional audience argument without changing existing
      callers.
- [ ] The menu is reconciled on every `seed_pages` run.
- [ ] Seed tests assert that “Save notifications” is absent from the Dashboard body.
- [ ] Seed tests assert the menu link text, destination, and `authenticated` audience.
- [ ] A page test confirms anonymous visitors cannot see or access the link.
- [ ] `seed_dashboard --force` and `seed_pages` remain the deployment steps.

### Expected file changes

- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

Production bootstrap and local startup already run `seed_pages` and
`seed_dashboard --force`. Existing admin edits to the Dashboard body are overwritten by
that existing behaviour.

---

## NOTIF-7 — Documentation and operational notes

**Status:** Blocked (not started)
**Blocked by:** NOTIF-1 to NOTIF-6
**Blocks:** NOTIF-8

### Task

As a maintainer or operator, I want the channel model, feed page, migration impact and
seed behaviour documented so that deployment and rollback are predictable.

### Acceptance criteria

- [ ] `docs/notifications.rst` documents the per-event channel matrix and
      `should_notify(user, event_type, channel)`.
- [ ] The docs cover the notifications page, unread filter, mark-read/delete actions,
      mark-all-read, inline settings, and the authenticated main-menu link.
- [ ] The docs state that transactional events bypass channel preferences.
- [ ] The docs state that the Dashboard Notifications tab was removed.
- [ ] The docs explain that the `notifications` Feed is code-owned and overwritten by
      `seed_pages`.
- [ ] The migration rollback caveat for one-channel choices is documented.
- [ ] `docs/platform/data-model.md` mentions `NotificationPreference.channel_preferences`.
- [ ] Historical `link_url` backfill is listed as an explicit follow-up, not assumed.
- [ ] Deployment notes list `migrate`, `seed_pages`, and `seed_dashboard --force`.

### Expected file changes

- `docs/notifications.rst`
- `docs/platform/data-model.md`

### Notes

No runtime code changes are expected in this story.

---

## NOTIF-8 — End-to-end verification and release gate

**Status:** Blocked (not started)
**Blocked by:** NOTIF-1 to NOTIF-7
**Blocks:** Release

### Task

As a maintainer, I want proof that channel choices, the feed page, actions and menu
link work together without regressing existing notification delivery.

### Acceptance criteria

- [ ] Focused inbox, core and users tests pass.
- [ ] `ruff` passes on changed files.
- [ ] `mypy` passes.
- [ ] `manage.py check` passes.
- [ ] `makemigrations --check` reports no pending changes.
- [ ] Manual smoke test: a member with both channels enabled receives a feed row and
      an email.
- [ ] Manual smoke test: a website-only member receives a feed row and no email.
- [ ] Manual smoke test: an off member receives neither.
- [ ] Manual smoke test: mark read, mark all read, delete, unread filter and Load more
      all work.
- [ ] Manual smoke test: the View button reaches the correct booking/meeting/review page.
- [ ] Manual smoke test: anonymous visitors get 403 at `/notifications/` and do not see
      the menu link.
- [ ] Manual smoke test: signed-in members see the menu link and no Dashboard
      Notifications tab.
- [ ] Migration and both seed commands have run in the target environment.

### Expected file changes

- Test files only, unless verification uncovers defects.

### Verification handovers

```text
HANDOVER
Purpose:   Apply the preference migration and seed the notifications page, feed and menu.
Command:   just manage migrate
           just manage seed_pages
           just manage seed_dashboard --force
Cwd:       /Users/giraffe/neuromancers_network
Env:       local compose environment (.env)
Expected:  migration applies; /notifications/ exists; Navigation contains Notifications;
           Dashboard has no Notifications tab.
Verify:    open /notifications/ as a signed-in member and check the feed, actions, settings
           and menu link.
Blocked on: Focused test and lint handovers.
```

```text
HANDOVER
Purpose:   Run focused notification, seed and settings tests.
Command:   just pytest neuromancers_network/inbox/tests/test_channels.py \
             neuromancers_network/inbox/tests/test_preferences.py \
             neuromancers_network/inbox/tests/test_actions.py \
             neuromancers_network/inbox/tests/test_links.py \
             neuromancers_network/inbox/tests/test_bus.py \
             neuromancers_network/core/tests/test_seed_pages.py \
             neuromancers_network/users/tests/test_notification_settings.py
Cwd:       /Users/giraffe/neuromancers_network
Env:       test database available
Expected:  all selected tests pass
Verify:    exit code 0
Blocked on: Full-suite and manual smoke tests.
```

```text
HANDOVER
Purpose:   Lint, type-check and run Django checks on changed code.
Command:   uv run ruff check neuromancers_network/inbox neuromancers_network/core neuromancers_network/users
           uv run mypy neuromancers_network/inbox neuromancers_network/core neuromancers_network/users
           uv run manage.py check
           uv run manage.py makemigrations --check
Cwd:       /Users/giraffe/neuromancers_network
Env:       local virtualenv; no secrets
Expected:  no lint, type, check or pending-migration errors
Verify:    paste the output
Blocked on: Release gate review.
```

---

## Notification epic backlog (not scheduled in this release)

- Backfill `Notification.link_url` for historical notifications; the `Notification.url`
  property provides a fallback, not a true backfill.
- Mark a notification read automatically when its View link is clicked.
- Add an unread-count badge to the main-menu Notifications link.
- Add a retention/purge policy for old notifications.
- Add an admin-configurable default channel policy (for example, email off by default).
- Add a browser-push channel if “website” later expands beyond the in-app feed.
- Add email digests or batching instead of one email per event.

---

## Backlog (not scheduled in this release)

These are explicitly out of the current local-only scope:

- Per-session revoke from the browser UI. Headless allauth supports it; the server-rendered template does not.
- A management command or Celery task to purge stale `UserSession` rows.
- Including `UserSession` metadata in the member data export.
- Upstream `django-allauth` changes: configurable `USERSESSIONS_URL_PREFIX`, `end_all_sessions` browser flow, per-session browser UI.
- Upstream `wagtail-daisIE` changes: admin-designable sessions page and DaisyUI element overrides for tables/badges.
