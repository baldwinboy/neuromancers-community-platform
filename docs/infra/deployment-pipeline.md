# Deployment Pipeline

## Overview

The deployment pipeline follows a **CI → CD → Coolify** flow. Every
push to `main` or `staging` triggers an automated sequence that builds,
tests, publishes, and deploys the application.

```
Push to main/staging
    │
    ▼
┌────────────────────────────────┐
│  CI (GitHub Actions)           │
│  ┌──────────┐  ┌──────────┐   │
│  │  linter  │  │  pytest  │   │
│  │ (pre-    │  │ (tests,  │   │
│  │  commit) │  │  migra-  │   │
│  └──────────┘  │  tions)  │   │
│       │        └────┬─────┘   │
│       └──────────┬──┘         │
│                  ▼            │
│          ┌──────────────┐     │
│          │  docker      │     │
│          │  (build &    │     │
│          │  push to     │     │
│          │  ghcr.io)    │     │
│          └──────┬───────┘     │
└─────────────────┼──────────────┘
                  │ workflow_run
                  ▼
┌────────────────────────────────┐
│  CD (GitHub Actions)           │
│  Deploy Infrastructure         │
│                                │
│  0. Gate on docker success     │
│  1. Verify image manifests     │
│  2. Inject Bitwarden secrets   │
│  3. Connect to Tailscale       │
│  4. Write SSH key              │
│  5. Run Ansible playbook       │
│     ┌────────────────────┐     │
│     │ site.yml            │     │
│     │  ┌──────────────┐   │     │
│     │  │ deploy_      │   │     │
│     │  │ application  │   │     │
│     │  │ .yml         │   │     │
│     │  └──────┬───────┘   │     │
│     └─────────┼───────────┘     │
└───────────────┼─────────────────┘
                │ Coolify API
                ▼
┌────────────────────────────────┐
│  Coolify (on Hetzner VPS)      │
│                                │
│  - Receives env vars via API   │
│  - Pulls docker-compose.coolify│
│    .yml from the branch head   │
│  - Pulls immutable SHA-tagged  │
│    images from ghcr.io         │
│  - Starts the container stack  │
│  - Containers resolve runtime  │
│    secrets from Bitwarden via  │
│    BWS CLI at startup          │
└────────────────────────────────┘
```

---

## Stage 1 — Continuous Integration (CI)

**Workflow file:** `.github/workflows/ci.yml`

**Trigger:** Push or PR to `main`/`staging` (excluding `docs/` paths). The
`docker` job runs only on push events and only when the `changes` filter
reports `build_and_deploy` (application or deployment inputs). Docs-only
pushes do not start CI at all; README/test-only or lint-only tooling changes run
CI but cannot reach the Docker or deploy jobs.

### Jobs

| Job | Purpose |
|-----|---------|
| `changes` | Detects whether application or deployment files changed (`dorny/paths-filter`) |
| `linter` | Runs pre-commit hooks (ruff, djlint, pyproject-fmt, django-upgrade, and file-integrity hooks) |
| `compose` | Guards against drift between the staging and production Compose files |
| `migrations` | Checks for missing migrations, runs `manage.py check`, migrates, and runs the full `pytest` suite |
| `typing` | Runs `mypy` over the repository |
| `docker` | Builds and pushes immutable images from `docker-bake.hcl` to GitHub Container Registry on push when `build_and_deploy` is true; depends on `linter`, `compose`, `migrations`, and `typing` |

The bake file defines only the deployed targets: `django`, `postgres` and `go`.
The legacy `docker-compose.production.yml` ingress stack has been retired.

The full `pytest` suite runs in the `migrations` job. The JUnit report is
uploaded as the `pytest-results` artifact on every run.

### Image tagging

All images are pushed to a single repository per component under
`ghcr.io/baldwinboy/`:

| Image | Tags |
|-------|------|
| `neuromancers-network` | `{sha}`, plus `latest`/`staging` for compatibility |
| `neuromancers-network-postgres` | `postgres-{tree-sha}`, `{sha}`, plus `latest`/`staging` for compatibility |
| `neuromancers-network-go` | `{sha}`, plus `latest`/`staging` for compatibility |

Deployments use **immutable tags**, not branch tags:

- `DOCKER_TAG` is the 40-character commit SHA.
- `POSTGRES_TAG` is a content tag derived from
  `compose/production/postgres` (`postgres-{git-tree-sha}`), so app-only
  deploys do not recreate the database container.

