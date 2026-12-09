# Data model

## Identity and profiles

- `users.User` — custom user (Allauth), FSM-backed staff state, deactivation,
  username/email cooldowns.
- `users.UserProfile` — member profile: bio, visibility, country/languages,
  access needs, avatar URL, calendar visibility.
- `users.ProfileEditFormPage` and `users.ProfileEditFormField` were removed.
  The migration deletes their page rows, revisions and form submissions; the
  page content cannot be restored automatically.
- `peers.PeerProfile` — provider profile: approval/verification, provider
  agreement, default terms, public-profile preferences
  (`show_review_rating`, `show_rating_count`, `show_sessions_count`,
  `accepts_reviews`, `reviews_require_approval`).
- `peers.PeerApplication` — application lifecycle (`pending`/
  `additional_information_needed`/`approved`/`rejected`), the approval
  acknowledgement and audit link; approvals create/approve the peer profile.
  Approval is one-way.
- `peers.PeerApplicationSubmission` — one row per set of answers (initial
  application or a clarification reply), ordered by `position`, carrying the
  schema captured at submit time. This is the only user-answer store.
- `peers.PeersPeerApplicationAudit` — append-only approval snapshot (answers,
  approver, approval time); survives application deletion.

## Commerce

- `meetings.Meeting` — a provider's meeting. `meeting_type` is `1:1` or `group`;
  `status` is `draft`/`published`/`archived`; pricing is fixed, per-hour,
  sliding-scale or duration tiers (`MeetingPriceTier`/`MeetingPriceOption`).
- `meetings.Booking` — a seeker's purchase of one or more sessions.
- `meetings.MeetingRequest` — one session (or a request to join a group).
  Statuses: `pending_approval`, `pending_payment`, `approved`, `rejected`,
  `paid`, `completed`, `cancelled`. Records `price_paid`, presentment
  `price_paid_currency`, `price_paid_base` and `price_paid_rate`.
- `meetings.RefundRequest` — one per session; `pending`/`approved`/`rejected`/
  `refunded`.

Rooms and attendance live on both `Meeting` and `MeetingRequest`:
`provider`, `provider_room_id`, `meeting_link`, `host_attended`,
`viewer_attended`.

## Reviews

`meetings.Review` is OneToOne with a completed `MeetingRequest`.
`status` is `pending_approval`, `published` or `hidden`; `is_live` is derived
(`status == published`). Peers may approve or hide but never delete.

## Settings (database-backed)

Registered Wagtail settings in `core/models/settings.py`:

`StripeSettings`, `EmailSettings`, `IntegrationSettings`, `LocalizationSettings`,
`ModerationSettings`, `NotificationSettings`, `AccountSettings`,
`ScriptsSetting`, `ConsentSettings`.

Secret fields are `EncryptedCharField`s (see [Configuration](configuration.md)).

## Calendar sync

- `core.CalendarConnection` — one external calendar per `(user, provider)`.
  Providers: `google`, `microsoft`, `apple`. Stores encrypted OAuth tokens or
  the encrypted public link, status (`active`/`needs_reauth`/`error`), account
  email, last sync timestamps, a truncated safe error and a reserved
  `sync_cursor`.
- `core.CalendarBusyBlock` — one busy or tentative window. Stores only the
  opaque provider event id, start/end, all-day flag and availability. Unique on
  `(connection, provider_event_id, start, end)`.
- `core.CalendarConflict` — an overlap between a `MeetingRequest` and a busy
  block. Unique on `(meeting_request, busy_block)`; stores status
  (`open`/`dismissed`/`resolved`), overlap window, `notified_at`, `resolved_at`
  and a stable `event_ref`.

Calendar data is member-specific. Deactivation deletes connections; purge
deletes connections (cascading blocks and conflicts); exports include provider
and conflict metadata but never tokens or public links. Busy blocks and resolved
conflicts outside the 30-day retention window are pruned.

## Inbox, moderation and analytics

- `inbox.NotificationEventLog` (durable event store), `Notification`
  (per-recipient, unique on recipient + event ref),
  `NotificationPreference.channel_preferences`
  (`{event_type: {"website": bool, "email": bool}}`),
  `DaisieBridgeSubscriber`.
- `moderation.EmailBan`, `IPBan`, `UserBlock`, `SupportTicket`,
  `AccountDeletionRequest`, `DeletedIdentity`, `DataExportRequest`.
- `SupportTicket.message` and `SupportMessage.body` use
  `EncryptedContentTextField` (Fernet, derived from `DJANGO_SECRET_KEY`).
  New and edited values are encrypted at rest. Existing plaintext ticket
  messages are not backfilled; they remain readable until edited. Encrypted
  fields are excluded from admin search.
- `analytics.TransactionLedger`, `SubscriptionLedger`, `SessionLedger`,
  `ActivityLedger` (see [Analytics](analytics.md)).

## Invariants worth preserving

- Detail pages are generated from a source; deleting the source deletes the page
  (`on_delete: "page"`). Non-public records have no generated page. Two-party
  records are participant-scoped.
- Generated detail pages have no body or design fields. They render the single
  shared `ModelDetailTemplate` for their detail type and are grouped under an
  admin-only generated index; public URLs keep the listing prefix.
- Ledger and notification writers are idempotent (unique keys / upserts).
- Sessions are stored as UTC; reporting periods are UTC calendar months.
- Financial records are anonymised, never deleted, when an account is purged.
