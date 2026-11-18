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

# Epic: Atomised profile settings and removal of dead profile UI

## Locked decisions

- `Profile Settings` is split into one dedicated action form per user-editable field.
- The field inventory is fixed at 23 sections across six headers; no new Dashboard tab is added.
- Header order in the Profile tab: **About you**, **Access needs**, **Privacy**, **Care provider profile**, **Calendar visibility**, **Review preferences**.
- Provider-only groups are wrapped in a `StackBlock` with audience `has_peer_profile`, so non-providers receive no provider forms or htmx requests.
- Action keys follow `settings.user_profile.<field>` and `settings.peer_profile.<field>`.
- The grouped `settings.privacy` action form is removed. `visibility` and `access_needs_visible_to_peer` remain as atomised fields.
- The grouped `settings.profile` action form is removed.
- Legacy actions `profile.edit`, `profile.save_access_needs`, `profile.save_visibility` and `profile.save_notification_preferences` are removed.
- `ProfileEditFormPage` and `ProfileEditFormField` are deleted. Existing page rows are deleted by a data migration; the page content is **irreversibly lost**.
- The profile picture upload and the named-template JSON editors are included in this epic.
- One registry drives action configuration, form construction, Dashboard seeding and tests.
- One settings endpoint and one section renderer are reused; no new page types, block types, database tables or dependencies.
- Account and notification settings are unchanged. `SettingsPage` is already `is_creatable=False` and deleted by `seed_pages`, so it is not touched.
- `seed_dashboard --force` is a required deployment step because stored Dashboard bodies still reference removed action keys and the `edit-profile` page.

## Field inventory

| Header | Fields, in order | Audience |
|---|---|---|
| About you | profile picture, bio, country, timezone, languages | authenticated |
| Access needs | access_needs, access_needs_visible_to_peer, access_needs_templates | authenticated |
| Privacy | visibility | authenticated |
| Care provider profile | peer bio, peer languages, peer countries, peer tags, default_terms, terms_templates | has_peer_profile |
| Calendar visibility | show_calendar, show_peer_meeting_details, show_group_meeting_details | has_peer_profile |
| Review preferences | show_review_rating, show_rating_count, show_sessions_count, accepts_reviews, reviews_require_approval | has_peer_profile |

## Coordination notes

- This epic retires `profile.save_notification_preferences`. The NOTIF epic must not reintroduce it; NOTIF-5 should rely on `settings.notifications` only.
- This epic touches `config/settings/base.py`, `users/settings.py`, `users/actions.py`, `seed_dashboard.py` and `test_seed_pages.py`, which the NOTIF epic also touches. Sequence the epics or rebase deliberately.
- The `ProfileEditFormPage` migration is destructive. Take a database backup before applying it in a shared environment.
- Confirm the production bootstrap runs `seed_dashboard --force`; otherwise run it explicitly in the release.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| PROF-1 | Add the profile field registry and generated action configuration | Ready | — |
| PROF-2 | Build single-field profile forms and the settings endpoint | Blocked | PROF-1 |
| PROF-3 | Add JSON editors for named access-needs and terms templates | Blocked | PROF-2 |
| PROF-4 | Add profile picture upload and replacement | Blocked | PROF-2 |
| PROF-5 | Seed the atomised Profile tab with provider audience gating | Blocked | PROF-2, PROF-3, PROF-4 |
| PROF-6 | Load settings forms lazily and verify Dashboard performance | Blocked | PROF-5 |
| PROF-7 | Remove Privacy Settings and dead profile actions | Blocked | PROF-5 |
| PROF-8 | Delete ProfileEditFormPage and retire its page data | Blocked | PROF-5 |
| PROF-9 | Document the atomised profile settings and destructive migration | Blocked | PROF-1 to PROF-8 |
| PROF-10 | End-to-end verification and release gate | Blocked | PROF-1 to PROF-9 |

---

## PROF-1 — Add the profile field registry and generated action configuration

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** PROF-2