`docker-compose.coolify.yml` requires both variables:

```yaml
image: ghcr.io/baldwinboy/neuromancers-network:${DOCKER_TAG:?...}
image: ghcr.io/baldwinboy/neuromancers-network-postgres:${POSTGRES_TAG:?...}
```

The branch tags remain for rollback compatibility, but they are not used by
the deployment path.

### Image hygiene (BLD-1..4)

- Build graph: `docker-bake.hcl` with `django`, `postgres` and `go` targets.
- Build context: 6.76 MB on the first full build; 51.93 kB after Docker caching.
- Django image: 878 MB disk / 179 MB content.
- Django run stage: 6 added layers (WORKDIR, user/directories, apt, bws, scripts, app).
- Build time: 72.4 s cold, 33.6 s warm.
- Runtime image: `collectstatic` and `compilemessages` run in the build stage with
  `config.settings.build`; the runtime entrypoint waits for PostgreSQL with a
  bounded 90-second bash TCP loop. No `wait-for-it` or `gettext` in the runtime
  image.
- Runtime `/app` contains only application code, dependencies, static assets and
  seed sources.

---

---

## Image hygiene (BLD-5..7)

Pinned production base and sidecar images:

| Image | Pin |
|---|---|
| Python runtime | `python:3.14-slim-bookworm@sha256:3fe1a0b6c2d6b2ebb572906cdabeca75aeb558c0c17db5ffefbcf8094871c32b` |
| uv | `ghcr.io/astral-sh/uv:python3.14-bookworm-slim@sha256:7cf77f594be8042dab6daa9fe326f90962252268b4f120a7f5dccce4d947e6c1` |
| Bitwarden Secrets Manager | `ghcr.io/bitwarden/bws:2.1.0@sha256:3927158c53ac5a17d6cbe59fc3e1353e426f168bf246dbfe3668f6de5eaa107f` |
| PostgreSQL | `docker.io/postgres:19@sha256:4ea94de574c17f0372722806c949757050fbb1cd7648410fe45d6bba275cc00e` |
| Redis | `docker.io/redis:8.12@sha256:0bcd6f821eb9c2f05eb90b2442f3dde12785a76d006f57b1c524a2ced486ff96` |
| tsdproxy | `almeidapaulopt/tsdproxy:3.0.0-beta.4@sha256:2fb5f71a6571395c7bc0ef2d0762d25624d77c3d03c6749aa3b6ee219350eb81` |
| Gatus | `ghcr.io/twin/gatus:stable@sha256:085ed63da963728965d00a3c78aa6167e3bf135218485b893201758e079e8415` |
| cloudflared | `cloudflare/cloudflared:2026.12.0@sha256:cfe98613e211b393c5dd7dfd7adc4d302a16d87d7601b5f193edf343cc1e0254` |
| Red Hat curl | `registry.access.redhat.com/hi/curl:8.23.0@sha256:cc0ede0d605222e7086a8267759246b7c9bdfea0336ea777b7d7faeb43226e8b` |
| Red Hat Go | `registry.access.redhat.com/hi/go:1.27.4@sha256:a815db8caa85a05693b10f6f0bb16883960fd516074f3c060dde5dde20c92db1` |
| Red Hat runtime | `registry.access.redhat.com/hi/core-runtime:2.43@sha256:33539044661f70521596967ee6581b12cc49c30c9f93bf5c52b622d2e9aa8b01` |

The Go sidecar downloads the Tailwind CLI binaries and daisyUI plugin bundles
directly. These pins are maintained by `.github/workflows/update-pinned-artifacts.yml`
and must match in the local and production Dockerfiles.

<!-- pinned-artifacts:start -->
| Component | Version | SHA-256 |
|---|---|---|
| Tailwind CLI (linux-x64) | 4.3.5 | `e47695cee3f0d90623a91f3939b08bdee610eb5ad99340adff9d4145b284d6cc` |
| Tailwind CLI (linux-arm64) | 4.3.5 | `ffcd0d21dbd7c605dc12743ff0c0b47debc963c86b399674084c1c8f2c96ecad` |
| daisyUI plugin (`daisyui.mjs`) | 5.8.3 | `b1e758e7a719ca213ec51b2ebcc58678dd5b79a845b2853cb8a7426b53680762` |
| daisyUI theme plugin (`daisyui-theme.mjs`) | 5.8.3 | `e3dc6a029c5e98dadb1eb108aa7559dfc6dbe35b0334677093ce044f93e3197c` |
<!-- pinned-artifacts:end -->

