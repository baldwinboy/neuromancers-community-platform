Notifications: Inbox Event Bus and daisIE Email Bridges
======================================================================

NEUROMANCERS records every business event that may warrant a notification in a
durable, queryable store — the **event store** — through a small internal
**event bus**. Delivery to members is handled by a concrete subscriber that
forwards events to admin-authored daisIE ``EmailTemplate`` s.

The pipeline is::

    domain signal -> inbox.events.emit() -> NotificationEventLog (durable)
                                            -> active EventSubscribers
                                               -> DaisieBridgeSubscriber
                                                  -> wagtail_daisIE dispatch()
                                                     -> EmailTemplate rendered + sent

The event types
---------------------------------------------------------------------

The canonical, closed set of events lives in ``NotificationEventType``
(``neuromancers_network/inbox/models/event_type.py``). The full list is:

* **Bookings:** ``booking_requested``, ``booking_approved``,
  ``booking_rejected``, ``booking_paid``, ``booking_completed``,
  ``booking_cancelled``.
* **Refunds:** ``refund_requested``, ``refund_approved``,
  ``refund_rejected``, ``refund_refunded``.
* **Reviews:** ``review_created``, ``review_pending_approval``,
  ``review_published``, ``review_hidden`` (peer approval/hide transitions).
* **Peers:** ``peer_approved``, ``peer_application_approved``,
  ``peer_application_rejected``. Reading the ``peer_application_approved``
  notification marks the application acknowledged (``acknowledged_at``); the
  inbox emits ``notification_read`` and ``neuromancers_network.peers.signals``
  performs the update, so the inbox never imports ``peers``.
* **Subscriptions:** ``subscription_created``, ``subscription_cancelled``,
  ``subscription_paused``, ``subscription_resumed``.
* **Meetings and reminders:** ``meeting_upcoming``, ``meeting_cancelled``,
  ``meeting_unpublished``, ``meetings_unpublished``, ``meetings_deleted``,
  ``session_reminder_1d``, ``session_reminder_1h``, ``payment_reminder_due``.
* **Accounts and identity:** ``account_created``, ``account_deleted``,
  ``account_degraded``, ``account_deactivated``, ``account_reactivated``,
  ``account_deletion_scheduled``, ``account_deletion_cancelled``,
  ``email_changed``, ``username_changed``.
* **Safety and moderation:** ``user_blocked``, ``user_unblocked``,
  ``ip_banned``, ``ip_unbanned``, ``email_banned``, ``email_unbanned``,
  ``report_created``, ``report_resolved``, ``report_rejected``.
* **Privacy, publishing and payments:** ``data_export_requested``,
  ``data_export_ready``, ``peer_published_meeting``, ``payment_succeeded``,
  ``payment_failed``.

The ``account_deletion_scheduled`` payload includes
``meta.deletion_cancel_url``. Include that value in the corresponding
``EmailTemplate`` so members can cancel from the email. Admins can resend the
link from the account-deletion request admin.

How events get recorded
---------------------------------------------------------------------

Signal receivers live in ``neuromancers_network/inbox/signals.py`` (domain
models), ``neuromancers_network/users/signals.py`` (account lifecycle) and
emit through the bus:

.. code-block:: python

   from neuromancers_network.inbox.events import emit

   emit(
       "booking_approved",
       payload={
           "actor_user_id": peer.pk,
           "recipient_user_ids": [seeker.pk],
           "object_type": "meetingrequest",
           "object_id": request.pk,
           "meta": {"meeting_title": meeting.title, "status": request.status},
       },
       event_ref=f"meetingrequest.{request.pk}.approve",
   )

``emit`` appends a row to ``NotificationEventLog`` (the store) and then hands the
row to every matching subscriber. ``event_ref`` is an optional stable key used to
keep scheduled emissions idempotent. Receivers are failure-isolated: problems are
logged, never raised, so the bus cannot break the flow that caused the event.

Subscribing from Wagtail
---------------------------------------------------------------------

``EventSubscriber`` (``neuromancers_network/inbox/models/subscriber.py``) is an
abstract base for Wagtail-instantiable subscribers. The shipped concrete
subclass is ``DaisieBridgeSubscriber`` (``inbox/models/daisie_bridge.py``),
registered as a snippet: create one per ``event_type``, tick ``is_active``, and
each matching event is forwarded to the daisIE bridge system.

Per-member channel preferences
---------------------------------------------------------------------

``NotificationPreference.channel_preferences`` stores a per-event map::

    {"event_type": {"website": bool, "email": bool}}

* **Website** is the in-app notifications feed.
* **Email** is the daisIE ``EmailTemplate`` bridge.

``inbox.services.channels_for(user, event_type, policy=None)`` returns the
enabled ``NotificationChannel`` values. ``should_notify(user, event_type,
channel)`` is the boolean wrapper.

Policy order:

1. unauthenticated users receive nothing;
2. transactional events always deliver on both channels;
3. an explicit member entry wins, including opting back in over an admin default;
4. otherwise ``NotificationSettings.default_disabled_event_types`` applies to
   both channels.

