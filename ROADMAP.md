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
| SESS-5 | Seed a CMS-editable session page and expose revocation actions | Blocked | SESS-2, SESS-4 |
| SESS-6 | Revoke sessions on account deactivation | Blocked | SESS-3 |
| SESS-7 | Documentation, migration and operational notes | Blocked | SESS-1 to SESS-6 |
| SESS-8 | End-to-end verification and release gate | Blocked | SESS-1 to SESS-7, SESS-9 |
| SESS-9 | Add Data + Security session and blocked-member entry points | Blocked | SESS-5 |

---

## SESS-1 — Install and configure `allauth.usersessions`

**Status:** Done
**Blocked by:** None
**Blocks:** SESS-2, SESS-3

### Task

Install the allauth user-sessions app, enable tracking, and make the session backend explicit.

### Acceptance criteria

- [X] `allauth.usersessions` is present in `ALLAUTH_APPS`.
- [X] `allauth.usersessions.middleware.UserSessionsMiddleware` is installed after `allauth.account.middleware.AccountMiddleware`.
- [X] `USERSESSIONS_TRACK_ACTIVITY = True`.
- [X] `SESSION_ENGINE = "django.contrib.sessions.backends.db"` is explicit.
- [X] `"account"` is present in `WAGTAIL_RESERVED_ROUTES`.
- [X] `"sessions"` is **not** reserved; it remains the public `MeetingIndexPage`.
- [X] `manage.py migrate` applies `usersessions.0001_initial`.
- [X] `manage.py check` passes.
- [X] An authenticated request creates a `UserSession` row.
- [X] A Wagtail admin login creates a `UserSession` row on the next request.
- [X] The public `/sessions/` page is unaffected.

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

**Status:** Done
**Blocked by:** SESS-1
**Blocks:** SESS-4, SESS-5

### Task

Replace the blanket `allauth.urls` include with explicit allauth URLconfs so account routes stay at the root and user-sessions mount at `/account/sessions/` instead of `/sessions/`.

### Acceptance criteria

- [X] `reverse("account_login")` remains `/login/`.
- [X] `reverse("usersessions_list")` is `/account/sessions/`.
- [X] `/sessions/` resolves to the existing `MeetingIndexPage`, not the allauth session list.
- [X] `/account/sessions/` requires authentication.
- [X] A comment documents that MFA/socialaccount URLconfs must be added explicitly if those apps are enabled.
- [X] A regression test asserts the public `/sessions/` page is not shadowed.

### Expected file changes

- `config/urls.py`
- `neuromancers_network/users/tests/test_sessions.py` or `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

Do not include `allauth.urls` wholesale: it auto-mounts `path("sessions/", include("allauth.usersessions.urls"))`. The explicit include is intentional, not accidental duplication.

---

## SESS-3 — Implement true session revocation service

**Status:** Done
**Blocked by:** SESS-1
**Blocks:** SESS-4, SESS-6

### Task

Replace the capped `django_session` scan with services that end both allauth-tracked sessions and untracked DB-backed sessions.

### Acceptance criteria

- [X] `end_sessions_for_user(user, *, request=None) -> int` ends all tracked `UserSession` rows via `allauth.usersessions.adapter.get_adapter().end_sessions(...)`.
- [X] The same service ends untracked DB-backed sessions by decoding `_auth_user_id` and deleting through `SessionStore(key).delete()`.
- [X] The 100-session cap is removed; scanning is batched/streamed with bounded memory.
- [X] Corrupt/undecodable session rows are logged and skipped without breaking revocation.
- [X] If `request` belongs to the target user, the current request is logged out through `allauth.account.internal.flows.logout.logout(request, show_message=False)`.
- [X] If `request` belongs to another user, only the target user's sessions are ended.
- [X] `end_other_sessions(request, user) -> int` excludes the current session key from both tracked and untracked deletion.
- [X] Non-DB session engines are logged and skipped for the untracked fallback.
- [X] The operation is idempotent and returns the number of sessions ended.
- [X] Tests cover tracked sessions, untracked sessions, other users, current logout, current preservation for "other", and repeated calls.

### Expected file changes

- `neuromancers_network/users/sessions.py`
- `neuromancers_network/users/tests/test_sessions.py`

### Notes

`UserSession` is the primary, indexed source. The `django_session` fallback exists for sessions created before installation and for any login path that bypasses allauth; it should be removed only after a separate coverage review.

---

## SESS-4 — Add session endpoints, actions and logout cleanup

**Status:** Done
**Blocked by:** SESS-2, SESS-3
**Blocks:** SESS-5

### Task

Wire the revocation services into HTTP endpoints and clean up `UserSession` rows on logout.

### Acceptance criteria

- [X] `RevokeAllSessionsView` is POST-only, login-required, CSRF-protected and acts only on `request.user`.
- [X] `usersessions_revoke_all` resolves to `/account/sessions/revoke-all/`.
- [X] `account_revoke_sessions` calls `end_sessions_for_user(user, request=request)` and redirects to `/`.
- [X] `account_revoke_other_sessions` calls `end_other_sessions(request, user)` and redirects back.
- [X] `account_logout` uses the allauth logout flow and redirects to `/`.
- [X] A `user_logged_out` receiver deletes the current `UserSession` row by `request.session.session_key`.
- [X] The receiver is connected with a stable `dispatch_uid` and logs DB failures without breaking logout.
- [X] GET on the revoke-all endpoint returns 405.
- [X] Anonymous POST redirects to login.
- [X] CSRF is enforced.
- [X] A double POST is safe/idempotent.

### Expected file changes

- `neuromancers_network/users/views.py` (new)
- `neuromancers_network/users/actions.py`
- `neuromancers_network/users/signals.py`
- `config/urls.py`
- `neuromancers_network/users/tests/test_sessions.py`

### Notes

The current `account_logout` uses bare Django `logout()`; move it to the allauth flow to clear login stages consistently.

---

## SESS-5 — Seed a CMS-editable session page and expose revocation actions

**Status:** Blocked (not started)
**Blocked by:** SESS-2, SESS-4
**Blocks:** SESS-8, SESS-9

### Task

Create the session-management surface as a CMS-editable `StandardPage` backed by a
generic `wagtail_daisIE` Feed over a safe session projection, and expose the two
session-revocation operations as `wagtail_daisIE` actions.

Do not add or maintain `usersession_list.html`. Do not add Dashboard or
Data + Security links/buttons in this story; that is SESS-9.

### Acceptance criteria

- [ ] A read-only `UserSessionCard` unmanaged model maps `usersessions_usersession` and
      exposes only `id`, `user`, `created_at`, `ip`, `last_seen_at` and `user_agent`.
      It does not expose `session_key` or `data`.
- [ ] `my_sessions` is registered in `WAGTAIL_DAISIE_CONTEXT_MODELS`, scoped to
      `request.user` via `neuromancers_network.users.selectors.session_cards`.
- [ ] `session_cards` annotates `is_current` from `request.session.session_key` and
      returns an empty queryset for anonymous requests.
- [ ] `is_current_session` is registered in `WAGTAIL_DAISIE_FEED_CONDITIONS`.
- [ ] The `my-sessions` Feed is seeded with a card design showing Browser, IP address,
      Started, Last seen and a conditional Current badge, using only the safe
      projection fields.
- [ ] A live, authenticated `StandardPage` with slug `sessions-and-devices` and title
      “Sessions & devices” is seeded with a header, introductory text and a
      `FeedBlock` for `my-sessions`.
- [ ] `seed_pages` creates the session Feed and page only when missing; an existing page
      body is not overwritten.
- [ ] `seed_dashboard --force` overwrites the `my-sessions` Feed item design on every
      deploy. Page copy, `FeedBlock` layout overrides and other Feed presentation fields
      remain admin-editable.
- [ ] `account.revoke_other_sessions` is registered with the label
      “Sign out other sessions”; `account.revoke_sessions` is registered with
      “Sign out everywhere”.
- [ ] Both actions remain authenticated, POST-only and CSRF-protected through the
      `wagtail_daisIE` action endpoint.
- [ ] `RevokeAllSessionsView` and the `usersessions_revoke_all` URL are removed;
      revocation is reachable only through the `wagtail_daisIE` actions.
- [ ] The new page is not linked from navigation or the Dashboard in this story.
- [ ] No `usersession_list.html` is added or maintained.
- [ ] Rendered HTML never contains a session key or `UserSession.data`.
- [ ] Tests cover the safe projection, selector ownership/current flag, seeded Feed and
      page, force-overwrite behavior, non-force page-body preservation, both action
      endpoints, and absence of sensitive fields in page HTML.

### Expected file changes

- `neuromancers_network/users/models/session_card.py` (new)
- `neuromancers_network/users/models/__init__.py`
- `neuromancers_network/users/migrations/0016_usersessioncard.py` (generated, state-only)
- `neuromancers_network/users/selectors.py` (new)
- `neuromancers_network/users/conditions.py` (new)
- `neuromancers_network/core/session_feed.py` (new)
- `config/settings/base.py`
- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/tests/test_seed_pages.py`
- `neuromancers_network/users/tests/test_sessions.py`
- `neuromancers_network/users/views.py` (delete)
- `config/urls.py` (remove import and revoke-all route)

### Verification

- Handover: `just manage makemigrations users`
- Handover: `just manage migrate`
- Handover: `just pytest --create-db neuromancers_network/core/tests/test_seed_pages.py neuromancers_network/users/tests/test_sessions.py`

### Notes

- Production bootstrap runs `seed_pages` (non-force) before `seed_dashboard --force`.
  `seed_pages` creates the Feed when missing before seeding the page body;
  `seed_dashboard --force` then reconciles the item design.
- The Feed item design is code-owned so the session field projection stays safe.
  Page-level copy, placement and FeedBlock layout overrides remain editable.
- This story supersedes the SESS-4 direct revoke-all endpoint.
- `usersessions_list` / `/account/sessions/` remains mounted by allauth but is unlinked
  and is no longer the product surface.
- Blocked-members page and Data + Security links are SESS-9.
- SESS-7 documentation and SESS-8 manual smoke tests must use
  `sessions-and-devices` and the SESS-9 entry points instead of `/account/sessions/`.

---

## SESS-9 — Add Data + Security session and blocked-member entry points

**Status:** Blocked (not started)
**Blocked by:** SESS-5
**Blocks:** SESS-8

### Task

Add the “Sign out other sessions” and “Sign out everywhere” action buttons to the
Dashboard Data + Security tab, and link to the seeded `sessions-and-devices` page and a
new blocked-members page.

### Acceptance criteria

- [ ] The Data + Security tab includes action buttons for `account.revoke_other_sessions`
      and `account.revoke_sessions`.
- [ ] The tab links to `sessions-and-devices` using `reverse()` or page reference.
- [ ] A blocked-members page is seeded with the existing `blocked-users` Feed and linked
      from Data + Security.
- [ ] Seed tests assert both links and both action buttons.

### Expected file changes

- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/core/tests/test_seed_pages.py`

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

# Epic: Peer applications, peer status and application audiences

## Locked decisions

- Peer applications store all user-posted answers in `submission` only.
- `is_approved` is one-way and immutable once `True`.
- Approved applications are hidden from submitted application lists and retained for audit.
- `ADDITIONAL_INFORMATION_NEEDED` is a first-class status.
- Additional information is collected through a tracked one-question-at-a-time chain.
- Peer/Verified Peer status is managed directly from `PeerProfile`, not by re-running application approval.
- Dynamic `StandardFormPage` is preferred over `PeerApplicationFormPage` and edit forms.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| PEER-1 | Make `submission` the only application answer store | Blocked | — |
| PEER-2 | Replace application/edit form pages with `StandardFormPage` | Blocked | PEER-1 |
| PEER-3 | Render `submission` accessibly in the CMS | Blocked | PEER-1 |
| PEER-4 | Lock approval and copy immutable audit data | Blocked | PEER-1 |
| PEER-5 | Reject, filter and unreject applications | Blocked | PEER-4 |
| PEER-6 | Manage Peer/Verified Peer status from the Peer list | Blocked | — |
| PEER-7 | Add application audiences and approval acknowledgement | Blocked | PEER-4 |
| PEER-8 | Seed audience-aware application sections and redirects | Blocked | PEER-2, PEER-7 |
| PEER-9 | Seed application copy and fields from `content/*.md` | Blocked | PEER-2, PEER-8 |
| PEER-10 | Peer application verification and release gate | Blocked | PEER-1 to PEER-9 |

---

## PEER-1 — Make `submission` the only application answer store

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** PEER-2, PEER-3, PEER-4, PEER-10

### Task

Remove `reason` and any duplicate answer fields from `PeerApplication`. Add `ADDITIONAL_INFORMATION_NEEDED`. Store ordered schema + answers in `submission`, with migration/backfill from existing `reason`/`submission_record`.

### Acceptance criteria

- [ ] `reason` is removed.
- [ ] `submission` is the only main-form answer store.
- [ ] `ADDITIONAL_INFORMATION_NEEDED` is added.
- [ ] `submission` preserves field order, labels, types and values.
- [ ] Migration/backfill covers existing applications.
- [ ] Context-model exclusions are updated.

---

## PEER-2 — Replace application/edit form pages with `StandardFormPage`

**Status:** Blocked (not started)
**Blocked by:** PEER-1
**Blocks:** PEER-8, PEER-9, PEER-10

### Task

Assess `PeerApplicationFormPage`/`PeerApplicationEditFormPage`. If possible, drop both and use a dynamic `StandardFormPage` that creates/updates `PeerApplication.submission`.

### Acceptance criteria

- [ ] No `PeerApplicationFormPage` or `PeerApplicationEditFormPage` remains.
- [ ] No `edit-application` page is seeded.
- [ ] Exactly one `care-provider-application` page exists.
- [ ] Form fields are admin-authored and dynamic.
- [ ] All user-posted answers are stored only in `submission`.
- [ ] One application per user is enforced.

---

## PEER-3 — Render `submission` accessibly in the CMS

**Status:** Blocked (not started)
**Blocked by:** PEER-1
**Blocks:** PEER-10

### Task

Replace the current submission summary with an accessible renderer for the stored schema and answers.

### Acceptance criteria

- [ ] Admins see labels, order, types and answers.
- [ ] Files are linked.
- [ ] Legacy submissions render gracefully.
- [ ] No raw JSON-only display.

---

## PEER-4 — Lock approval and copy immutable audit data

**Status:** Blocked (not started)
**Blocked by:** PEER-1
**Blocks:** PEER-5, PEER-7, PEER-10

### Task

Make `is_approved` one-way, hide approved applications, and copy `submission`, approver and timestamp to an append-only audit model.

### Acceptance criteria

- [ ] Approved applications cannot be modified.
- [ ] Approved applications do not appear in submitted lists.
- [ ] Audit rows are append-only and read-only.
- [ ] Audit data includes submission, approver and approval time.

---

## PEER-5 — Reject, filter and unreject applications

**Status:** Blocked (not started)
**Blocked by:** PEER-4
**Blocks:** PEER-8, PEER-10

### Task

Support rejection, default hiding of rejected applications, show-only-rejected filtering, and
unrejection to `PENDING` or `ADDITIONAL_INFORMATION_NEEDED`. Add a tracked
one-question-at-a-time clarification chain.

### Acceptance criteria

- [ ] Rejected applications remain visible in the CMS.
- [ ] Rejected applications are hidden by default.
- [ ] A filter shows only rejected applications.
- [ ] Unreject never moves an application to `APPROVED`.
- [ ] Approve remains one-way.
- [ ] `PeerApplicationQuestion` stores question, asked_by, asked_at, answer, answered_at,
      answered_by.
- [ ] Only one unanswered question is open at a time.
- [ ] Admins request additional information through a user-friendly form with one
      standard text question.
- [ ] Applicants see the complete chain and answer with a standard text input.
- [ ] Answering returns the application to `PENDING`.
- [ ] Admin and applicant both see the chain.
- [ ] The clarification chain is included in the approval audit snapshot.

---

## PEER-6 — Manage Peer/Verified Peer status from the Peer list

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** PEER-10

### Task

Add direct Peer and Verified Peer toggles/actions to the Peer list, independent of `PeerApplication`.

### Acceptance criteria

- [ ] Admins can grant/revoke Peer status.
- [ ] Admins can verify/unverify Verified Peer status.
- [ ] Actions do not require an application trigger.
- [ ] Transitions are audited.

---

## PEER-7 — Add application audiences and approval acknowledgement

**Status:** Blocked (not started)
**Blocked by:** PEER-4
**Blocks:** PEER-8, PEER-10

### Task

Add audiences for pending, additional information needed, rejected, no application, and approved-but-unacknowledged applications.

### Acceptance criteria

- [ ] All five audiences exist.
- [ ] Each audience has a queryset for campaigns.
- [ ] Approved-but-unacknowledged uses a durable DB field.
- [ ] Acknowledgement can be marked when the approval notification is read.

---

## PEER-8 — Seed audience-aware application sections and redirects

**Status:** Blocked (not started)
**Blocked by:** PEER-2, PEER-7
**Blocks:** PEER-9, PEER-10

### Task

Seed the application page with audience-gated sections and redirect policy.

### Acceptance criteria

- [ ] Anonymous users redirect to `/login`.
- [ ] Approved peers redirect to the dashboard.
- [ ] Non-peers see no-application, pending, rejected or additional-information sections.
- [ ] The additional-information section shows the question chain and answer form.
- [ ] `Manage Sessions` redirects anonymous users to login and non-peers to the dashboard.

---

## PEER-9 — Seed application copy and fields from `content/*.md`

**Status:** Blocked (not started)
**Blocked by:** PEER-2, PEER-8
**Blocks:** PEER-10

### Task

Seed the application and success pages from the Markdown content files and the supplied field set.

### Acceptance criteria

- [ ] `content/peer-application.md` and its audience variants are used.
- [ ] The supplied copy and field definitions are seeded.
- [ ] Terms/support placeholders remain code constants.
- [ ] No duplicate application form pages are seeded.

---

## PEER-10 — Peer application verification and release gate

**Status:** Blocked (not started)
**Blocked by:** PEER-1 to PEER-9
**Blocks:** Release

### Task

Verify the complete peer application, clarification, approval, rejection, audience and admin-status flow.

### Acceptance criteria

- [ ] Focused tests pass.
- [ ] Migrations apply cleanly.
- [ ] Mypy and ruff pass for changed files.
- [ ] Manual smoke covers application, clarification, approval, rejection, unreject and peer status.

---

# Epic: Support tickets and contact

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| SUP-1 | Add support message thread | Blocked | — |
| SUP-2 | Manage tickets, replies and history through the CMS | Blocked | SUP-1 |
| SUP-3 | Seed member Support pages and Help submenu link | Blocked | SUP-1 |
| SUP-4 | Seed Contact Us page | Blocked | — |
| SUP-5 | Support verification and release gate | Blocked | SUP-1 to SUP-4 |

---

## SUP-1 — Add support message thread

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** SUP-2, SUP-3, SUP-5

### Task

Replace the single `SupportTicket.response` with a `SupportMessage` thread and migrate existing responses.

### Acceptance criteria

- [ ] Tickets have an ordered message history.
- [ ] Existing responses migrate to the first staff message.
- [ ] Thread fields and ordering are tested.

---

## SUP-2 — Manage tickets, replies and history through the CMS

**Status:** Blocked (not started)
**Blocked by:** SUP-1
**Blocks:** SUP-3, SUP-5

### Task

Make tickets fully manageable in the CMS with reply history and email copy.

### Acceptance criteria

- [ ] Admins can view the full thread.
- [ ] Admins can reply with a standard text input.
- [ ] Email copy is sent when notification preferences allow.
- [ ] Status, assignment and resolution remain editable.

---

## SUP-3 — Seed member Support pages and Help submenu link

**Status:** Blocked (not started)
**Blocked by:** SUP-1
**Blocks:** SUP-5

### Task

Seed a Support index and detail page and link them from the Help submenu as `Support`.

### Acceptance criteria

- [ ] Members see only their tickets.
- [ ] Detail pages show the thread and a reply form.
- [ ] Access is restricted to owner and staff.
- [ ] Help submenu contains `Support`.

---

## SUP-4 — Seed Contact Us page

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** SUP-5

### Task

Seed the Contact page from `content/contact-us.md` with the required fields.

### Acceptance criteria

- [ ] Contact page copy is seeded.
- [ ] Fields: name, account email, subject, account type, description.
- [ ] Account type choices are Care Provider and Care Seeker.
- [ ] Submission creates a `SupportTicket`.

---

## SUP-5 — Support verification and release gate

**Status:** Blocked (not started)
**Blocked by:** SUP-1 to SUP-4
**Blocks:** Release

### Task

Verify support ticket creation, admin replies, member replies, email and access control.

### Acceptance criteria

- [ ] Focused tests pass.
- [ ] Access control is verified.
- [ ] Email and preferences are verified.

---

# Epic: Brand, menus, newsletter and legal content

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| BRAND-1 | Rename the site to `Our Care Network` | Blocked | — |
| BRAND-2 | Rewrite navigation and footer | Blocked | BRAND-1 |
| BRAND-3 | Add newsletter subscription suppression and unsubscribe tokens | Blocked | — |
| BRAND-4 | Seed legal pages from `content/*.md` | Blocked | BRAND-5 |
| BRAND-5 | Add the `content/*.md` source layer | Blocked | — |
| BRAND-6 | Brand and content verification and release gate | Blocked | BRAND-1 to BRAND-5 |

---

## BRAND-1 — Rename the site to `Our Care Network`

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** BRAND-2, BRAND-6

### Task

Replace user-facing “NEUROMANCERS Network” with “Our Care Network” while retaining `NEUROMANCERS CIC` in legal copy.

### Acceptance criteria

- [ ] Site record, `WAGTAIL_SITE_NAME`, base template metadata and default email sender/subject use `Our Care Network`.
- [ ] Legal copy keeps `NEUROMANCERS CIC` where it is the legal entity.
- [ ] No user-facing `NEUROMANCERS Network` remains.

---

## BRAND-2 — Rewrite navigation and footer

**Status:** Blocked (not started)
**Blocked by:** BRAND-1
**Blocks:** BRAND-6

### Task

Update labels, links, footer sections and the basket icon.

### Acceptance criteria

- [ ] Navigation: `Explore Network`, `Join the Network`, `My Account`.
- [ ] Help Centre links to `https://help.ourcarenetwork.org`.
- [ ] Contact Us links to the seeded Contact page.
- [ ] Footer has About, Explore and Legal sections with the specified links.
- [ ] `Home` is removed from Explore.
- [ ] A basket icon links authenticated users to the cart page.
- [ ] Newsletter signup remains manual and audience-backed.

---

## BRAND-3 — Add newsletter subscription suppression and unsubscribe tokens

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** BRAND-6

### Task

Hide newsletter signup for subscribed users and add per-email unsubscribe tokens.

### Acceptance criteria

- [ ] Subscribed users do not see the footer signup.
- [ ] Each recipient email has a unique unsubscribe token.
- [ ] Unsubscribe works without login and deactivates matching audience memberships.
- [ ] Token/URL is available to email templates.
- [ ] No `wagtail_daisIE` model change is required for token storage; signed tokens are sufficient.

---

## BRAND-4 — Seed legal pages from `content/*.md`

**Status:** Blocked (not started)
**Blocked by:** BRAND-5
**Blocks:** BRAND-6

### Task

Seed Privacy, Safeguarding and Terms pages from Markdown content files.

### Acceptance criteria

- [ ] `content/privacy-policy.md`, `content/safeguarding.md` and `content/terms.md` are used.
- [ ] Pages are public and linked from footer Legal.
- [ ] No legal copy is hard-coded in Python.

---

## BRAND-5 — Add the `content/*.md` source layer

**Status:** Blocked (not started)
**Blocked by:** None
**Blocks:** BRAND-4, PEER-9, SUP-4

### Task

Define and populate the Markdown content source layer.

### Acceptance criteria

- [ ] `content/README.md` documents front matter and conversion rules.
- [ ] Content files exist for Home, Join the Network, Contact Us, Privacy Policy, Peer Application, pending, additional information needed, rejected, received, Terms and Safeguarding.
- [ ] Home and Join the Network are extracted from the backup dump.
- [ ] Copy and links are preserved; layout/design remains in seed code.
- [ ] No content copy is hard-coded in Python.

---

## BRAND-6 — Brand and content verification and release gate

**Status:** Blocked (not started)
**Blocked by:** BRAND-1 to BRAND-5
**Blocks:** Release

### Task

Verify brand, menus, footer, newsletter and legal content.

### Acceptance criteria

- [ ] Site name and menu/footer labels are verified.
- [ ] Newsletter suppression and unsubscribe are verified.
- [ ] Legal pages render from Markdown.
- [ ] Focused tests pass.

---

# Epic: Cart and unpaid bookings

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| CART-1 | Seed unpaid-bookings feed, cart page and basket icon | Blocked | SEED-5 |
| CART-2 | Add multi-select payment and pay action | Blocked | CART-1 |
| CART-3 | Cart verification and release gate | Blocked | CART-1, CART-2 |

---

## CART-1 — Seed unpaid-bookings feed, cart page and basket icon

**Status:** Blocked (not started)
**Blocked by:** SEED-5
**Blocks:** CART-2, CART-3

### Task

Seed the cart surface using the existing unpaid-bookings feed and action.

### Acceptance criteria

- [ ] `unpaid-bookings` feed is seeded.
- [ ] Authenticated `cart` page exists.
- [ ] Main-menu basket icon is visible only to authenticated users.
- [ ] Feed uses `unpaid_bookings`.

---

## CART-2 — Add multi-select payment and pay action

**Status:** Blocked (not started)
**Blocked by:** CART-1
**Blocks:** CART-3

### Task

Let users select one, many or all visible bookings and pay.

### Acceptance criteria

- [ ] Selection is limited to one provider and currency per checkout.
- [ ] Mixed selections show a clear message and cannot start checkout.
- [ ] `bookings.checkout_many` receives the selected IDs.
- [ ] `All` selects all bookings in the current provider/currency group.

---

## CART-3 — Cart verification and release gate

**Status:** Blocked (not started)
**Blocked by:** CART-1, CART-2
**Blocks:** Release

### Task

Verify cart feed, selection and payment behavior.

### Acceptance criteria

- [ ] Focused tests pass.
- [ ] Multi-provider and multi-currency behavior is verified.

---

# Epic: Email campaigns and template coverage

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| EMAIL-1 | Support one user, many users, one/many audiences and all users | Blocked | NR-1 |
| EMAIL-2 | Seed every auth and notification email template | Blocked | — |
| EMAIL-3 | Email verification and release gate | Blocked | EMAIL-1, EMAIL-2 |

---

## EMAIL-1 — Support one user, many users, one/many audiences and all users

**Status:** Blocked (not started)
**Blocked by:** NR-1
**Blocks:** EMAIL-3

### Task

Extend one-time campaign recipient selection and add CMS sending.

### Acceptance criteria

- [ ] One user, many users, one audience, many audiences and all users are supported.
- [ ] CMS can send a one-off campaign.
- [ ] Sending is idempotent and logged.
- [ ] Many audiences depend on upstream NR-1.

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
| BOOT-3 | Add the JIT CSS adapter and self-contained snapshot renderer | Blocked | BOOT-1, DaisIE JIT upgrade |
| BOOT-4 | Freeze on publish via Celery and add the operator command | Blocked | BOOT-1, BOOT-2, BOOT-3 |
| BOOT-5 | Serve the S3 snapshot from `BootstrapGateMiddleware` with plain-text fallback | Blocked | BOOT-2, BOOT-4 |
| BOOT-6 | Cache bootstrap state in-process | Ready | — |
| BOOT-7 | Add sidecar health, compile concurrency and streaming limits | Blocked | DaisIE JIT upgrade |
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
**Blocked by:** BOOT-1, DaisIE JIT upgrade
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

The exact upgraded DaisIE API is `UNVERIFIED`. If DaisIE exposes a `render_with_css()` helper, make the adapter a thin wrapper. Do not implement the Go WebSocket protocol in this repo.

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
**Blocked by:** DaisIE JIT upgrade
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

# Epic: Platform headroom and dependency reduction

## Locked decisions

- Every item is `REASONED`; no percentage or RSS claim is valid until measured.
- One logical change per story.
- No new dependency for caching; use the existing Redis cache.
- Cache plain strings/dicts, never pickled model instances.
- Cache only global data; no user-specific or full-page caching without a separate design.
- `django-hurricane`, Podman and `django-freeze` are not part of this epic.
- JIT compilation must be cached and concurrency-limited before normal traffic depends on it.
- Remove dependencies/services with no caller in this repository or CI. Do not keep aspirational infrastructure.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| OPT-1 | Record query and RSS baselines | Ready | — |
| OPT-2 | Load localization once per request | Ready | — |
| OPT-3 | Switch sessions to `cached_db` and add Redis timeouts | Ready | — |
| OPT-4 | Cache the ban-enforcement flag | Ready | — |
| OPT-5 | Cache and single-flight JIT CSS compilation | Blocked | DaisIE JIT upgrade, BOOT-7 |
| OPT-6 | Cache base-template theme, favicon and setting chrome | Blocked | OPT-5 |
| OPT-7 | Prefetch meeting/peer relations and cache review stats | Ready | — |
| OPT-8 | Cache analytics, calendar feeds and taxonomy choices | Ready | — |
| OPT-9 | Stream data exports and bulk-write ledgers/notifications | Ready | — |
| OPT-10 | Cap process memory with Gunicorn/Celery/S3 settings | Ready | — |
| OPT-11 | Add indexes only from measured query plans | Ready | OPT-1 |
| OPT-12 | Verify headroom and publish the measurement report | Blocked | OPT-1 to OPT-11 |

---

## OPT-1 — Record query and RSS baselines

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** OPT-11, OPT-12

### Task

Create a repeatable baseline before changing anything.

### Acceptance criteria

- [ ] `docs/platform/performance-baseline.md` records query counts for `/`, a `StandardPage` and `/dashboard/`.
- [ ] It records Gunicorn/Celery RSS at idle and after a representative load.
- [ ] It lists `PERF-SENSITIVE` paths and the exact commands used.
- [ ] No production code is optimized in this story.
- [ ] The baseline is reproducible from the documented handover.

### Expected file changes

- `docs/platform/performance-baseline.md` (new)
- optional focused test helper only

### Verification

- Handover: staging `docker stats --no-stream`, cgroup `memory.peak`, debug-toolbar SQL counts.

---

## OPT-2 — Load localization once per request

**Status:** Ready (not started)
**Blocked by:** None

### Task

Remove the duplicate `get_localization()` Redis read in `LocalizationMiddleware`.

### Acceptance criteria

- [ ] `available_language_choices(data=None)` accepts an already-loaded dict.
- [ ] `LocalizationMiddleware` passes the dict it already loaded.
- [ ] One request performs one localization cache read.
- [ ] Existing callers keep their current behaviour.
- [ ] Tests assert the single fetch and unchanged language selection.

### Expected file changes

- `neuromancers_network/core/i18n.py`
- `neuromancers_network/core/middleware.py`
- `neuromancers_network/core/tests/test_middleware.py`

---

## OPT-3 — Switch sessions to `cached_db` and add Redis timeouts

**Status:** Ready (not started)
**Blocked by:** None

### Task

Reduce DB session reads while preserving the `django_session` rows used by active-session tooling.

### Acceptance criteria

- [ ] `SESSION_ENGINE="django.contrib.sessions.backends.cached_db"`.
- [ ] `SESSION_CACHE_ALIAS="default"`.
- [ ] Redis cache options include connect/socket timeouts.
- [ ] `users/sessions.active_session_keys` and revocation still work against DB rows.
- [ ] A Redis outage degrades to DB reads rather than failing authentication.
- [ ] Tests cover login, session read and revocation.

### Expected file changes

- `config/settings/base.py`
- `config/settings/production.py`
- `neuromancers_network/users/tests/test_sessions.py`

### Notes

Do not use the pure `cache` session backend; it removes the DB rows that session management depends on.

---

## OPT-4 — Cache the ban-enforcement flag

**Status:** Ready (not started)
**Blocked by:** None

### Task

Stop querying `BanSettings` on every request when IP enforcement is disabled.

### Acceptance criteria

- [ ] `BanMiddleware` reads a cached boolean with a 60-second TTL.
- [ ] `BanSettings` save/delete invalidates the cache.
- [ ] Cache failure falls back to the DB.
- [ ] Enforcement-off requests perform no `BanSettings` query once warm.
- [ ] Tests cover off, on and invalidation.

### Expected file changes

- `neuromancers_network/moderation/middleware.py`
- `neuromancers_network/moderation` signal wiring
- `neuromancers_network/moderation/tests/` or `core/tests/test_middleware.py`

---

## OPT-5 — Cache and single-flight JIT CSS compilation

**Status:** Blocked (not started)
**Blocked by:** DaisIE JIT upgrade, BOOT-7

### Task

Ensure JIT compilation happens on cache misses, not on every request.

### Acceptance criteria

- [ ] Cache key includes class set, theme version and DaisIE/renderer version.
- [ ] Compiled CSS is stored in Redis with a long TTL and versioned key.
- [ ] A distributed lock prevents duplicate compiles for the same key.
- [ ] Sidecar saturation returns a bounded error.
- [ ] The freeze task reuses a warm cache entry.
- [ ] Tests cover hit, miss, lock contention and invalidation.

### Expected file changes

- `neuromancers_network/core/css_jit.py`
- Redis cache settings
- `go/tailwind/main.go` integration if not handled by DaisIE

### Notes

If upgraded DaisIE already provides this cache, tune and test it instead of building a second layer.

---

## OPT-6 — Cache base-template theme, favicon and setting chrome

**Status:** Blocked (not started)
**Blocked by:** OPT-5

### Task

Remove repeated global queries from the base template after the JIT migration.

### Acceptance criteria

- [ ] Theme CSS, alternate-theme metadata and favicon output are cached only where JIT does not already provide equivalent caching.
- [ ] Cached values are strings/dicts, not model instances.
- [ ] Theme/favicon/settings save/delete signals invalidate relevant keys.
- [ ] Cache miss falls back to the current computation.
- [ ] Query-budget tests show a reduction without visual changes.

### Expected file changes

- `neuromancers_network/core/context_processors.py`
- `neuromancers_network/templates/base.html`
- `neuromancers_network/core/templatetags/` (new cache tags if still needed)
- `neuromancers_network/core/apps.py`

### Notes

Reassess after DaisIE JIT. Some of this may be obsolete.

---

## OPT-7 — Prefetch meeting/peer relations and cache review stats

**Status:** Ready (not started)
**Blocked by:** None

### Task

Remove likely N+1s on feed and detail pages.

### Acceptance criteria

- [ ] `published_meetings` and `approved_peers` prefetch languages, countries and tags where templates read them.
- [ ] `review_stats` is cached per peer for 60 seconds, or its queries are combined.
- [ ] Query-budget tests cover a meeting feed, a peer feed and a detail page.
- [ ] Hidden/blocked visibility rules are unchanged.

### Expected file changes

- `neuromancers_network/meetings/selectors.py`
- `neuromancers_network/peers/selectors.py`
- `neuromancers_network/core/tests/test_query_budget.py`

---

## OPT-8 — Cache analytics, calendar feeds and taxonomy choices

**Status:** Ready (not started)
**Blocked by:** None

### Task

Reduce repeated aggregate and choice queries.

### Acceptance criteria

- [ ] Platform metrics and chart series are cached per period/metric for 5 minutes.
- [ ] Calendar ICS output is cached per token for 30–60 seconds.
- [ ] Taxonomy choice functions are cached with invalidation or short TTL.
- [ ] Admin changes become visible within the documented TTL.
- [ ] Tests cover cache hits and invalidation.

### Expected file changes

- `neuromancers_network/analytics/metrics.py`
- `neuromancers_network/analytics/blocks.py`
- `neuromancers_network/core/views/calendar.py`
- `neuromancers_network/taxonomy/selectors.py`

---

## OPT-9 — Stream data exports and bulk-write ledgers/notifications

**Status:** Ready (not started)
**Blocked by:** None

### Task

Bound Celery worker memory on large exports and batch writes.

### Acceptance criteria

- [ ] Data export ZIP is written to a temporary file or streamed to S3, not fully held in `BytesIO`.
- [ ] Ledger backfill uses bounded batches.
- [ ] Notification fan-out uses `bulk_create` where idempotency permits.
- [ ] Idempotency and retry behaviour are preserved.
- [ ] Tests cover large export memory bound and duplicate prevention.

### Expected file changes

- `neuromancers_network/moderation/export.py`
- `neuromancers_network/analytics/services.py`
- `neuromancers_network/inbox/signals.py` / tasks

---

## OPT-10 — Cap process memory with Gunicorn/Celery/S3 settings

**Status:** Ready (not started)
**Blocked by:** None

### Task

Add low-risk memory caps without changing application behaviour.

### Acceptance criteria

- [ ] `WEB_CONCURRENCY`/`NUM_THREADS` are chosen from measured vCPU/RSS, not guessed.
- [ ] Gunicorn has `--max-requests` and jitter.
- [ ] Celery worker has `--max-tasks-per-child`.
- [ ] `MALLOC_ARENA_MAX=2` is set for the Django/Celery images.
- [ ] `AWS_S3_MAX_MEMORY_SIZE` is reduced from 100 MB with upload tests.
- [ ] No OOM or failed upload in staging.

### Expected file changes

- `compose/production/django/start`
- `compose/production/django/celery/worker/start`
- `docker-compose.coolify.yml`
- `config/settings/production.py`

---

## OPT-11 — Add indexes only from measured query plans

**Status:** Ready (not started)
**Blocked by:** OPT-1

### Task

Use `EXPLAIN` to justify composite indexes.

### Acceptance criteria

- [ ] `EXPLAIN` evidence is recorded for each proposed index.
- [ ] Candidates include provider room lookups, review aggregates and booking/request lists.
- [ ] Migrations add only indexes that change the plan.
- [ ] Duplicate/redundant indexes are removed.
- [ ] Query-budget tests cover the affected paths.

### Expected file changes

- model `Meta.indexes`
- one or more migrations
- `docs/platform/performance-baseline.md`

---

## OPT-12 — Verify headroom and publish the measurement report

**Status:** Blocked (not started)
**Blocked by:** OPT-1 to OPT-11
**Blocks:** Release

### Task

Compare the baseline with the actual results and reject regressions.

### Acceptance criteria

- [ ] Query counts, p95 and RSS are recorded before/after.
- [ ] Any cache with negligible benefit is removed.
- [ ] No claim is made without a command result.
- [ ] Remaining candidates are moved to a backlog with reasons.
- [ ] Rollback notes exist for each configuration change.

### Expected file changes

- `docs/platform/performance-baseline.md`
- release notes

---

# Epic: Build context, dependency and image hygiene

## Locked decisions

- CI builds only what is deployed: `django`, `postgres`, `go`.
- The legacy production compose ingress is retired; Coolify owns production ingress.
- Any service or dependency with no caller in this repo/CI is removed.
- Build context and final images contain runtime files only.
- Layer count is a review criterion; target ≤10 layers in the Django run stage.
- Prefer Red Hat hardened images (`registry.access.redhat.com/hi/*`) where the runtime and Python wheels work; otherwise pin the official image by digest and document the exception.
- No floating `:latest`, `:dev` or `:stable` tags in production.
- Runtime containers run non-root, with dropped capabilities and `no-new-privileges` where compatible.
- CI publishes SBOM/provenance and verifies the image it deploys.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| BLD-1 | Retire legacy production compose and unused services | Ready | — |
| BLD-2 | Remove unused Python dependencies and apps | Ready | — |
| BLD-3 | Exclude non-runtime files from build context and image | Ready | — |
| BLD-4 | Optimise Dockerfile layers and runtime contents | Ready | BLD-3 |
| BLD-5 | Adopt hardened/pinned base images where possible | Blocked | BLD-4 |
| BLD-6 | Harden runtime containers | Blocked | BLD-4, BLD-5 |
| BLD-7 | Add supply-chain attestations and build verification | Blocked | BLD-1 to BLD-6 |

---

## BLD-1 — Retire legacy production compose and unused services

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** BLD-5, BLD-6, BLD-7

### Task

Make the deploy/build surface match what Coolify actually runs.

### Acceptance criteria

- [ ] `docker-bake.hcl` defines `django`, `postgres` and `go` targets for CI.
- [ ] CI uses `files: docker-bake.hcl`; image tags/targets are unchanged.
- [ ] Legacy `docker-compose.production.yml` services `traefik`, `flower` and `awscli` are removed.
- [ ] `production_traefik` volume and port `5555` are removed.
- [ ] `compose/production/traefik/`, `compose/production/aws/` and unused postgres maintenance scripts are deleted if no caller remains.
- [ ] `docker-compose.ci.yml` is deleted if unused.
- [ ] `flower` production service, start script and production dependency are removed or moved to dev.
- [ ] `.github/dependabot.yml` no longer watches deleted directories.
- [ ] Backups still work via the host AWS CLI and `infra/scripts/backup.sh`.
- [ ] Docs no longer reference `/flower` or the legacy Traefik image.

### Expected file changes

- `docker-bake.hcl` (new)
- `docker-compose.production.yml` (delete or reduce to build-only)
- `docker-compose.ci.yml`
- `compose/production/traefik/`
- `compose/production/aws/`
- `compose/production/postgres/maintenance/`
- `.github/workflows/ci.yml`
- `.github/dependabot.yml`
- `docs/infra/secure-domain-plan.md`

### Verification

- Handover: `docker buildx bake -f docker-bake.hcl django postgres go --print`.
- Handover: CI docker job succeeds and pushes the same tags.
- Handover: backup workflow still completes.

---

## BLD-2 — Remove unused Python dependencies and apps

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** BLD-7

### Task

Remove dependencies that do not participate in runtime, tests or CI.

### Acceptance criteria

- [ ] `rg` evidence is recorded for each removal.
- [ ] `django-cors-headers` is removed if no CORS origins are configured or required.
- [ ] `django-filter` is removed if no direct caller exists.
- [ ] `django-model-utils` is removed if no caller exists.
- [ ] `python-slugify` is removed if only Django’s `slugify` is used.
- [ ] `django-smart-ratelimit` is removed or replaced by a local `client_ip` helper if its middleware is not enabled.
- [ ] `flower` is dev-only or removed.
- [ ] `django-auditlog` is audited; remove only if no tables/data are required, otherwise document why it stays.
- [ ] `faker` stays if staging demo-data generation is required.
- [ ] Removed apps are removed from `INSTALLED_APPS`/`MIDDLEWARE`.
- [ ] `uv lock` is regenerated by the tool, never edited by hand.
- [ ] Tests, `manage.py check` and image build pass.

### Expected file changes

- `pyproject.toml`
- `uv.lock`
- `config/settings/base.py`
- `neuromancers_network/core/audit.py` if smart-ratelimit is replaced
- `docs/platform/configuration.md`

### Notes

Removing `django-auditlog` may drop audit tables. Treat that as a data-loss decision, not a cleanup.

---

## BLD-3 — Exclude non-runtime files from build context and image

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** BLD-4

### Task

Stop shipping repository tooling, docs, tests and local-only files.

### Acceptance criteria

- [ ] `.dockerignore` excludes `infra/`, `.claude/`, `.continue/`, `.qwen/`, `.windsurf/`, `.vscode/`, `package.json`, `package-lock.json`, `docker-compose*.yml`, `justfile`, `.env.example`, `.pre-commit-config.yaml`, `.readthedocs.yml`, `.actrc`.
- [ ] `docs/`, `tests/`, `go/`, `node_modules/`, `staticfiles/` remain excluded.
- [ ] Build-stage cleanup removes any remaining non-runtime files before the final copy.
- [ ] `/app` contains no `infra/`, `tests/`, `docs/`, `go/`, `node_modules/` or package tooling.
- [ ] Docker build context size is recorded before/after.
- [ ] Runtime scripts under `compose/` are copied explicitly; the rest of `compose/` is not in the image.

### Expected file changes

- `.dockerignore`
- `compose/production/django/Dockerfile`
- `compose/local/django/Dockerfile`
- docs with context-size evidence

### Verification

- Handover: `docker build` and `docker run --rm <image> find /app -maxdepth 2`.
- Handover: record build-context size.

---

## BLD-4 — Optimise Dockerfile layers and runtime contents

**Status:** Ready (not started)
**Blocked by:** BLD-3
**Blocks:** BLD-5, BLD-6

### Task

Reduce rebuild surface and run-stage layers without changing behaviour.

### Acceptance criteria

- [ ] All `COPY + sed + chmod` script pairs are replaced by `COPY --chmod=0755` or a single normalisation step.
- [ ] `.gitattributes` enforces LF for container scripts.
- [ ] User creation, log/state directories and ownership are combined into one layer.
- [ ] `compilemessages` runs in the build stage; `gettext` is not in the runtime image.
- [ ] Runtime uses `libpq5`, not `libpq-dev`.
- [ ] `wait-for-it` is removed if the entrypoint can use a bounded shell wait.
- [ ] `collectstatic` moves to the build stage where feasible; runtime does not write `/app/staticfiles`.
- [ ] Redundant `RUN chown` after `COPY --chown` is removed.
- [ ] Django run stage has ≤10 layers, verified with `docker history`.
- [ ] Image size and build time are recorded before/after.
- [ ] `manage.py check`, focused tests and a container smoke test pass.

### Expected file changes

- `compose/production/django/Dockerfile`
- `compose/local/django/Dockerfile`
- `compose/local/docs/Dockerfile` where applicable
- `.gitattributes`
- `compose/production/django/start`
- `compose/production/django/entrypoint`

### Verification

- Handover: `docker history --no-trunc <image>`.
- Handover: `docker run --rm <image> python manage.py check`.
- Handover: staging deploy.

---

## BLD-5 — Adopt hardened/pinned base images where possible

**Status:** Blocked (not started)
**Blocked by:** BLD-4
**Blocks:** BLD-6, BLD-7

### Task

Extend the Red Hat hardened-image approach beyond the Go sidecar without breaking Python 3.14 or native wheels.

### Acceptance criteria

- [ ] Go continues to use `registry.access.redhat.com/hi/*` and is pinned by digest.
- [ ] `hi/python` or a UBI minimal Python 3.14 equivalent is evaluated for Django.
- [ ] If compatible, Django runtime switches; if not, the Debian slim image is pinned by digest and the reason is documented.
- [ ] Postgres and Redis are evaluated for `hi/*` equivalents; otherwise official images are digest-pinned.
- [ ] `tsdproxy:dev`, `gatus:stable` and `redis:8.8` are replaced with pinned release digests.
- [ ] No production image uses a floating tag.
- [ ] Native wheels (`psycopg[c]`, Pillow, argon2) and `uv` installs are verified.
- [ ] Container smoke tests pass on amd64 and arm64 where applicable.

### Expected file changes

- all Dockerfiles
- `docker-compose.coolify.yml`
- `docker-compose.production.yml`/bake file
- `.github/dependabot.yml`
- `docs/infra/deployment-pipeline.md`

### Notes

Red Hat hardened image availability/licensing and Python 3.14 support are `UNVERIFIED`; the story is complete only with an explicit compatibility result and a documented fallback.

---

## BLD-6 — Harden runtime containers

**Status:** Blocked (not started)
**Blocked by:** BLD-4, BLD-5

### Task

Apply least privilege to the Django, Celery and Go containers.

### Acceptance criteria

- [ ] Django/Celery run as the existing non-root `django` user.
- [ ] Go runs as `USER 1001`.
- [ ] `cap_drop: ["ALL"]` where compatible.
- [ ] `security_opt: ["no-new-privileges:true"]`.
- [ ] `read_only: true` where compatible, with explicit writable `tmpfs`/volumes for `/tmp`, logs and bootstrap state.
- [ ] No secrets are baked into images or compose defaults.
- [ ] Postgres/Redis exceptions are documented if they cannot be read-only.
- [ ] Healthchecks still work.
- [ ] Staging smoke tests and a deploy/rollback pass.

### Expected file changes

- `docker-compose.coolify.yml`
- `docker-compose.production.yml`/bake file
- `compose/production/django/Dockerfile`
- `compose/production/go/Dockerfile`
- docs

---

## BLD-7 — Add supply-chain attestations and build verification

**Status:** Blocked (not started)
**Blocked by:** BLD-1 to BLD-6
**Blocks:** Release

### Task

Make image contents and provenance verifiable before deploy.

### Acceptance criteria

- [ ] CI bake publishes SBOM and provenance attestations.
- [ ] Images are pinned by digest in deploy verification.
- [ ] A vulnerability scan runs on `django`, `postgres` and `go`.
- [ ] The CI build reports image size, layer count and build time.
- [ ] Deploy verifies the expected digest/SHA, not only the tag.
- [ ] Removed services are absent from bake targets.
- [ ] Docs record how to reproduce and verify the build.
- [ ] Release gate fails on missing SBOM or provenance.

### Expected file changes

- `.github/workflows/ci.yml`
- `.github/workflows/deploy.yml`
- `docker-bake.hcl`
- `docs/infra/deployment-pipeline.md`

---

## Backlog (not scheduled in this release)

These are explicitly out of the current local-only scope:

- Per-session revoke from the browser UI. Headless allauth supports it; the server-rendered template does not.
- A management command or Celery task to purge stale `UserSession` rows.
- Including `UserSession` metadata in the member data export.
- Upstream `django-allauth` changes: configurable `USERSESSIONS_URL_PREFIX`, `end_all_sessions` browser flow, per-session browser UI.
- Upstream `wagtail-daisIE` changes: admin-designable sessions page and DaisyUI element overrides for tables/badges.

---

# Epic: Content seed rewrite, destructive content reset and UI/UX standards

## Locked decisions

- Wagtail/DaisIE content is reset to a known, code-owned state: pages, form pages/fields/submissions, feeds, menus, themes, help, email templates, allauth overrides, auth-page overrides, error pages and reusable blocks.
- Users, profiles, meetings, bookings, refunds, reviews, payments, notifications, calendar tokens, settings and media are **not** reset.
- `Care Providers` is the first feed seeded after resetting the feed identity sequence, so it receives `id = 1`.
- Feeds gain an explicit `title` upstream. `title` is Title Case; `name` is its slugified stable key.
- The home page is the only exception to the column layout: the marquee sits outside the centred column.
- All other page bodies are one `ColumnBlock` with `w-full`, `max-w-7xl`, `ml-auto`, `mr-auto`, `p-4`.
- Seeded content uses the theme’s default background and foreground. No page-level or block-level colour overrides are seeded unless explicitly listed.
- Retired pages: `meetings`, `diary`, `explore` and `edit-profile`.
- Keep the marketing `join-the-network` page. Restore the application form as `care-provider-application`.
- Keep only the `sessions` meeting index.
- Keep both `neuromancers` and `Other Mode` themes.
- Seed the new Care Provider Application copy and fields from this roadmap; do not reuse the dead form page’s fields.
- Populate the missing booking form.
- Terms URL and application support email are code constants with explicit TODO comments.
- Coordinate with PROF-8 (remove `edit-profile`), NOTIF-4/NOTIF-6 (notifications feed/page/menu) and CAL-11 (calendar seed content). This epic must not reintroduce retired UI.

## Coordination notes

- This epic is destructive. Take a database snapshot before running `reset_content --yes` in any shared environment.
- `reset_content` must not use `TRUNCATE ... CASCADE`; use ORM deletion plus explicit sequence reset for feeds.
- Allauth page overrides are treated as DaisIE content: wiped and reseeded from the imported staging snapshot.
- The application form content includes placeholders for `CARE_PROVIDER_TERMS_URL` and `PEER_APPLICATION_SUPPORT_EMAIL`; changing them later must not require editing multiple seed modules.
- `seed_pages --force` and `seed_dashboard --force` remain valid deployment commands during the transition, but both delegate to the shared seed package.
- The epic must not change the external contract of `/sessions/` or any account URLs.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| SEED-1 | Add `Feed.title` upstream and bump the dependency | Ready | — |
| SEED-2 | Introduce the shared seed package and content-column helpers | Ready | — |
| SEED-3 | Add the destructive `reset_content` command | Blocked | SEED-2 |
| SEED-4 | Seed both DaisyUI themes | Blocked | SEED-2 |
| SEED-5 | Rewrite feed definitions with title/name and fixed IDs | Blocked | SEED-1, SEED-2 |
| SEED-6 | Rewrite the page tree and retire legacy pages | Blocked | SEED-2, SEED-5 |
| SEED-7 | Seed the Care Provider Application and success page | Blocked | SEED-6 |
| SEED-8 | Seed the missing booking form | Blocked | SEED-6 |
| SEED-9 | Seed the home page and menu changes | Blocked | SEED-6 |
| SEED-10 | Apply the column layout and default-colour standards | Blocked | SEED-2, SEED-6 |
| SEED-11 | Seed help, email, auth-page overrides and error pages | Blocked | SEED-3, SEED-4 |
| SEED-12 | Documentation and operational notes | Blocked | SEED-1 to SEED-11 |
| SEED-13 | End-to-end verification and release gate | Blocked | SEED-1 to SEED-12 |

---

## SEED-1 — Add `Feed.title` upstream and bump the dependency

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** SEED-5, SEED-13

### Task

As a maintainer, I want feeds to have a human-readable title separate from their stable slug key so that seeded feed names are not kebab-case in the UI.

### Acceptance criteria

- [ ] `wagtail_daisIE.feeds.models.Feed` has a `title` field.
- [ ] `name` remains the unique stable key and is slugified.
- [ ] `Feed.__str__` returns `title or name`.
- [ ] The Wagtail admin feed list and chooser display `title`.
- [ ] A data migration backfills `title` from `name` using `kebab_to_sentence`.
- [ ] Admin validation prevents duplicate titles where it would be ambiguous.
- [ ] Upstream tests cover title/name distinction, `__str__`, admin display and backfill.
- [ ] The project dependency pin and `uv.lock` are updated via the normal dependency handover.
- [ ] `manage.py check` and `makemigrations --check` pass after the bump.

### Expected file changes

- `/Users/giraffe/daisie/wagtail_daisIE/feeds/models.py`
- `/Users/giraffe/daisie/wagtail_daisIE/feeds/migrations/`
- `/Users/giraffe/daisie/tests/`
- `pyproject.toml`
- `uv.lock` (generated)

### Notes

This is an upstream prerequisite. Do not add a project-local migration against a third-party table.

---

## SEED-2 — Introduce the shared seed package and content-column helpers

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** SEED-3, SEED-4, SEED-5, SEED-6, SEED-10

### Task

As a maintainer, I want one seed package and one content-column helper so that every seeder uses the same block, layout and link conventions.

### Acceptance criteria

- [ ] New `neuromancers_network/core/seed/` package exists with `blocks.py`, `feeds.py`, `pages.py`, `forms.py`, `menus.py`, `themes.py`, `auth_pages.py`, `errors.py` and `content.py`.
- [ ] `blocks.py` exposes `stream_data()`, `block()`, `link_destination()` and `content_column()`.
- [ ] `content_column()` emits `w-full`, `max-w-7xl`, `ml-auto`, `mr-auto` and `p-4`.
- [ ] `link_destination(url)` returns `link_dynamic` for strings containing `{{ ... }}`, otherwise `link_url`.
- [ ] A `default_design()` helper returns an empty design value and is the default for seeded text, cards and containers.
- [ ] The package contains no Django model imports at module import time where a circular import is possible.
- [ ] Existing `seed_pages` and `seed_dashboard` helpers are migrated to the shared builders without changing their command names.
- [ ] Tests cover column values, dynamic-vs-static links and empty default designs.

### Expected file changes

- `neuromancers_network/core/seed/` (new package)
- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/tests/test_seed_blocks.py` (new)

### Notes

This story creates primitives only. Do not change the live page tree or feed content yet.

---

## SEED-3 — Add the destructive `reset_content` command

**Status:** Blocked (not started)
**Blocked by:** SEED-2
**Blocks:** SEED-11, SEED-13

### Task

As an operator, I want a single auditable command that wipes and reseeds all Wagtail/DaisIE content so that a fresh deployment can be reproduced exactly.

### Acceptance criteria

- [ ] `python manage.py reset_content --dry-run` reports counts and changes nothing.
- [ ] `python manage.py reset_content --yes` is required for a real run.
- [ ] The command deletes all descendants of the live `HomePage` and keeps root + home.
- [ ] The command deletes all feeds, menus, themes, help rows, email templates, allauth overrides, auth-page overrides, error pages and reusable blocks.
- [ ] Form pages, form fields and form submissions are removed through page deletion; orphan submissions are also removed.
- [ ] Users, meetings, bookings, payments, notifications, calendar tokens, settings and media are untouched.
- [ ] Peer applications, clarification threads, approval audits, support tickets and support messages are also untouched.
- [ ] The feed identity sequence is reset after feed deletion.
- [ ] Reseeding order is: themes → feeds → pages/forms → menus → help → email → error pages.
- [ ] `Care Providers` is seeded first after the sequence reset.
- [ ] The whole wipe-and-seed operation is atomic.
- [ ] `ReferenceIndex.rebuild()` and the search index rebuild run after seeding.
- [ ] `validate_detail_pages(records=True)` runs last.
- [ ] A failure rolls back the reset rather than leaving partial content.
- [ ] Tab completion/dry-run output includes the models and counts being removed.

### Expected file changes

- `neuromancers_network/core/management/commands/reset_content.py` (new)
- `neuromancers_network/core/seed/content.py`
- `neuromancers_network/core/tests/test_reset_content.py` (new)

### Notes

Use `connection.ops.sequence_reset_sql(no_style(), [Feed])`, not a raw `TRUNCATE ... CASCADE`. The destructive test must assert that non-content tables are unchanged.

---

## SEED-4 — Seed both DaisyUI themes

**Status:** Blocked (not started)
**Blocked by:** SEED-2
**Blocks:** SEED-11, SEED-13

### Task

As a maintainer, I want both current themes to exist after a reset so that page and email rendering does not fall back to a missing theme.

### Acceptance criteria

- [ ] `neuromancers` is seeded as the default light theme.
- [ ] `Other Mode` is seeded as a dark theme.
- [ ] Both themes recreate their colours, backgrounds, effects, radii and sizes from the imported snapshot.
- [ ] `neuromancers` recreates the Handjet and Atkinson Hyperlegible font CDN entries and roles.
- [ ] Theme seeding is idempotent and uses `update_or_create` by theme name.
- [ ] No page or email is seeded before the default theme exists.
- [ ] `seed_theme` is available as a standalone command.
- [ ] Tests assert both themes and their required child rows exist.

### Expected file changes

- `neuromancers_network/core/seed/themes.py` (new)
- `neuromancers_network/core/management/commands/seed_theme.py` (new)
- `neuromancers_network/core/tests/test_seed_themes.py` (new)

### Notes

Keep the snapshot’s `Other Mode` preferences unless a separate design decision changes them. Do not run this after page/email seeding.

---

## SEED-5 — Rewrite feed definitions with title/name and fixed IDs

**Status:** Blocked (not started)
**Blocked by:** SEED-1, SEED-2
**Blocks:** SEED-6, SEED-13

### Task

As a member, I want one coherent, human-readable set of feeds so that listings share a single Care Providers source and never show kebab-case labels.

### Acceptance criteria

- [ ] Feed specs are defined once in `core/seed/feeds.py`; `seed_pages` and `seed_dashboard` no longer duplicate feed lists.
- [ ] Every feed has an explicit Title Case `title` and a slugified `name`.
- [ ] The following feeds exist:
  - Care Providers / `care-providers`
  - Sessions / `sessions`
  - My Bookings / `my-bookings`
  - Host Bookings / `host-bookings`
  - My Refunds / `my-refunds`
  - My Reviews / `my-reviews`
  - Provider Reviews / `provider-reviews`
  - Bookmarked Care Providers / `bookmarked-care-providers`
  - Bookmarked Meetings / `bookmarked-meetings`
  - Notifications / `notifications`
  - Host Meetings / `host-meetings`
  - Host Requests / `host-requests`
  - Host Refunds / `host-refunds`
  - Blocked Members / `blocked-members`
- [ ] `Published Meetings`, `bookings-upcoming`, `reviews-published`, `notifications-user`, old `host_*` feeds and `payment-history` are not seeded.
- [ ] `unpaid-bookings` is seeded by CART-1.
- [ ] A support feed is seeded by SUP-3 if the support index uses one.
- [ ] `Care Providers` is created first and has `pk == 1` after reset.
- [ ] The Care Providers card uses profile picture, `display_title`, username, truncated bio, tags, languages, countries and a dynamic profile link.
- [ ] All `{{ ... }}` destinations use `link_dynamic`.
- [ ] Listing feeds use grid cards with images and `max_lines` truncation.
- [ ] Account and notification feeds use list layouts.
- [ ] Tests assert title/name mapping, `pk == 1`, no kebab titles and no `link_url` values containing `{{ ... }}`.

### Expected file changes

- `neuromancers_network/core/seed/feeds.py` (new)
- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/core/management/commands/seed_dashboard.py`
- `neuromancers_network/core/tests/test_seed_feeds.py` (new)

### Notes

Coordinate with NOTIF-4: the `notifications` feed is shared. Do not seed duplicate `notifications-user` and `notifications` feeds.

---

## SEED-6 — Rewrite the page tree and retire legacy pages

**Status:** Blocked (not started)
**Blocked by:** SEED-2, SEED-5
**Blocks:** SEED-7, SEED-8, SEED-9, SEED-10, SEED-13

### Task

As a maintainer, I want one code-owned page tree so that a reset produces the agreed structure without dead or duplicate pages.

### Acceptance criteria

- [ ] `seed_pages` ensures `SearchPage`, `ProfileIndexPage`, `DashboardPage`, meeting/peer/review/tag indexes and all generated index pages.
- [ ] The following pages exist with the stated slugs:
  - `home`
  - `search`
  - `u`
  - `dashboard`
  - `sessions`
  - `care-providers`
  - `reviews`
  - `tags`
  - `join-the-network`
  - `care-provider-application`
  - `care-provider-application-received`
  - `cart`
  - `privacy`
  - `safeguarding`
  - `terms`
  - `support`
  - `create-session`
  - `edit-session`
  - `booking`
  - `request-refund`
  - `write-review`
  - `contact`
- [ ] `join-the-network` remains a `StandardPage` containing the snapshot’s marketing content and a CTA to `care-provider-application`.
- [ ] `meetings`, `diary`, `explore` and `edit-profile` are not seeded.
- [ ] `SettingsPage` is not seeded.
- [ ] Every page is published and assigned the `neuromancers` theme.
- [ ] Detail templates and generated detail pages reconcile from existing records.
- [ ] Page bodies reference feeds by object, not raw IDs.
- [ ] Tests assert the exact seeded slugs, page types, live state and absence of retired slugs.

### Expected file changes

- `neuromancers_network/core/seed/pages.py` (new)
- `neuromancers_network/core/management/commands/seed_pages.py`
- `neuromancers_network/core/tests/test_seed_pages.py`
- `neuromancers_network/core/tests/test_reset_content.py`

### Notes

Coordinate with PROF-8: even before PROF is merged, this epic must not seed `edit-profile` or the grouped profile/privacy UI.

---

## SEED-7 — Seed the dynamic Care Provider Application page

**Status:** Blocked (not started)
**Blocked by:** SEED-6
**Blocks:** SEED-13

### Task

As a prospective care provider, I want the application page and confirmation page seeded
from the copy and field definitions in `content/peer-application.md` and its audience
variants, using the generic dynamic form architecture.

### Acceptance criteria

- [ ] `care-provider-application` is a live `StandardFormPage` (or equivalent generic
      dynamic form page), not `PeerApplicationFormPage`.
- [ ] No `edit-application` page is seeded.
- [ ] The page body is a content column containing the supplied introduction, “Your
      Details” and “Your Application” sections.
- [ ] The introduction uses `PEER_APPLICATION_SUPPORT_EMAIL`.
- [ ] The terms notice links to `CARE_PROVIDER_TERMS_URL`.
- [ ] Both constants have explicit TODO comments and appear in one seed module.
- [ ] The form is dynamic: admins may add or remove any set of fields.
- [ ] All user-posted answers are stored only in `PeerApplication.submission`.
- [ ] `reason` is not used or seeded.
- [ ] `neu_values` is not mapped to `reason`.
- [ ] `experience_files` uses the configured attachments upload handler and is optional.
- [ ] `care-provider-application-received` exists with the supplied thank-you copy.
- [ ] The application form redirects to `care-provider-application-received` after success.
- [ ] The application fields are placed inside the application column without duplicating
      below the form.
- [ ] Tests cover page type, live state, seeded copy, field order, choices, required flags,
      placeholders and success redirect.

### Expected file changes

- `neuromancers_network/core/seed/forms.py`
- `neuromancers_network/core/seed/pages.py`
- `neuromancers_network/core/forms_pages.py`
- `neuromancers_network/content/peer-application.md` (new)
- `neuromancers_network/content/peer-application-pending.md` (new)
- `neuromancers_network/content/peer-application-additional-information-needed.md` (new)
- `neuromancers_network/content/peer-application-rejected.md` (new)
- `neuromancers_network/content/peer-application-received.md` (new)
- `neuromancers_network/peers/tests/test_application_form.py`
- `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

This story is superseded by PEER-2, PEER-8 and PEER-9 for model and admin behavior.
Keep it only as the seed-content story for the application page and success page.
`content/peer-application.md` carries the form copy and field definitions; the seed
reads them rather than hard-coding the copy.

---


## SEED-8 — Seed the missing booking form

**Status:** Blocked (not started)
**Blocked by:** SEED-6
**Blocks:** SEED-13

### Task

As a care seeker, I want a working booking form so that I can request a session with a care provider.

### Acceptance criteria

- [ ] `booking` is a live `BookingFormPage`.
- [ ] The page body is a content column with a terms display using `{{ meeting.terms }}`.
- [ ] The following fields exist in order:
  - `meeting` / “Meeting” / singleline / required
  - `requested_start_time` / “Preferred start” / datetime / required
  - `requested_duration_minutes` / “Duration (minutes)” / number / optional
  - `access_needs` / “Access needs” / multiline / optional
  - `agree_to_terms` / “I agree to the meeting terms” / checkbox / required
- [ ] No editable `peer_terms` field is seeded.
- [ ] The meeting detail template links to the booking page.
- [ ] The form uses the standard column/form width.
- [ ] Tests assert the page type, live state, field order/types and terms fallback behaviour.

### Expected file changes

- `neuromancers_network/core/seed/forms.py`
- `neuromancers_network/core/seed/pages.py`
- `neuromancers_network/core/detail_template_seed.py`
- `neuromancers_network/meetings/tests/test_booking_form.py`

### Notes

Do not reuse `test-booking-form`. Its page is dead and has no fields.

---

## SEED-9 — Seed the home page and menu changes

**Status:** Blocked (not started)
**Blocked by:** SEED-6
**Blocks:** SEED-13

### Task

As a visitor, I want the agreed home page and menu labels so that navigation matches the current product language.

### Acceptance criteria

- [ ] The home marquee text is exactly “THIS IS NOT A DIRECTORY”.
- [ ] The marquee is the first home body block and is outside the content column.
- [ ] Every remaining home block is inside one content column.
- [ ] “Your all-in-one stop…and accessible support.” has `design.typography.text_align = "text-center"`.
- [ ] No home block or page background overrides the theme’s default background/foreground.
- [ ] Navigation label “Become A Care Provider” becomes “Join the Network”.
- [ ] Navigation label “Your Account” becomes “My Account”.
- [ ] Footer label “Your Account” becomes “My Account”.
- [ ] “Join the Network” points to `join-the-network`.
- [ ] “My Account” points to `dashboard` with `authenticated` audience.
- [ ] No menu item points to `meetings`, `diary`, `explore` or `edit-profile`.
- [ ] Tests assert the exact marquee, label text, destinations and audiences.

### Expected file changes

- `neuromancers_network/core/seed/pages.py`
- `neuromancers_network/core/seed/menus.py`
- `neuromancers_network/core/tests/test_seed_pages.py`
- `neuromancers_network/core/tests/test_seed_menus.py`

### Notes

The marketing page remains the destination for “Join the Network”; the application form is reached through its CTA.

---

## SEED-10 — Apply the column layout and default-colour standards

**Status:** Blocked (not started)
**Blocked by:** SEED-2, SEED-6
**Blocks:** SEED-13

### Task

As a visitor, I want every page to have a consistent readable layout and theme defaults so that no content is off-screen, unbounded or invisible.

### Acceptance criteria

- [ ] Every seeded page body is exactly one `ColumnBlock`.
- [ ] The column is `w-full max-w-7xl ml-auto mr-auto p-4`.
- [ ] Home is the only page with a top-level marquee before the column.
- [ ] Index pages, detail templates, dashboard and form page editorial content use the same column.
- [ ] No seeded block has a non-empty `design.background` or `design.typography.text_color` unless explicitly allowed.
- [ ] The home page has no `page_background` override.
- [ ] The home card with the former gradient/text-colour conflict uses default background and foreground.
- [ ] `ProjectDaisieFormPage.get_placed_field_names()` recurses into `column` blocks for `form_field` and `form_field_wrapper`.
- [ ] Duplicate detection uses the same recursive field list.
- [ ] Nested form fields render once inside the column and are not repeated below the form.
- [ ] Feed cards use images where available and `max_lines` truncation.
- [ ] Tests walk every seeded page and block design and fail on unintended colour/background overrides.
- [ ] Tests cover nested form-field placement and duplicate detection.

### Expected file changes

- `neuromancers_network/core/seed/blocks.py`
- `neuromancers_network/core/seed/pages.py`
- `neuromancers_network/core/seed/forms.py`
- `neuromancers_network/core/forms_pages.py`
- `neuromancers_network/core/tests/test_seed_layout.py` (new)
- `neuromancers_network/core/tests/test_seed_pages.py`

### Notes

The form page template currently renders unplaced fields after `page.body`; the recursive placement change is required before form fields can live inside the column.

---

## SEED-11 — Seed help, email, auth-page overrides and error pages

**Status:** Blocked (not started)
**Blocked by:** SEED-3, SEED-4
**Blocks:** SEED-13

### Task

As an operator, I want all remaining DaisIE content regenerated after a reset so that the site is fully usable without manual content entry.

### Acceptance criteria

- [ ] `reset_content` deletes and reseeds help content: 5 categories, 68 articles and 51 glossary terms.
- [ ] `seed_email_templates --force` runs after the default theme exists.
- [ ] Email template counts are owned by EMAIL-2; SEED-11 seeds help content, allauth page overrides, auth-page overrides and error pages.
- [ ] `AllauthPageOverride` rows are recreated from the snapshot-backed seed module.
- [ ] Six DaisIE error pages are recreated.
- [ ] Reusable blocks are explicitly empty.
- [ ] Tests assert the counts and the theme/email FK relationships.

### Expected file changes

- `neuromancers_network/core/seed/auth_pages.py`
- `neuromancers_network/core/seed/errors.py`
- `neuromancers_network/core/seed/content.py`
- `neuromancers_network/core/management/commands/reset_content.py`
- `neuromancers_network/core/tests/test_seed_content.py`

### Notes

If the agreed scope excludes allauth page overrides, remove them from the wipe and document the exception before implementation. The default assumption in this epic is that they are content and are reseeded.

---

## SEED-12 — Documentation and operational notes

**Status:** Blocked (not started)
**Blocked by:** SEED-1 to SEED-11
**Blocks:** SEED-13

### Task

As an operator or maintainer, I want the reset, seeding and content standards documented so that a destructive reset and a normal deployment are predictable.

### Acceptance criteria

- [ ] `docs/platform/configuration.md` documents `reset_content`, `seed_content`, `seed_theme` and the fresh-environment workflow.
- [ ] `docs/infra/operator-guide.md` documents the required backup, maintenance window, dry-run and verification for a production reset.
- [ ] Documentation lists the exact wipe and preserve scopes.
- [ ] Documentation states that `Care Providers` is feed `pk == 1`.
- [ ] Documentation explains feed `title` vs `name`.
- [ ] Documentation explains the `max-w-7xl`, `mx-auto`, `p-4` column standard and the home marquee exception.
- [ ] Documentation records the application terms/support placeholders.
- [ ] Documentation lists the retired pages and the removal of `edit-profile`.
- [ ] Release notes call out the destructive reset and the need to snapshot first.
- [ ] No documentation claims that a failed reset is automatically recoverable without a backup.

### Expected file changes

- `docs/platform/configuration.md`
- `docs/infra/operator-guide.md`
- `docs/platform/data-model.md`
- `README.md` if the local bootstrap instructions change

---

## SEED-13 — End-to-end verification and release gate

**Status:** Blocked (not started)
**Blocked by:** SEED-1 to SEED-12, PEER-10, SUP-5, BRAND-6, CART-3, EMAIL-3
**Blocks:** Release

### Task

As a maintainer, I want proof that a reset produces the agreed content and that the new seed path is safe to deploy.

### Acceptance criteria

- [ ] Focused seed, reset, form, feed, theme, menu and layout tests pass.
- [ ] `ruff` passes on changed files.
- [ ] `mypy` passes.
- [ ] `manage.py check` passes.
- [ ] `makemigrations --check` reports no pending changes.
- [ ] `reset_content --dry-run` on staging reports the expected counts.
- [ ] `reset_content --yes` on staging produces the agreed page tree.
- [ ] `Care Providers` is feed `pk == 1`.
- [ ] Both themes exist.
- [ ] The application form has all fields and redirects to the success page.
- [ ] The booking form submits successfully with the expected fields.
- [ ] The home marquee and centred intro render correctly.
- [ ] No retired slug resolves as a live page.
- [ ] No seeded text is invisible against its background.
- [ ] The staging snapshot is retained and restorable.
- [ ] Production reset follows the documented backup and maintenance procedure.

### Verification handovers

```text
HANDOVER
Purpose:   Run the destructive staging reset and verify the new content tree.
Command:   just manage reset_content --dry-run
           just manage reset_content --yes
Cwd:       /Users/giraffe/neuromancers_network
Env:       staging environment with a fresh database snapshot taken
Expected:  reset completes; Care Providers is feed 1; both themes exist;
           application and booking pages are live; retired pages are absent
Verify:    open /sessions/, /u/, /join-the-network/, /care-provider-application/,
           /booking/ and the home page; inspect feed IDs in the Wagtail admin
Blocked on: Focused test and lint handovers.
```

```text
HANDOVER
Purpose:   Run focused seed, reset, form, feed and theme tests.
Command:   just pytest neuromancers_network/core/tests/test_seed_pages.py \
             neuromancers_network/core/tests/test_reset_content.py \
             neuromancers_network/core/tests/test_seed_feeds.py \
             neuromancers_network/core/tests/test_seed_themes.py \
             neuromancers_network/core/tests/test_seed_layout.py \
             neuromancers_network/peers/tests/test_application_form.py \
             neuromancers_network/meetings/tests/test_booking_form.py
Cwd:       /Users/giraffe/neuromancers_network
Env:       test database available
Expected:  all selected tests pass
Verify:    exit code 0
Blocked on: Full-suite and manual smoke tests.
```

```text
HANDOVER
Purpose:   Lint, type-check and run Django checks on the seed rewrite.
Command:   uv run ruff check neuromancers_network/core neuromancers_network/peers neuromancers_network/meetings
           uv run mypy neuromancers_network/core neuromancers_network/peers neuromancers_network/meetings
           uv run manage.py check
           uv run manage.py makemigrations --check
Cwd:       /Users/giraffe/neuromancers_network
Env:       local virtualenv; no secrets
Expected:  no lint, type, check or pending-migration errors
Verify:    paste the output
Blocked on: Release gate review.
```

### Notes

This is a destructive-content epic. Do not run the production reset without a verified backup and a maintenance window.

---

# Epic: Production ingress via Cloudflare Tunnel with Cloudflare-authoritative DNS

## Locked decisions

- Design A: the IONOS-hosted zone is migrated in full to Cloudflare; Cloudflare becomes the authoritative DNS provider. IONOS remains the registrar.
- No Cloudflare partial/CNAME setup (Business/Enterprise) and no Cloudflare subdomain zone (Enterprise); the whole zone moves.
- `IONOS_API_KEY` is used only for a read-only pre-migration zone export. It is not a runtime secret and is not pushed to Coolify.
- The IONOS Domains API cannot change nameservers (`GET` only); the NS change is a manual IONOS control-panel step.
- `CANONICAL_DOMAIN` is environment data. No hostname is hardcoded.
- `cloudflared` runs only in production, from `docker-compose.coolify.production.yml`. Staging keeps `docker-compose.coolify.yml`.
- Tunnel origin is `http://django:5000` on the private Compose network. No Origin CA, no Let's Encrypt, no published 80/443.
- `CLOUDFLARE_TUNNEL_TOKEN` is the only runtime tunnel secret. `CLOUDFLARE_TUNNEL_ID` is setup/verification only.
- Real visitor IPs are preserved through `RATELIMIT_TRUSTED_PROXIES`; rate limits, IP bans and audit rows must not collapse to the connector IP.
- Direct-to-Django bypasses Coolify Traefik/CrowdSec. Cloudflare WAF is the public edge. Accepted for this release.
- Close public 80/443/8080 only after the tunnel is verified.
- Keep the IONOS zone and records for rollback; rollback is a nameserver change back at IONOS.

## Coordination notes

- The DNS move is the highest-risk step. Inventory MX, TXT/SPF/DKIM/DMARC, SRV, CAA and DNSSEC before switching.
- Do not delete the IONOS zone. It is the rollback source of truth.
- NET-3 and NET-4 are code-only and can start before the DNS move. NET-5 and later require the Cloudflare zone to be active.
- Do not add secrets to tracked `.envs/.production/.django`; that file is already a rotation issue.
- No new Python dependencies.
- Keep the production Compose file equal to the staging file except for the `cloudflared` service; CI enforces this.
- Epic done when NET-8 passes and production serves `200` over HTTPS with 80/443 closed.

## Status overview

| ID | Story | Status | Blocked by |
|---|---|---|---|
| NET-1 | Export and reconcile the IONOS zone before migration | Ready | — |
| NET-2 | Move authoritative DNS to Cloudflare and create the tunnel route | Blocked | NET-1 |
| NET-3 | Add canonical-domain production settings and proxy trust | Ready | — |
| NET-4 | Add the production-only Compose file with `cloudflared` | Ready | — |
| NET-5 | Wire the production deployment and assertions in Ansible | Blocked | NET-2, NET-3, NET-4 |
| NET-6 | Close public web ports after tunnel verification | Blocked | NET-5 |
| NET-7 | Document migration, tunnel operations and rollback | Blocked | NET-1 to NET-6 |
| NET-8 | End-to-end verification and release gate | Blocked | NET-1 to NET-7 |

---

## NET-1 — Export and reconcile the IONOS zone before migration

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** NET-2, NET-7, NET-8

### Task

As an operator, I want a read-only export of the IONOS zone and a record-by-record reconciliation checklist so that moving authoritative DNS to Cloudflare does not break mail, verification records or other subdomains.

### Acceptance criteria

- [ ] `infra/scripts/export-ionos-dns.sh` exists and is executable.
- [ ] It requires `IONOS_API_KEY` and a zone name; it fails clearly when either is missing or the zone is unknown.
- [ ] It uses `GET https://api.hosting.ionos.com/dns/v1/zones` and `GET /v1/zones/{zoneId}` with `X-API-Key`.
- [ ] It performs no `POST`, `PUT` or `DELETE`.
- [ ] It writes the raw zone JSON to a caller-supplied path and prints a sorted TSV summary of `type`, `name`, `content` and `ttl`.
- [ ] It never prints the API key.
- [ ] The output path is caller-supplied and outside the repo by default; no export is committed.
- [ ] The migration checklist covers A, AAAA, CNAME, MX, TXT, SRV, CAA, NS and DNSSEC/DS.
- [ ] The checklist records the canonical host's old A/AAAA records to replace with the tunnel CNAME.
- [ ] The checklist requires verifying mail and other services against the Cloudflare nameservers before the NS change.
- [ ] The IONOS zone is left untouched.

### Expected file changes

- `infra/scripts/export-ionos-dns.sh` (new)
- `docs/infra/cloudflare-tunnel.md` (new; migration checklist section)

### Verification

- Handover: run the export against the production zone and paste the summary.
- Compare record counts by type with the Cloudflare zone before switching NS.
- Confirm the script contains no write method.

### Notes

`IONOS_API_KEY` is a hosting API key (`<prefix>.<secret>`). It can read every zone in the account; treat the export as sensitive.

---

## NET-2 — Move authoritative DNS to Cloudflare and create the tunnel route

**Status:** Blocked (not started)
**Blocked by:** NET-1
**Blocks:** NET-5, NET-7, NET-8

### Task

As an operator, I want the IONOS zone delegated to Cloudflare and the tunnel route published so that `CANONICAL_DOMAIN` resolves through Cloudflare and can reach the production app.

### Acceptance criteria

- [ ] Every relevant IONOS record is recreated in the Cloudflare zone, except the canonical host's old A/AAAA.
- [ ] The Cloudflare zone is **Active** with the assigned nameserver pair.
- [ ] The nameservers are changed in the IONOS control panel; `dig +short NS CANONICAL_DOMAIN` returns only Cloudflare nameservers.
- [ ] DNSSEC is either disabled at IONOS or the DS record is present at Cloudflare.
- [ ] MX and TXT records resolve from the Cloudflare nameservers before the NS change is considered complete.
- [ ] The tunnel identified by `CLOUDFLARE_TUNNEL_ID` has a public hostname `CANONICAL_DOMAIN` → `http://django:5000`.
- [ ] A proxied CNAME `CANONICAL_DOMAIN` → `<CLOUDFLARE_TUNNEL_ID>.cfargotunnel.com` exists.
- [ ] No A/AAAA record remains on the canonical host.
- [ ] `dig +short A CANONICAL_DOMAIN` returns Cloudflare proxy addresses.
- [ ] Cloudflare **Always Use HTTPS** is enabled.
- [ ] Cloudflare Access, if used, is scoped away from `/api/health`.
- [ ] The IONOS zone and its records are retained for rollback.
- [ ] The rollback procedure (NS back to IONOS) is documented and timed.

### Expected file changes

- No application code.
- `docs/infra/cloudflare-tunnel.md` (runbook steps and evidence checklist)

### Verification

- Handover: paste `dig NS`, `dig MX`, `dig TXT` and `dig A` output.
- Handover: paste the Cloudflare tunnel route and DNS record IDs or screenshots.
- Before NET-5, `https://CANONICAL_DOMAIN/api/health` may return a Cloudflare 1016/521; record the expected state.

### Notes

This is a manual step because the IONOS Domains API exposes only `GET` for nameservers. Do not attempt to automate the NS change with `IONOS_API_KEY`.

---

## NET-3 — Add canonical-domain production settings and proxy trust

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** NET-5, NET-7, NET-8

### Task

As a maintainer, I want production settings to derive hosts and CSRF trust from `CANONICAL_DOMAIN` and to preserve visitor IPs behind the tunnel so that logins, forms, rate limits, bans and audit rows behave correctly.

### Acceptance criteria

- [ ] `CUSTOM_DNS` defaults to empty, not `1.1.1.1`.
- [ ] `CANONICAL_DOMAIN` is read from the environment; no hostname is hardcoded.
- [ ] `CANONICAL_DOMAIN` is added to `ALLOWED_HOSTS` when set.
- [ ] `CSRF_TRUSTED_ORIGINS` includes `https://CANONICAL_DOMAIN` when set.
- [ ] `WAGTAILADMIN_BASE_URL` follows `CANONICAL_DOMAIN` when set.
- [ ] `RATELIMIT_TRUSTED_PROXIES` is env-overridable and defaults to private ranges.
- [ ] `SECURE_PROXY_SSL_HEADER` remains `("HTTP_X_FORWARDED_PROTO", "https")`.
- [ ] A test proves a request from a trusted address with `X-Forwarded-For: spoofed, visitor` resolves to `visitor`.
- [ ] A test proves a request from an untrusted address falls back to `REMOTE_ADDR`.
- [ ] A test proves the left-most spoofed `X-Forwarded-For` entry does not win.
- [ ] `manage.py check` passes with `CANONICAL_DOMAIN` set and unset.
- [ ] Staging behavior is unchanged.

### Expected file changes

- `config/settings/production.py`
- `neuromancers_network/core/tests/test_audit.py`
- `neuromancers_network/core/tests/test_settings.py` (new, if the settings assertions are not covered elsewhere)

### Verification

- Handover: focused tests, `ruff`, `mypy`, `manage.py check`.
- Manual: set `CANONICAL_DOMAIN` and inspect `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` and `WAGTAILADMIN_BASE_URL` via `manage.py shell -c`.

### Notes

`RATELIMIT_TRUSTED_PROXIES` trusts private Compose ranges because Django is not published. If the Compose network is not in RFC1918, override it. Do not add `TS_APP_DOMAIN` to CSRF unless separately agreed.

---

## NET-4 — Add the production-only Compose file with `cloudflared`

**Status:** Ready (not started)
**Blocked by:** None
**Blocks:** NET-5, NET-7, NET-8

### Task

As a maintainer, I want a production-only Compose file with a `cloudflared` service so that staging never runs a tunnel and the production stack remains reproducible.

### Acceptance criteria

- [ ] `docker-compose.coolify.production.yml` is a full copy of `docker-compose.coolify.yml`.
- [ ] The only added service is `cloudflared`.
- [ ] `cloudflared` uses a pinned, reviewed release tag, not `latest`.
- [ ] It runs `tunnel --no-autoupdate run`.
- [ ] It receives `TUNNEL_TOKEN=${CLOUDFLARE_TUNNEL_TOKEN}`.
- [ ] It depends on `django` with `condition: service_healthy`.
- [ ] It has `restart: unless-stopped` and a small memory limit.
- [ ] It publishes no ports, mounts no volumes, is not privileged and does not use host networking.
- [ ] `docker-compose.coolify.yml` is unchanged.
- [ ] CI parses both Compose files, removes `cloudflared` from the production copy and fails on any other difference.
- [ ] `docker compose ... config` renders with dummy required env vars.
- [ ] No secret value appears in the file.

### Expected file changes

- `docker-compose.coolify.production.yml` (new)
- `.github/workflows/ci.yml` (compose drift guard)

### Verification

- Handover: `DOCKER_TAG=deadbeef POSTGRES_TAG=postgres-deadbeef CLOUDFLARE_TUNNEL_TOKEN=dummy docker compose -f docker-compose.coolify.production.yml config`.
- CI drift guard passes on the PR.

### Notes

A full copy is intentional. `include:` support in Coolify is unverified; the CI guard prevents silent drift.

---

## NET-5 — Wire the production deployment and assertions in Ansible

**Status:** Blocked (not started)
**Blocked by:** NET-2, NET-3, NET-4
**Blocks:** NET-6, NET-7, NET-8

### Task

As an operator, I want the deploy to select the production Compose file, push only the production tunnel values and fail fast when the tunnel is not healthy, so that a broken ingress cannot be reported as a successful deployment.

### Acceptance criteria

- [ ] `compose_location` is selected from `git_environment`: production uses `/docker-compose.coolify.production.yml`; staging uses `/docker-compose.coolify.yml`.
- [ ] The create body and the existing application PATCH both use `compose_location`.
- [ ] The post-deploy application read asserts `docker_compose_location` matches the selection.
- [ ] Production preflight asserts `CLOUDFLARE_TUNNEL_TOKEN` is non-empty.
- [ ] Production preflight asserts `CLOUDFLARE_TUNNEL_ID` is a UUID.
- [ ] Production preflight asserts `CANONICAL_DOMAIN` is a bare FQDN.
- [ ] Production preflight performs a DNS-over-HTTPS NS lookup and asserts at least two `*.ns.cloudflare.com.` answers.
- [ ] Production pushes only `CLOUDFLARE_TUNNEL_TOKEN` and `CANONICAL_DOMAIN` to Coolify.
- [ ] `CLOUDFLARE_TUNNEL_ID` and `IONOS_API_KEY` are not pushed to Coolify.
- [ ] `.github/workflows/deploy.yml` requires `CLOUDFLARE_TUNNEL_TOKEN`, `CLOUDFLARE_TUNNEL_ID` and `CANONICAL_DOMAIN` only when the environment is production.
- [ ] Post-deploy asserts a `cloudflared` container is running.
- [ ] Post-deploy asserts its logs contain `Registered tunnel connection`.
- [ ] Post-deploy asserts `https://CANONICAL_DOMAIN/api/health` returns `200` with `{"status": "ok"}`.
- [ ] Staging deploy uses the base Compose file, has no `cloudflared` container and requires no new secrets.
- [ ] Fail messages state the exact manual step when the NS check or tunnel check fails.

### Expected file changes

- `infra/playbooks/deploy_application.yml`
- `infra/inventory/hosts.yml`
- `.github/workflows/deploy.yml`

### Verification

- Handover: `ansible-playbook --syntax-check`.
- Handover: staging deploy run; confirm no tunnel and no new required secrets.
- Handover: production deploy run; confirm the assertions pass.

### Notes

`docker_compose_location` on an existing app is `REASONED` from the Coolify update schema. If the PATCH ignores it, stop and document the UI fallback rather than claiming success.

---

## NET-6 — Close public web ports after tunnel verification

**Status:** Blocked (not started)
**Blocked by:** NET-5
**Blocks:** NET-7, NET-8

### Task

As an operator, I want production to stop accepting inbound 80/443/8080 once the tunnel is serving traffic so that the origin is reachable only through Cloudflare.

### Acceptance criteria

- [ ] Production explicitly deletes the existing public `80`, `443` and `8080` allow rules.
- [ ] The production allow list keeps `22` and CrowdSec only.
- [ ] Staging firewall behavior is unchanged.
- [ ] The tunnel continues to serve `https://CANONICAL_DOMAIN/api/health` after the change.
- [ ] `ufw status numbered` shows no public allow for 80/443/8080.
- [ ] An external scan from outside the tailnet shows 80/443 closed.
- [ ] The emergency reopen procedure is documented.
- [ ] The change is applied only after NET-5 has passed in production.

### Expected file changes

- `infra/playbooks/tasks/configure_firewall.yml`
- `docs/infra/cloudflare-tunnel.md`

### Verification

- Handover: `ufw status numbered` on production.
- Handover: external `nmap -Pn -p 80,443,8080 HOST`.
- Handover: `curl -I https://CANONICAL_DOMAIN/api/health`.

### Notes

`ufw-docker` may already block Docker-published ports. Verify the actual host state; do not assume plain UFW rules govern Docker traffic.

---

## NET-7 — Document migration, tunnel operations and rollback

**Status:** Blocked (not started)
**Blocked by:** NET-1 to NET-6
**Blocks:** NET-8

### Task

As an operator or maintainer, I want the DNS migration, tunnel setup, deployment checks and rollback documented so that the production ingress can be operated without relying on chat history.

### Acceptance criteria

- [ ] `docs/infra/cloudflare-tunnel.md` is added to the `docs/infra/index.md` toctree.
- [ ] `docs/infra/secure-domain-plan.md` records Design A and the IONOS DNS constraint.
- [ ] `docs/infra/secrets-runbook.md` lists `CLOUDFLARE_TUNNEL_TOKEN`, `CLOUDFLARE_TUNNEL_ID` and `CANONICAL_DOMAIN` as production-only.
- [ ] The secrets runbook states that `IONOS_API_KEY` is migration-only and has no runtime role.
- [ ] `docs/infra/coolify-env-mapping.md` lists `CANONICAL_DOMAIN` and `CLOUDFLARE_TUNNEL_TOKEN` as pushed.
- [ ] The env mapping states that `CLOUDFLARE_TUNNEL_ID` is setup-only and `IONOS_API_KEY` is not pushed.
- [ ] `docs/infra/operator-guide.md` and `docs/infra/deployment-pipeline.md` list `cloudflared` in the production stack and update the pushed-env list.
- [ ] `.env.example` documents the new keys without values.
- [ ] The runbook covers DNS export, record reconciliation, NS change, tunnel route, deploy, verification, rollback and firewall reopen.
- [ ] The runbook states that the IONOS zone is retained for rollback.
- [ ] No secret value appears in any document.

### Expected file changes

- `docs/infra/cloudflare-tunnel.md` (new)
- `docs/infra/index.md`
- `docs/infra/secure-domain-plan.md`
- `docs/infra/secrets-runbook.md`
- `docs/infra/coolify-env-mapping.md`
- `docs/infra/operator-guide.md`
- `docs/infra/deployment-pipeline.md`
- `.env.example`

### Verification

- Review the runbook against NET-1, NET-2, NET-5 and NET-6 acceptance criteria.
- Confirm no secret values or real tokens are present.

---

## NET-8 — End-to-end verification and release gate

**Status:** Blocked (not started)
**Blocked by:** NET-1 to NET-7
**Blocks:** Release

### Task

As a maintainer, I want proof that production is served through Cloudflare with no public web ports, that staging is unaffected and that the rollback is real, so that the ingress change is safe to release.

### Acceptance criteria

- [ ] Focused settings, audit and proxy-trust tests pass.
- [ ] `ruff` passes on changed files.
- [ ] `mypy` passes.
- [ ] `manage.py check` passes.
- [ ] `makemigrations --check` reports no pending changes.
- [ ] The Compose drift guard passes.
- [ ] The production Compose file renders with dummy env vars.
- [ ] Staging deploy succeeds with no `cloudflared` container.
- [ ] Production deploy reports `Registered tunnel connection`.
- [ ] `https://CANONICAL_DOMAIN/api/health` returns `200` and `{"status": "ok"}`.
- [ ] A login POST succeeds with CSRF.
- [ ] `Strict-Transport-Security` is present.
- [ ] Rate-limit and audit rows record the visitor IP, not the `cloudflared` container IP.
- [ ] `dig NS CANONICAL_DOMAIN` returns Cloudflare nameservers.
- [ ] MX and TXT records still resolve.
- [ ] External scan shows 80/443 closed.
- [ ] The rollback procedure is documented and has been dry-run or rehearsed.
- [ ] No secret is committed or printed.

### Verification handovers

```text
HANDOVER
Purpose:   Run focused settings, audit and proxy-trust tests, then lint and type-check.
Command:   uv run pytest neuromancers_network/core/tests/test_audit.py -q
           uv run ruff check config/settings/production.py neuromancers_network/core
           uv run mypy config/settings/production.py neuromancers_network/core
           uv run manage.py check
           uv run manage.py makemigrations --check
Cwd:       /Users/giraffe/neuromancers_network
Env:       local virtualenv; no secrets
Expected:  tests pass; no lint, type, check or pending-migration errors
Verify:    paste the output
Blocked on: Compose and deploy verification.
```

```text
HANDOVER
Purpose:   Verify the production Compose file and the tunnel service.
Command:   DOCKER_TAG=deadbeef POSTGRES_TAG=postgres-deadbeef \
             CLOUDFLARE_TUNNEL_TOKEN=dummy \
             docker compose -f docker-compose.coolify.production.yml config
Cwd:       /Users/giraffe/neuromancers_network
Env:       Docker Compose v2; dummy values only
Expected:  config renders; cloudflared is present; no published ports
Verify:    paste the rendered cloudflared service and its ports
Blocked on: Staging and production deploy.
```

```text
HANDOVER
Purpose:   Deploy staging and confirm the tunnel is absent and no new secrets are required.
Command:   GitHub Actions → Deploy Infrastructure → Run workflow
           branch: staging
           environment: staging
Cwd:       n/a
Env:       staging GitHub environment with its own BWS_ACCESS_TOKEN
Expected:  deployment finishes; no cloudflared container; health checks pass
Verify:    paste the run URL and the Coolify deployment status
Blocked on: Production deploy.
```

```text
HANDOVER
Purpose:   Deploy production and verify public HTTPS through the tunnel.
Command:   GitHub Actions → Deploy Infrastructure → Run workflow
           branch: main
           environment: production
Cwd:       n/a
Env:       production GitHub environment with its BWS_ACCESS_TOKEN
Expected:  cloudflared logs "Registered tunnel connection";
           https://CANONICAL_DOMAIN/api/health returns 200 and status ok
Verify:    paste the run URL, cloudflared log line and curl output
Blocked on: Firewall and DNS verification.
```

```text
HANDOVER
Purpose:   Verify DNS and that public web ports are closed.
Command:   dig +short NS CANONICAL_DOMAIN
           dig +short A CANONICAL_DOMAIN
           dig +short MX CANONICAL_DOMAIN
           nmap -Pn -p 80,443,8080 HOST
Cwd:       n/a
Env:       external network; no secrets
Expected:  Cloudflare NS and proxy addresses; MX intact; 80/443/8080 closed
Verify:    paste the command output
Blocked on: Release review.
```

### Notes

If any check fails, stop and report the exact failing step. Do not close the IONOS zone or declare the migration complete on a partial result.

---

## Epic backlog (not scheduled in this release)

- Rotate the tracked production secrets in `.envs/.production/.django`.
- Remove `ports_mappings: "80:5000"` after verifying it is unused.
- Raise `SECURE_HSTS_SECONDS` from 60 to the production target.
- Route the tunnel through Coolify's proxy to restore CrowdSec, solving `X-Forwarded-Proto`.
- Add Cloudflare Access for `/admin/` and the Django admin path.
- Add a private CA/mTLS option for the origin leg.
- Automate Cloudflare zone, tunnel and DNS creation with a scoped API token.
- Add `APP_DOMAINS` for aliases and canonical redirects.
- Add a production-only Gatus `app-public` probe.