Red Hat `hi/python` is Python 3.11 only, so the project stays on Debian slim
pinned by digest; the reason is documented rather than switching runtimes.

Runtime hardening (BLD-6): Django, Celery, Go and Gatus run read-only with
`cap_drop: ALL`, `no-new-privileges:true` and tmpfs for `/tmp` (and `/home/django`
where Bitwarden runs). The Go service mounts `/tmp` with `exec` because the
Tailwind CLI (Bun-compiled) extracts and mmaps its native lightningcss module
there. Postgres, Redis and tsdproxy are intentionally left writable where their
entrypoints require it.

Supply-chain gate (BLD-7): bake publishes provenance and SBOM attestations;
CI records build time, image size and layer count; Trivy reports HIGH/CRITICAL
findings for django, postgres and go and blocks fixable CRITICAL findings. The
Postgres policy uses `.trivyignore.yaml` to suppress only the scanner-reported
`CVE-2025-68121` finding in the upstream `gosu` binary; `workflow_run` deploys
verify registry manifest digests against `image-digests.json` before Ansible.

## Stage 2 — Continuous Deployment (CD)

**Workflow file:** `.github/workflows/deploy.yml`

**Trigger:** Successful completion of the `CI` workflow on `main` or
`staging` (`workflow_run` event). `workflow_run` uses the deploy workflow
from the default branch (`main`), so changes to `deploy.yml` only take effect
on staging after they reach `main`.

### Steps

1. **Gate** — Reads the triggering CI run and requires the `docker` job to
   have concluded `success`. If it was skipped or missing, the deployment
   job is skipped. This prevents a deploy without a new image.
2. **Checkout** — Checks out the exact commit SHA from CI.
3. **Postgres tag** — Computes `POSTGRES_TAG` from the target commit.
4. **Manifest gate** — Confirms the app `{sha}` image, postgres
   `postgres-{tree-sha}` image, and Go `{sha}` image exist in GHCR. Fails
   before Ansible if any is missing.
5. **Digest verification** — Downloads `image-digests.json` from the
   triggering CI run and verifies the registry digests for all three images.
   To keep rollback working, `workflow_dispatch` skips this step and relies
   on the manifest gate instead.
6. **Ansible install** — Installs Ansible.
7. **BWS CLI install** — Downloads the latest Bitwarden Secrets Manager
   CLI binary from GitHub releases.
8. **BWS validation** — Confirms `BWS_ACCESS_TOKEN` is set in GitHub
   environment secrets.
9. **Secret injection** — Uses `bws secret list` + `jq` to extract
   required secrets from Bitwarden. Masks and exports them as step
   outputs.
10. **Tailscale connect** — Joins the GitHub runner to the tailnet using
    OAuth credentials from Bitwarden.
11. **SSH key setup** — Writes the Hetzner SSH private key for Ansible
    connectivity.
12. **Ansible Galaxy install** — Installs required collections.
13. **Ansible playbook run** — Executes `infra/playbooks/site.yml` under
    `bws run` with `git_branch`, `git_commit_sha`, `git_repository`,
    `git_environment`, `postgres_tag`, `require_health_revision`, and
    `verify_source_sha`. After the Coolify deployment, Ansible polls
    `/api/ready` for up to ten minutes and fails the deploy unless bootstrap
    reports `ready`.

A `workflow_dispatch` entry point supports image-only rollback. It validates
the SHA, branch, and environment; checks the image manifests; and does not
require the Compose source revision to equal the rolled-back image SHA.

### Environment awareness

The deploy workflow maps branches to GitHub environments:

| Branch | GitHub Environment | `git_environment` var |
|--------|-------------------|----------------------|
| `main` | `production` | `production` |
| `staging` | `staging` | `staging` |

Each GitHub environment has its own `BWS_ACCESS_TOKEN` secret, allowing
separate Bitwarden projects for production and staging secrets.

---

## Stage 3 — Ansible orchestration

**Playbook:** `infra/playbooks/site.yml`

### Roles / imported playbooks

| Playbook | Function |
|----------|----------|
| `setup_coolify.yml` | Installs & configures Coolify, Tailscale, CrowdSec, Fail2Ban, UFW firewall |
| `deploy_application.yml` | Creates/updates the `neuromancers_network` application in Coolify via API |
| `schedule_maintenance.yml` | Sets up cron jobs (session cleanup, etc.) |

