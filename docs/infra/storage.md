# Storage architecture (Tigris)

All files are stored in **Tigris**, an S3-compatible object store. There are two
buckets with different exposure and lifecycles.

## Public media bucket

- Holds things that are safe to serve directly: avatars, uploaded images and
  admin documents. **No personal data exports and no backups belong here.**
- Configured with the `DJANGO_AWS_*` variables and served through the bucket's
  public custom domain (`DJANGO_AWS_S3_CUSTOM_DOMAIN`, e.g.
  `neuromancers-network-staging.t3.tigrisfiles.io`).
- The S3 API endpoint is `DJANGO_AWS_S3_ENDPOINT_URL` (e.g.
  `t3.storage.dev`). It is not a public media host and must not be used as the
  custom domain.
- Backed by the `default` storage alias (`STORAGES["default"]`, location
  `media`).
- Wagtail image renditions reuse the same alias
  (`WAGTAILIMAGES_RENDITION_STORAGE = "default"`), so they inherit
  `location=media` and `file_overwrite=False`.

## Private backups bucket

- Holds database/media **backups** and member **data exports**. It is never
  served publicly.
- Configured with the **root** `AWS_*` variables (the backup credentials), not
  the `DJANGO_AWS_*` media ones.
- Backups are pruned by the maintenance script after `RETENTION_DAYS`
  (default 30).

## Private bootstrap snapshot (`bootstrap/`)

The published `/status/` page is frozen into a self-contained HTML document in
the private backups bucket under the `bootstrap/` prefix (object name
`service-status.html`). This uses the dedicated `bootstrap` storage alias:

- `STORAGES["bootstrap"]` points at the private bucket, location `bootstrap`,
  `file_overwrite=True`, `querystring_auth=True`, and no public custom domain or
  public ACL.
- In development and tests the alias is a local `FileSystemStorage` under
  `neuromancers_network/bootstrap-snapshots/` (gitignored).
- The bootstrap gate reads the object bytes; it never redirects to an S3 URL
  and never exposes a presigned URL.
- S3 connect/read timeouts are 2 seconds and retries are capped at one.
- The previous snapshot is retained until a new snapshot is fully rendered,
  validated and uploaded. A failed freeze does not replace the old object.

## Private exports (`exports/`)

Member data exports are written by the data-export pipeline to the private
backups bucket under an `exports/` prefix, via the dedicated `exports` storage
alias:

- `STORAGES["exports"]` points at the private bucket, location `exports`,
  `querystring_auth=True` (short-lived signed URLs).
- In development and tests the alias is a local `FileSystemStorage` under
  `neuromancers_network/exports/`.
- Exports are downloaded through a signed, owner/staff-only view
  (`/exports/<pk>/<token>/`), never a public URL.
- Exports expire after **48 hours**; `sweep_data_exports` retries stale jobs and
  purges expired ones hourly. There is no lifecycle-rule automation in scope.

## Retention summary

| Data | Location | Retention |
|---|---|---|
| Avatars, images, documents | public media bucket | until removed |
| Backups | private backups bucket | `RETENTION_DAYS` (default 30) |
| Data exports | private backups bucket, `exports/` | 48 hours |
| Bootstrap snapshot | private backups bucket, `bootstrap/` | until replaced by a successful freeze |

## Environment mapping

| Setting | Purpose | Key |
|---|---|---|
| `STORAGES["default"]` | public media bucket | `DJANGO_AWS_*` |
| `STORAGES["exports"]` | private exports | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET_NAME`, `AWS_REGION`, `AWS_ENDPOINT_URL_S3` |
| `STORAGES["bootstrap"]` | private bootstrap snapshot | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET_NAME`, `AWS_REGION`, `AWS_ENDPOINT_URL_S3` |

See [Coolify environment mapping](coolify-env-mapping.md) and the
[Secrets runbook](secrets-runbook.md).
