# ROADMAP

## Status legend

- **Ready** — unblocked and ready to start.
- **Blocked** — cannot start until blocking stories are complete.
- **In progress** — implementation started.
- **Done** — acceptance criteria and verification complete.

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
- Reintroduce a Content Security Policy derived from admin-configured provider origins (font CDNs, icon providers, admin scripts, meeting/calendar/embed hosts) so the policy can be tightened toward enforcement without requiring a redeploy on every content change. See `docs/infra/content-security-policy.md`.