### Coolify API interaction

The `deploy_application.yml` playbook:

1. Validates the SHA, branch, environment, and postgres tag.
2. Checks Coolify API health and required tokens.
3. Lists and identifies the host server.
4. Creates the `neuromancers` project if missing.
5. Creates or reuses the `neuromancers` environment.
6. Creates or reuses the `neuromancers_network` application with
   `build_pack: dockercompose` pointing at the environment Compose file:
   `/docker-compose.coolify.production.yml` for production and
   `/docker-compose.coolify.yml` for staging.
7. PATCHes `git_branch`, `git_commit_sha`, `docker_compose_location`, and
   disables Coolify auto-deploy.
8. Pushes `BWS_ACCESS_TOKEN`, `DOCKER_TAG`, `POSTGRES_TAG`, `TS_APP_DOMAIN`,
   `TS_PAAS_DOMAIN`, `TAILSCALE_TAG`, `TS_OAUTH_CLIENT_ID`,
   `TS_OAUTH_CLIENT_SECRET` and `CANONICAL_DOMAIN` as Coolify env vars.
   Production also receives `CLOUDFLARE_TUNNEL_TOKEN`.
9. Triggers the deployment and asserts that Coolify returned a deployment UUID.
10. Verifies the Coolify source SHA, Compose location, running image tags, and
    `/api/health` revision after deployment. Production also asserts a running
    `cloudflared` container, a registered tunnel connection, and public health.

Coolify resolves the Compose file from `git_branch` (the branch head).
`git_commit_sha` is the deployed source commit when set: Ansible converges the
application record to the validated target SHA via the application PATCH, and
the post-deploy assertion verifies it. `git_commit_sha` does not choose the
Compose source; use `git_branch` for that. Do not PATCH `git_repository` to
control a deployment.

---

## Stage 4 — Coolify deployment

Coolify runs on the Hetzner VPS behind Tailscale (not publicly
accessible). It manages the Docker Compose stack defined in
`docker-compose.coolify.yml`. Production uses
`docker-compose.coolify.production.yml`, which is a full copy plus the
`cloudflared` service. CI fails if the files differ by anything else. The drift
guard removes Coolify's `exclude_from_hc` service extension from temporary
copies before rendering, because stock Docker Compose rejects that key.

### Stack services

| Service | Image | Function |
|---------|-------|----------|
| `tsdproxy` | `almeidapaulopt/tsdproxy:3.0.0-beta.4@sha256:2fb5f71a6571395c7bc0ef2d0762d25624d77c3d03c6749aa3b6ee219350eb81` | Tailscale proxy/VIP services for the stack |
| `go` | `ghcr.io/baldwinboy/neuromancers-network-go:${DOCKER_TAG}` | Internal Tailwind CSS compiler; `/healthz` and container healthcheck |
| `django` | `ghcr.io/baldwinboy/neuromancers-network:${DOCKER_TAG}` | Gunicorn WSGI server on port 5000 |
| `django-init` | `ghcr.io/baldwinboy/neuromancers-network:${DOCKER_TAG}` | One-shot async bootstrap: migrations, superuser, and seeds; excluded from Coolify health |
| `postgres` | `ghcr.io/baldwinboy/neuromancers-network-postgres:${POSTGRES_TAG}` | PostgreSQL 19 |
| `redis` | `docker.io/redis:8.12` | Message broker / cache |
| `celeryworker` | `ghcr.io/baldwinboy/neuromancers-network:${DOCKER_TAG}` | Celery async task worker; joins `go_internal` for snapshot freezes |
| `celerybeat` | `ghcr.io/baldwinboy/neuromancers-network:${DOCKER_TAG}` | Celery periodic task scheduler |
| `gatus` | `ghcr.io/twin/gatus:stable` | Uptime monitoring, status page and alerts |
| `cloudflared` | `cloudflare/cloudflared:2026.12.0@sha256:cfe98613e211b393c5dd7dfd7adc4d302a16d87d7601b5f193edf343cc1e0254` | Production-only Cloudflare Tunnel connector; no published ports |

`django-init` is a one-time Compose service with `exclude_from_hc: true`. It
starts alongside `django`, not before it. The service exits with the bootstrap
status so a failed run is visible, and because it has no restart policy the
stack remains available for inspection. The deployment is not considered
successful until Ansible polls `/api/ready` and observes
`{"status": "ready"}`. The `django` health check is an HTTP request to
`/api/health`; readiness is a separate deployment gate.