Admin-added ``NotificationSettings.transactional_events`` are always delivered
and are excluded from the member form. Malformed entries and unknown event keys
fall back to the admin default policy; they never silently opt a member out.

``NotificationSettings`` holds admin-level ``default_disabled_event_types`` and
``transactional_events``. The shared bridge builders in ``inbox/bridges.py``
expose the payload to the template and resolve only recipients with the email
channel enabled.

The notifications page
---------------------------------------------------------------------

``/notifications/`` is a seeded ``StandardPage`` with audience
``authenticated``. It lists the member's non-deleted notifications, newest
first, ten per page. It provides:

* an **Unread only** boolean filter;
* a **View** button using ``Notification.url``;
* **Mark as read** and **Delete** item actions;
* **Mark all as read**;
* inline notification settings using the ``settings.notifications`` section.

Notification actions are scoped to ``recipient=request.user``. Deleting is a
soft delete (``deleted_at``), so audit history is retained.

Anonymous visitors are redirected to the login page by the project's
``AnonymousLoginOnAudienceDenialMixin``; the seeded page also stores the
``403`` denial policy for signed-in non-members. The main-menu
**Notifications** link is rendered only for authenticated members.

Configuring email content
---------------------------------------------------------------------

Map each event key to an ``EmailTemplate`` in ``WAGTAIL_DAISIE_NOTIFICATION_BRIDGES``
(``config/settings/base.py``). ``template`` matches an ``EmailTemplate`` by name
or ``template_key``. ``seed_email_templates --force`` seeds a template and an
active ``DaisieBridgeSubscriber`` for every configured event key, plus every
discovered allauth email prefix.

Templates share three code-owned ``EmailReusableBlock`` snippets: the header,
the notification footer and the transactional footer. The notification footer
includes a per-recipient unsubscribe link; the transactional footer does not.
Template bodies are a ``section`` between the reusable header and footer, so
they render in the CMS preview and in real sends.

Copy lives in ``core/seeds/email/content.yaml``. Seeding fails with
``ImproperlyConfigured`` when an allauth prefix or event key has no curated
entry; there is no generic fallback. Bootstrap runs
``seed_email_templates --force``, so admin edits to these code-owned snippets
and templates are overwritten on deployment.

Static links use the default Wagtail site root. Per-recipient links
(``unsubscribe_url``, the account-deletion cancel URL and the data-export
download URL) remain template expressions and are empty in the CMS preview.

``WAGTAIL_DAISIE_NOTIFICATION_FROM_EMAIL`` sets the envelope sender.

Session emails include booking, session, access-needs, terms and meeting-link
values via ``inbox.payloads.session_payload`` (including an ``ics_url`` for the
member's read-only calendar feed).

Scheduled (time-based) events
---------------------------------------------------------------------

Celery beat tasks in ``neuromancers_network/inbox/tasks.py`` emit time-based
events and are idempotent:

* ``emit_payment_reminders`` — ``payment_reminder_due`` for stale
  ``pending_payment`` bookings.
* ``emit_upcoming_meetings`` — ``meeting_upcoming`` for meetings starting soon.
* ``emit_session_reminders`` — ``session_reminder_1d`` / ``session_reminder_1h``.

Administration
---------------------------------------------------------------------

* Operations → **Notification preferences** manages each member's website and
  email lists with checkboxes (no raw JSON) and shows a channel summary.
* Settings → **Notification Settings** and Settings → **Email Settings** use
  the flat checkbox lists for admin-level defaults and the test-email panel
  (``/cms/email/test/``).
* The Dashboard **Notifications** tab was removed; members use
  ``/notifications/`` and its inline settings.

Seeding and migration notes
---------------------------------------------------------------------

* The ``notifications`` Feed is code-owned. ``seed_pages`` reconciles its
  context model, item design, page size, ordering and filters on every run;
  admin edits to that Feed are overwritten.
* The notifications page body is written only when empty, so later editor
  changes are retained unless ``seed_pages --force`` is used.
* The main menu is code-owned and rebuilt on every ``seed_pages`` run.
* Deployment runs ``migrate``, ``seed_pages``, ``seed_dashboard --force`` and
  ``seed_email_templates --force``. The latter refreshes the reusable email
  header/footer snippets and every seeded template.
* The Dashboard **Notifications** tab was removed; members use
  ``/notifications/`` and its inline settings.
* The preference migration copies legacy opt-outs to both channels off.
  Rollback can only rebuild entries where both channels are false; website-only
  and email-only choices are lost.
* Historical ``Notification.link_url`` values are not backfilled by this work.
  ``Notification.url`` falls back to ``/notifications/``; a real backfill is a
  separate follow-up.

Where the tests cover this
---------------------------------------------------------------------

See ``neuromancers_network/inbox/tests/``: ``test_bus.py``,
``test_preferences.py``, ``test_channels.py``, ``test_links.py``,
``test_actions.py``, ``test_signals.py`` and ``test_tasks.py``.
