# ROADMAP

## Status legend

- **Ready** — unblocked and ready to start.
- **Blocked** — cannot start until blocking stories are complete.
- **In progress** — implementation started.
- **Done** — acceptance criteria and verification complete.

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