Docker Compose applications use the service-level `healthcheck` defined in
`docker-compose.coolify.yml`. The application-level `health_check_*` fields
sent by `deploy_application.yml` when creating the Coolify application are
ignored for Docker Compose applications.

### Runtime secret resolution

Ansible pushes `BWS_ACCESS_TOKEN`, `DOCKER_TAG`, `POSTGRES_TAG`,
`TS_APP_DOMAIN`, `TS_PAAS_DOMAIN`, `TAILSCALE_TAG`, `TS_OAUTH_CLIENT_ID`,
`TS_OAUTH_CLIENT_SECRET` and `CANONICAL_DOMAIN` to Coolify. Production also
receives `CLOUDFLARE_TUNNEL_TOKEN`.
All other runtime secrets must be **manually added** to the Coolify
application by a developer after first creation. The entrypoint re-execs under
`bws run`, so Bitwarden values override inherited values; `CANONICAL_DOMAIN` is
preserved explicitly from Coolify so staging uses `tailscale_app_domain`.

See [Operator Guide — First deployment](operator-guide.md#first-deployment)
for the manual setup procedure.

On subsequent deploys, Ansible refreshes secrets that already exist
in Coolify by matching keys from Bitwarden against the Coolify
environment variables.

---

## Stage 5 — Application startup

Both the `django` and `django-init` services use the same entrypoint:

1. Inject Bitwarden secrets via `bws run`.
2. Set `DATABASE_URL` from `POSTGRES_*` env vars.
3. Wait for PostgreSQL with a bounded 90-second shell TCP wait.
4. Execute the service command.

Web — `django`, command `/start`:

1. Gunicorn `config.wsgi`; static assets and compiled translations are baked
   into the image during the build stage.

Init — `django-init`, command `/start-init`, one-shot:

1. `manage.py bootstrap`, which runs:
   - `migrate` (non-interactive)
   - `seed_app` (all code-owned content, force-converged)
   - `ensure_superuser --require`
   - `validate_detail_pages(records=True)` (inside `seed_app`)
2. Writes bootstrap state and exits with the bootstrap exit status.

`django-init` is excluded from Coolify health. The web container becomes
healthy as soon as Gunicorn answers `/api/health`; readiness is checked by the
deployment gate, which polls `/api/ready` for up to ten minutes and fails the
deploy if bootstrap does not complete. Non-health traffic is gated until
bootstrap completes, and Celery worker/beat wait for completion.

The image is built with `GIT_COMMIT_SHA`. `/api/health` reports it and is
liveness-only:

```json
{"status": "ok", "revision": "<commit-sha>"}
```

`/api/ready` reports bootstrap state and returns `200` only when the bootstrap
is complete. After deployment Ansible verifies the source SHA, running image
tags, `/api/health` revision, and then `/api/ready` status before reporting
success.

On a fresh or restored-empty database, run the bootstrap synchronously once
before the first deployment. See
[Operator Guide — Fresh database exception](operator-guide.md#fresh-database-exception).

---

## Secrets architecture

```
GitHub Environments
  └── BWS_ACCESS_TOKEN (per env: production / staging)
        │
        ▼
Bitwarden Secrets Manager
  ├── Infrastructure secrets (Tailscale, Hetzner SSH, Coolify API)
  ├── Runtime secrets (DB creds, Redis URL, Django secret key, etc.)
  │     │
  │     ├── GitHub Actions CD (via bws secret list + jq)
  │     └── Developer manually adds to Coolify UI
  │           │
  │           ▼
  │         Coolify application env vars
  │           │
  │           ▼
  │         Application containers (receive secrets at startup)
  │
  └── BWS_ACCESS_TOKEN → pushed to Coolify by Ansible (along with DOCKER_TAG,
        POSTGRES_TAG, TS_*_DOMAIN, and TAILSCALE_TAG)
```

---

## Key architectural decisions

- **Single VPS + Coolify** rather than Kubernetes — appropriate for
  current scale and operational complexity.
- **Ansible over Terraform** for server state — simpler to bootstrap
  and maintain for a single host.
- **Bitwarden over GitHub Secrets** for most secrets — centralised
  secret management that works both in CI and at runtime.
- **Tailscale over public IP** for Coolify access — Coolify dashboard
  is not exposed to the internet.
- **Docker Compose over raw Docker** — declarative stack definition
  that Coolify understands natively.