### Task

As a maintainer, I want one registry that declares every editable profile field and its Dashboard action key, so that action choices, forms, seeding and tests cannot drift apart.

### Acceptance criteria

- [ ] New pure module `neuromancers_network/users/profile_sections.py` imports no models and no Django settings.
- [ ] `ProfileSection` and `ProfileGroup` are frozen, typed dataclasses with `key`, `label`, `model`, `field`, `kind` and `audience`.
- [ ] `PROFILE_GROUPS` contains exactly the six headers and 23 fields in the field inventory.
- [ ] `PROFILE_SECTIONS` is the flattened tuple of all sections.
- [ ] `PROFILE_SECTIONS_BY_KEY` rejects duplicate keys with `ImproperlyConfigured`, not `assert`.
- [ ] `PROFILE_ACTION_CONFIG` is generated for every section with a human-readable label and handler `neuromancers_network.users.settings.action_handler`.
- [ ] `config/settings/base.py` spreads `PROFILE_ACTION_CONFIG` into `WAGTAIL_DAISIE_ACTIONS` without duplicating keys.
- [ ] The Wagtail admin action dropdown exposes all 23 profile options.
- [ ] Tests assert unique keys, existing model fields, matching action config and resolvable handlers.
- [ ] No new dependency is added.

### Expected file changes

- `neuromancers_network/users/profile_sections.py` (new)
- `config/settings/base.py`
- `neuromancers_network/users/tests/test_profile_sections.py` (new)

### Notes

This story registers action keys for JSON and avatar sections before those forms exist. Do not deploy the epic mid-way; PROF-10 is the release gate.

---

## PROF-2 — Build single-field profile forms and the settings endpoint

**Status:** Blocked (not started)
**Blocked by:** PROF-1
**Blocks:** PROF-3, PROF-4, PROF-5

### Task

As a member, I want each profile field to save on its own so that I can update one detail without resubmitting unrelated data.

### Acceptance criteria

- [ ] New `users/profile_forms.py` builds one cached `ModelForm` class per registry section using `modelform_factory`.
- [ ] Every generated form exposes exactly one field.
- [ ] `ProfileFieldForm` overrides only the fields that need it:
  - `country` → country select with a blank “Not set” option.
  - `languages`, `countries`, `tags` → autocomplete multi-select with active taxonomy values.
  - `default_terms` → textarea.
- [ ] M2M querysets include active values plus values already selected, so opening one field never silently drops an inactive selection.
- [ ] New inactive taxonomy values are rejected by choice validation.
- [ ] Scalar saves use `update_fields`; M2M saves use `save_m2m()`.
- [ ] `build_profile_form(section, request, data=None, files=None)` is the single form factory entry point.
- [ ] `settings_section` requires authentication, rejects unknown keys with 404 and checks section audience.
- [ ] Non-peer requests for `has_peer_profile` sections return 404.
- [ ] GET returns the `_section.html` fragment; POST validates, saves, returns the saved fragment for htmx or redirects with a message.
- [ ] `SECTIONS` maps every `kind="field"` section plus the unchanged `settings.account` and `settings.notifications`.
- [ ] Existing `settings.profile` and `settings.privacy` may remain temporarily until PROF-7.
- [ ] Tests cover scalar, boolean, choice, M2M, inactive values, anonymous access, htmx POST and one-field isolation.
- [ ] `manage.py check` passes.

### Expected file changes

- `neuromancers_network/users/profile_forms.py` (new)
- `neuromancers_network/users/settings.py`
- `neuromancers_network/users/tests/test_profile_settings.py` (new)

### Notes

No model changes. The old grouped forms remain functional until PROF-7 so the epic can be reviewed incrementally.

---

## PROF-3 — Add JSON editors for named access-needs and terms templates

**Status:** Blocked (not started)
**Blocked by:** PROF-2
**Blocks:** PROF-5

### Task

