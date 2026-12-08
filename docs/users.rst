 .. _users:

Users
======================================================================

Starting a new project, it's highly recommended to set up a custom user model,
even if the default User model is sufficient for you.

This model behaves identically to the default user model,
but you'll be able to customize it in the future if the need arises.

.. automodule:: neuromancers_network.users.models
   :members:
   :noindex:

Profile settings
----------------------------------------------------------------------

The Profile tab is built from the code-owned registry in
``neuromancers_network/users/profile_sections.py``. Each editable field is a
separate ``ActionFormBlock`` backed by one single-field form. Saving a form
updates only that field.

The tab has six headers, in this order:

1. About you
2. Access needs
3. Privacy
4. Care provider profile
5. Calendar visibility
6. Review preferences

The Care provider profile, Calendar visibility and Review preferences groups
are wrapped in a provider-only stack. Members without a ``PeerProfile`` do not
receive those forms or their htmx requests. Calendar visibility is stored on
``UserProfile`` but is provider-gated because only providers publish a
calendar.

Action keys follow ``settings.user_profile.<field>`` and
``settings.peer_profile.<field>``. The generated
``WAGTAIL_DAISIE_ACTIONS`` entries are produced from the same registry.

The former grouped Profile Settings and Privacy Settings forms were removed.
The atomised fields replace them: ``visibility`` and
``access_needs_visible_to_peer`` remain individual fields.

Profile picture
----------------------------------------------------------------------

The profile picture is uploaded through GetPronto using
``neuromancers_network.users.avatar.store_image``. Uploads and replacements
are validated as images, limited to 5 MiB, and failures return a user-safe form
error without exposing API responses, secrets or file contents. Removing a
picture is not currently supported.

Named templates
----------------------------------------------------------------------

Access-needs templates and provider terms templates are edited as a JSON list
of objects with string ``name`` and ``body`` keys. The editor accepts at most
50 templates, a 100-character name and a 5,000-character body. Malformed JSON
or an invalid shape is rejected without writing to the database.
