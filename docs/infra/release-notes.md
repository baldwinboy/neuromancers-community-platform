# Release notes

## Bootstrap gate snapshot

- `/status/` is an admin-authored Wagtail page.
- Publishing freezes the page into `bootstrap/service-status.html` in the
  private storage bucket.
- Only text-safe blocks are frozen (`header`, `text`, `rich_text`, `list`,
  `link_list`, `divider`). Live blocks such as feeds, calendars, actions and
  reusable content are silently omitted.
- Images, embeds, forms, scripts, buttons and external URLs are omitted at the
  top level. If retained nested content emits them, the freeze fails and the
  previous snapshot remains live.
- During incomplete bootstrap the gate serves the snapshot with a `503`. If the
  snapshot is missing or invalid, it serves the existing plain-text `503`.
- Rollback: reverting the gate code restores the plain-text `503`. The private
  snapshot object can remain in the bucket; it is not served by older code.
- Reverse migration: dropping `ServiceStatusPage` removes the status page and
  its freeze timestamp. The S3 object is not deleted by the migration.