As a member or care provider, I want to edit named access-needs and terms templates as structured JSON so that I can manage reusable templates without admin access.

### Acceptance criteria

- [ ] `validate_named_templates` accepts a list of objects containing string `name` and `body` keys.
- [ ] It rejects non-list values, non-object entries, missing/non-string keys, blank names and oversized payloads.
- [ ] Bounds are explicit: at most 50 entries, name at most 100 characters, body at most 5,000 characters.
- [ ] Both `settings.user_profile.access_needs_templates` and `settings.peer_profile.terms_templates` are registered.
- [ ] JSON forms render valid, pretty-printed JSON as their initial value, not Python `repr` output.
- [ ] Malformed JSON and invalid shape produce field errors and write nothing.
- [ ] Valid payloads round-trip into the JSONField.
- [ ] Peer terms sections return 404 for non-providers.
- [ ] Tests cover valid, malformed, wrong-shape and oversized payloads.

### Expected file changes

- `neuromancers_network/users/profile_forms.py`
- `neuromancers_network/users/tests/test_profile_settings.py`

### Notes

Raw JSON is a deliberate interim editor. A purpose-built named-template UI is in the epic backlog.

---

## PROF-4 — Add profile picture upload and replacement

**Status:** Blocked (not started)
**Blocked by:** PROF-2
**Blocks:** PROF-5

### Task

As a member, I want to upload or replace my profile picture from my settings so that my avatar stays current.

### Acceptance criteria

- [ ] `ProfilePictureForm` exposes exactly one image field.
- [ ] The upload runs through the existing `users.avatar.store_image()` GetPronto flow.
- [ ] The form validates the file with the existing `validate_image` and an explicit maximum file size.
- [ ] The form receives `request` and passes it to `store_image`.
- [ ] Only `clientele.APIException` and `OSError`/`URLError` are caught; failures are logged with context and shown as a user-safe form error.
- [ ] No secret, API response body or uploaded file content is logged.
- [ ] The shared section template shows the current avatar URL and reflects the new URL after a successful save.
- [ ] `settings.user_profile.profile_picture` is registered.
- [ ] Tests mock the external API and cover valid upload, replacement, non-image, oversized file and API failure.
- [ ] A failed upload leaves the existing profile picture unchanged.

### Expected file changes

- `neuromancers_network/users/profile_forms.py`
- `neuromancers_network/templates/users/settings/_section.html`
- `neuromancers_network/users/tests/test_profile_settings.py`

### Notes

Removing a profile picture is not in scope; it is listed in the epic backlog. The existing GetPronto timeout and replacement behaviour are reused.

---

## PROF-5 — Seed the atomised Profile tab with provider audience gating

**Status:** Blocked (not started)
**Blocked by:** PROF-2, PROF-3, PROF-4
**Blocks:** PROF-6, PROF-7, PROF-8

### Task

As a member, I want the Profile tab to show my fields under clear headers, with provider-only fields hidden from non-providers, so the page is intuitive and safe.

### Acceptance criteria

- [ ] `dashboard_page_body` builds the Profile tab from `PROFILE_GROUPS` in the locked order.
- [ ] The six headers appear: About you, Access needs, Privacy, Care provider profile, Calendar visibility, Review preferences.
- [ ] Each of the 23 fields is rendered as a separate `ActionFormBlock` using its registry key.
- [ ] The three provider groups are wrapped in a `StackBlock` with audience `has_peer_profile`.
- [ ] Non-providers receive no provider forms or provider htmx fragments.
- [ ] `settings.profile` and `settings.privacy` are removed from the seeded Profile/Data tabs.
- [ ] The `Edit profile` page button is removed from the seeded Profile tab.
- [ ] Existing Notifications, Calendar feed, Account, Data + Security, Terms and Billing tabs keep their current content.
- [ ] Seed tests assert every profile action key, every header, the provider audience and the absence of removed keys/buttons.
- [ ] The deployment notes state that `seed_dashboard --force` is required.

### Expected file changes

- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

`seed_dashboard --force` overwrites the seeded Dashboard body; existing admin edits to that body are lost by design.

---

## PROF-6 — Load settings forms lazily and verify Dashboard performance

**Status:** Blocked (not started)
**Blocked by:** PROF-5
**Blocks:** PROF-10

### Task

As a member, I want settings forms to load only when visible so that the larger Profile tab stays responsive.

### Acceptance criteria

- [ ] The project override `wagtail_daisIE/blocks/data/action_form.html` uses `hx-trigger="revealed once"` instead of `load`.
- [ ] The `<noscript>` fallback link remains.
- [ ] Non-settings action forms are unchanged.
- [ ] Forms in hidden provider stacks are not rendered for non-providers.
- [ ] Off-screen forms load when scrolled into view.
- [ ] Forms in non-active tabs load when the tab is activated.
- [ ] Manual verification records the number of network requests before and after scrolling.
- [ ] No performance improvement is claimed until the browser check is recorded.

### Expected file changes

- `neuromancers_network/templates/wagtail_daisIE/blocks/data/action_form.html`

### Notes

`PERF-SENSITIVE` and currently unmeasured. If `revealed` does not fire for hidden tab panels, stop and report before changing the approach.

---

## PROF-7 — Remove Privacy Settings and dead profile actions

**Status:** Blocked (not started)
**Blocked by:** PROF-5
**Blocks:** PROF-9, PROF-10

### Task

As a maintainer, I want the grouped Profile/Privacy forms and unused legacy profile actions removed so there is one obvious path per field.

### Acceptance criteria

- [ ] `settings.profile` and `settings.privacy` are removed from `WAGTAIL_DAISIE_ACTIONS`.
- [ ] `ProfileForm`, `PrivacyForm`, `_profile_form`, `_privacy_form` and their `SECTIONS` entries are removed.
- [ ] `profile.edit`, `profile.save_access_needs`, `profile.save_visibility` and `profile.save_notification_preferences` are removed from action config and `users/actions.py`.
- [ ] Unused imports and helpers are removed from `users/actions.py`.
- [ ] `settings.account` and `settings.notifications` continue to work unchanged.
- [ ] No repository references to the removed keys or handlers remain.
- [ ] Tests assert the removed keys are absent and the atomised replacements still save.
- [ ] `manage.py check` passes.

### Expected file changes

- `config/settings/base.py`
- `neuromancers_network/users/settings.py`
- `neuromancers_network/users/actions.py`
- `neuromancers_network/users/tests/test_profile_settings.py`

### Notes

This retires `profile.save_notification_preferences`; the notification epic must use `settings.notifications` only.
Run or confirm `seed_dashboard --force` in the same release so stored bodies do not reference removed keys.

---

## PROF-8 — Delete ProfileEditFormPage and retire its page data

**Status:** Blocked (not started)
**Blocked by:** PROF-5
**Blocks:** PROF-9, PROF-10

### Task

As an admin, I want the empty Edit Profile page removed from the page tree and Admin UI so nobody can create or visit a dead page.

### Acceptance criteria

- [ ] `neuromancers_network/users/forms_pages.py` is deleted.
- [ ] `ProfileEditFormField` and `ProfileEditFormPage` imports and `__all__` entries are removed from `users/models/__init__.py`.
- [ ] `"users.ProfileEditFormPage"` is removed from `HomePage.subpage_types`.
- [ ] The `ProfileEditFormPage` import and `("edit-profile", "Edit Profile")` entry are removed from `seed_pages.FORM_PAGES`.
- [ ] `seed_dashboard` contains no `Edit profile` button.
- [ ] New migration `users/0016_delete_profile_edit_form_page.py`:
  - deletes matching page rows via historical `Page` and `ContentType` models;
  - deletes the stale content type;
  - deletes `ProfileEditFormField` and `ProfileEditFormPage` models.
- [ ] The migration docstring states that page content and revisions are irreversibly deleted.
- [ ] Reverse migration can recreate empty tables but cannot restore page content.
- [ ] `seed_pages()` creates no `edit-profile` page.
- [ ] `ProfileEditFormPage` is absent from `get_page_models()`.
- [ ] `makemigrations --check` reports no pending changes after the migration.
- [ ] `manage.py check` passes.
- [ ] The release notes require a database backup before migration.

### Expected file changes

- `neuromancers_network/users/forms_pages.py` (delete)
- `neuromancers_network/users/models/__init__.py`
- `neuromancers_network/core/models/pages.py`
- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/users/migrations/0016_delete_profile_edit_form_page.py` (new)
- `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

`BREAKING` and destructive. No descendant pages are expected because `ProfileEditFormPage.subpage_types = []`, but deletion must still go through page rows so revisions and form submissions cascade.

---

## PROF-9 — Document the atomised profile settings and destructive migration

**Status:** Blocked (not started)
**Blocked by:** PROF-1 to PROF-8
**Blocks:** PROF-10

### Task

As a maintainer or operator, I want the settings architecture, action keys and destructive migration documented so deployment and rollback are predictable.

### Acceptance criteria

- [ ] `docs/users.rst` documents the atomised Profile tab, its six headers, one-field save behaviour and provider audience gating.
- [ ] It documents that the grouped Privacy Settings and Profile Settings forms were removed.
- [ ] It documents the avatar upload/replacement flow and the JSON template editors.
- [ ] `docs/platform/architecture.md` documents the registry → action config → form builder → settings endpoint flow.
- [ ] `docs/platform/configuration.md` documents the `settings.user_profile.*` and `settings.peer_profile.*` key convention and generated `WAGTAIL_DAISIE_ACTIONS` entries.
- [ ] `docs/platform/data-model.md` records the removal of `ProfileEditFormPage`/`ProfileEditFormField`.
- [ ] `docs/platform/providers/getpronto.md` notes the avatar upload path and user-safe failure behaviour.
- [ ] Deployment notes list `migrate`, database backup and `seed_dashboard --force`.
- [ ] Rollback notes state that deleted page content cannot be restored automatically.
- [ ] The docs state that `profile.save_notification_preferences` is retired.
- [ ] No runtime code changes are expected.

### Expected file changes

- `docs/users.rst`
- `docs/platform/architecture.md`
- `docs/platform/configuration.md`
- `docs/platform/data-model.md`
- `docs/platform/providers/getpronto.md`

---

## PROF-10 — End-to-end verification and release gate

**Status:** Blocked (not started)
**Blocked by:** PROF-1 to PROF-9
**Blocks:** Release

### Task

As a maintainer, I want proof that every profile field, upload, hidden provider section and removal works together without regressing the Dashboard.

### Acceptance criteria

- [ ] Focused profile, settings and seed tests pass.
- [ ] Full test suite passes.
- [ ] `manage.py check` passes.
- [ ] `ruff` passes on changed files.
- [ ] `mypy` passes.
- [ ] `makemigrations --check` reports no pending changes.
- [ ] Migration has run in the target environment after a backup.
- [ ] `seed_dashboard --force` has run.
- [ ] Manual smoke test: a non-provider sees only the member headers and no provider forms.
- [ ] Manual smoke test: a provider sees all six headers and provider fields.
- [ ] Manual smoke test: each representative field type saves only its own value.
- [ ] Manual smoke test: avatar upload and replacement work; invalid files show an error.
- [ ] Manual smoke test: valid JSON templates save; malformed JSON shows an error.
- [ ] Manual smoke test: visibility and access-needs sharing save without the Privacy Settings form.
- [ ] Manual smoke test: `/edit-profile/` does not exist and no Edit profile button is shown.
- [ ] Manual smoke test: no Dashboard action form returns 404 after seeding.
- [ ] Browser network check: only visible forms load initially; hidden provider sections issue no requests; scrolling and tab switching load the remainder.
- [ ] Release notes call out the destructive migration and the mandatory Dashboard seed.

### Expected file changes

- Test files only, unless verification uncovers defects.

### Verification handovers

```text
HANDOVER
Purpose:   Back up, apply the ProfileEditFormPage removal migration and refresh the Dashboard.
Command:   just manage migrate
           just manage seed_dashboard --force
Cwd:       /Users/giraffe/neuromancers_network
Env:       local/staging environment with a database backup already taken
Expected:  migration applies; Dashboard body contains the atomised profile keys and no
           settings.profile, settings.privacy or edit-profile button.
Verify:    just manage showmigrations users
           just manage check
           open /dashboard/?tab=profile as a non-provider and as a provider.
Blocked on: Migration review and confirmation that irreversible page deletion is acceptable.
```

```text
HANDOVER
Purpose:   Run focused profile, settings and seed regression tests.
Command:   just pytest neuromancers_network/users/tests/test_profile_sections.py \
             neuromancers_network/users/tests/test_profile_settings.py \
             neuromancers_network/users/tests/test_settings_render.py \
             neuromancers_network/core/tests/test_seed_pages.py
Cwd:       /Users/giraffe/neuromancers_network
Env:       test database available
Expected:  all selected tests pass
Verify:    exit code 0
Blocked on: Full-suite, lint and type-check handovers.
```

```text
HANDOVER
Purpose:   Lint, type-check and run Django checks on the changed code.
Command:   uv run ruff check neuromancers_network/users neuromancers_network/core config/settings/base.py
           uv run ruff format --check neuromancers_network/users neuromancers_network/core config/settings/base.py
           uv run mypy neuromancers_network/users neuromancers_network/core
           uv run manage.py check
           uv run manage.py makemigrations --check
Cwd:       /Users/giraffe/neuromancers_network
Env:       local virtualenv; no secrets
Expected:  no lint, format, type, check or pending-migration errors
Verify:    paste the output
Blocked on: Release gate review and browser performance check.
```

---

## Profile settings epic backlog (not scheduled in this release)

- Add a remove/clear profile picture action.
- Replace the raw JSON named-template editors with a purpose-built name/body repeater UI.
- Atomise Account settings and Notification settings using the same registry pattern where it adds value.
- Delete the retired `SettingsPage` model and `core/settings_page.html` template.
- Add a check for orphaned `settings.*` action keys in stored page bodies.
- Audit non-Dashboard admin-authored pages for removed action keys before a wider deployment.
- Add an admin-configurable profile field visibility policy if members should control which fields are public.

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
- [ ] A curated email template is added to `core/email_seed.yaml`.
- [ ] The management page lists open conflicts and offers a dismiss action.
- [ ] Tests cover creation, resolution, dismissal, dedupe, opt-out and cooldown.

### Expected file changes

- `neuromancers_network/core/calendar_sync/services.py`
- `neuromancers_network/inbox/models/event_type.py`
- `neuromancers_network/inbox/payloads.py`
- `config/settings/base.py`
- `neuromancers_network/core/email_seed.yaml`
- `neuromancers_network/core/templates/core/calendar_management.html`
- `neuromancers_network/inbox/tests/test_calendar_conflicts.py` (new)

### Notes

If the NOTIF epic lands first, use `channel_preferences`; otherwise use the current `disabled_event_types` opt-out. Do not make conflict alerts transactional.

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

## Backlog (not scheduled in this release)

These are explicitly out of the current local-only scope:

- Per-session revoke from the browser UI. Headless allauth supports it; the server-rendered template does not.
- A management command or Celery task to purge stale `UserSession` rows.
- Including `UserSession` metadata in the member data export.
- Upstream `django-allauth` changes: configurable `USERSESSIONS_URL_PREFIX`, `end_all_sessions` browser flow, per-session browser UI.
- Upstream `wagtail-daisIE` changes: admin-designable sessions page and DaisyUI element overrides for tables/badges.
