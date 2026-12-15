# Operator Guide

## Deployment model

- `CI` is the gate.
- `Deploy Infrastructure` runs only from a successful `workflow_run` of `CI`.
- GitHub Actions joins Tailscale before reaching Coolify.
- Ansible owns host mutation.
- Coolify owns application deployment for the compose-native stack.
- Ansible pushes `BWS_ACCESS_TOKEN`, `DOCKER_TAG`, `POSTGRES_TAG`, `TS_APP_DOMAIN`, `TS_PAAS_DOMAIN`, `TAILSCALE_TAG`, `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_CLIENT_SECRET` and `CANONICAL_DOMAIN` to Coolify. Production also receives `CLOUDFLARE_TUNNEL_TOKEN`.
- `cloudflared` runs only in production from `docker-compose.coolify.production.yml`. Staging keeps `docker-compose.coolify.yml`.
- Developers manually add all other secrets from Bitwarden to the Coolify application after first creation.
- Coolify generates and persists `SERVICE_HEX_64_TAILWINDJIT`; it is not a Bitwarden secret.

## Updates

- Every deployment first runs `infra/playbooks/update.yml`: `apt` dist-upgrade
  (including the Docker Engine), CrowdSec hub and collections, Tailscale, and
  the Bitwarden CLI. Coolify itself is not updated from Ansible.
- When the update requires a reboot, the host is restarted before any
  application change and the workflow re-dispatches itself with
  `post_reboot=true`, so the deployment always lands on the updated host.
- Coolify updates itself from **Settings > Updates**. Enable
  **Automatic updates** and leave **Backup before update > Database backup**
  enabled; Coolify then pulls the release, backs up its instance database, and
  restarts. Ansible only reports when the running release is behind the latest
  stable release.
- PostgreSQL majors are excluded from Dependabot and refused by the deploy
  guard; see [Rollback Plan — PostgreSQL major upgrade](rollback-plan.md#postgresql-major-upgrade).

## Secret model

- Source of truth for infrastructure and runtime secrets is Bitwarden Secrets Manager.
- GitHub stores only `BWS_ACCESS_TOKEN` (the Bitwarden machine access token).
- Ansible pushes `BWS_ACCESS_TOKEN`, `DOCKER_TAG`, `POSTGRES_TAG`, `TS_APP_DOMAIN`, `TS_PAAS_DOMAIN`, `TAILSCALE_TAG`, `TS_OAUTH_CLIENT_ID`, `TS_OAUTH_CLIENT_SECRET` and `CANONICAL_DOMAIN` to Coolify during deployment. Production also receives `CLOUDFLARE_TUNNEL_TOKEN`.
- Staging derives `CANONICAL_DOMAIN` from `tailscale_app_domain`. Do not store `CANONICAL_DOMAIN` in the staging Bitwarden project; `bws run` overrides inherited environment variables.
- Coolify auto-deploy is disabled; the CI/CD path is the only deployment source.
- All other secrets must be manually added to the Coolify application by a developer.
- Ansible refreshes only Bitwarden keys that already exist as Coolify env vars (`deploy_application.yml` filters on existing keys); new keys must be added by a developer.
- Workflows must read secrets with `bws secret list` and filter by `.key`.
- There is no API in `bws` to fetch by key name directly. Use list + jq filtering.

## First deployment

After Ansible creates the Coolify application for the first time:

1. Log into the Coolify dashboard over Tailscale.
2. Navigate to the `neuromancers_network` application.
3. Go to the **Environment variables** tab.
4. Manually add all desired secrets from Bitwarden. These may be stub values initially.
5. Only secrets present in Coolify will be refreshed on subsequent Ansible deploys.
6. The application must be restarted after adding secrets (Coolify does this automatically on save).

This step cannot be automated because the set of secrets each developer wants is a manual decision.

### Fresh database exception

On a brand-new database, or after restoring an empty database, run the
production bootstrap synchronously once before the first normal deployment:

```bash
# From the directory containing the rendered Coolify Compose file.
docker compose run --rm django python manage.py bootstrap
```

If the rendered file still contains Coolify-only keys, run the same command from
the Coolify terminal or a Compose copy without those keys.

This is the same command the `django-init` service runs. Wait for exit code
`0` before deploying or enabling traffic. This ensures the schema, superuser,
and Wagtail page-tree seeds exist before the asynchronous init path is used.
Subsequent deployments use the normal async init path.

Use the direct `manage.py bootstrap` command for validation. The
`django-init` service exits non-zero when bootstrap fails and records the
failure in bootstrap state; the deployment gate's `/api/ready` check remains the
authoritative success signal.

## GitHub environments

Create two environments in GitHub:

- `production` for `main`
- `staging` for `staging`

Configure in the GitHub UI:

- Required reviewers for `production`
- Branch restriction so only `main` can deploy to `production`
- Branch restriction so only `staging` can deploy to `staging`
- `BWS_ACCESS_TOKEN` in each environment

## Required deploy-time secrets

GitHub environments must include:

- `BWS_ACCESS_TOKEN`

Bitwarden must include at least:

- `TS_OAUTH_CLIENT_ID`
- `TS_OAUTH_CLIENT_SECRET`
- `TAILSCALE_TAG`
- `HETZNER_SSH_HOST`
- `HETZNER_SSH_KNOWN_HOSTS` (pinned `known_hosts` line; see below)
- `HETZNER_SSH_PRIVATE_KEY`
- `HETZNER_SSH_USER`
- `HETZNER_SSH_PUBLIC_KEY`
- `COOLIFY_ADMIN_USERNAME`
- `COOLIFY_ADMIN_EMAIL`
- `COOLIFY_ADMIN_PASSWORD`
- `COOLIFY_ADMIN_TOKEN`
- `CANONICAL_DOMAIN` (production)
- `CLOUDFLARE_TUNNEL_TOKEN` (production)
- `CLOUDFLARE_TUNNEL_ID` (production setup/verification)
- The runtime application keys listed in [Coolify Env Mapping](../infra/coolify-env-mapping.md)

`HETZNER_SSH_PUBLIC_KEY` is used during first-time host setup and when Coolify's
host server is unreachable; it is not part of the deploy preflight key list in
`deploy.yml`.

`HETZNER_SSH_KNOWN_HOSTS` is the pinned host key used by Ansible. It must be the
`known_hosts` line for the exact `HETZNER_SSH_HOST` value, for example the output
of `ssh-keyscan -t ed25519 <host>`. Both `deploy.yml` and `backup.yml` write it
to `~/.ssh/known_hosts` and leave host key checking enabled; a missing or stale
line fails the run instead of silently trusting a new key. After an intentional
host rebuild, update the secret from the new host's console.

Coolify must receive:

- `BWS_ACCESS_TOKEN`
- `DOCKER_TAG` (deployed commit SHA)
- `POSTGRES_TAG` (postgres content tag)
- `TS_APP_DOMAIN`
- `TS_PAAS_DOMAIN`
- `TAILSCALE_TAG`
- `TS_OAUTH_CLIENT_ID`
- `TS_OAUTH_CLIENT_SECRET`
- `CANONICAL_DOMAIN` (staging uses `tailscale_app_domain`)
- `CLOUDFLARE_TUNNEL_TOKEN` (production only)

## Bitwarden CLI behavior and usage

- `bws secret list` returns a JSON array of objects with `key` and `value`.
- To execute a command with all secrets injected, use `bws run -- '<command>'`.
- To extract a specific subset by key, filter from `bws secret list` output.
- The application entrypoint re-execs under `bws run`, so Bitwarden values override inherited Coolify values. `CANONICAL_DOMAIN` is explicitly preserved from Coolify so staging uses `tailscale_app_domain`.
- `WAGTAILADMIN_NOTIFICATION_FROM_EMAIL` only needs to exist in Bitwarden; no Coolify entry is required.

Example extraction pattern:

```bash
bws secret list \
	| jq -r '.[] | select(.key=="HETZNER_SSH_USER") | .value'
```

## Tailscale setup

- The Hetzner host and GitHub Actions both join the tailnet using the single `TAILSCALE_TAG` secret (e.g. `tag:staging-coolify-ci`).
- Coolify must be addressed by Tailscale IP or MagicDNS hostname.
- Do not expose the Coolify dashboard or API to the public internet.
- Do not enable Tailscale Funnel for Coolify.

## Allowed operator actions

- Merge to `main` or `staging` after review.
- Trigger or re-run the GitHub deploy workflow.
- Reach Coolify over Tailscale for read-only inspection or emergency admin actions.
- Rotate GitHub environment secrets.
- Rotate Coolify API credentials.
- Rotate Tailscale credentials.
- Run the Ansible playbook from CI as the canonical reconciliation path.

## Forbidden operator actions

- Do not make ad hoc host changes over SSH as the normal path.
- Do not edit live application secrets manually in Coolify unless handling an incident.
- Do not expose Coolify publicly.
- Do not store live credentials in tracked `.env` files.

## How to reach Coolify

1. Join the tailnet with an approved operator device.
2. Open the private Coolify hostname or Tailscale IP from `COOLIFY_API_URL`.
3. Confirm the public probe URL still fails from outside the tailnet.

## Monitoring (Gatus)

- Uptime monitoring and the health dashboard run as the `gatus` service in the Coolify stack.
- Gatus is reachable only over the tailnet at `https://<stage>-monitor.<tailnet>.ts.net` (the tsdproxy `-monitor` VIP); it is never exposed publicly.
- Checks cover the Django health endpoint, PostgreSQL, the Django app over the tailnet VIP (including certificate expiry) and the Coolify API.
- The `django-ready` check reflects bootstrap readiness and alerts Discord after ten consecutive failures.
- Alerts are delivered to Discord via `GATUS_DISCORD_WEBHOOK_URL`, which must be manually added to the Coolify application environment.
- Uptime history is persisted in the `gatus-data` volume.

## Coolify lockdown (tailnet-only)

The Coolify control plane is private to the tailnet:

- Ansible (`tasks/configure_firewall.yml`) never opens ports `8000`
  (dashboard/API), `6001` (real-time) or `6002` (terminal) to the public
  internet, and deletes any legacy public allow rules on every run.
- The Serve hostname (`https://<stage>-paas.<tailnet>.ts.net`) proxies only
  these paths:

  | Path | Upstream |
  |------|----------|
  | `/` | `localhost:8000` |
  | `/app` | `127.0.0.1:6001/app` |
  | `/apps` | `127.0.0.1:6001/apps` |
  | `/terminal/ws` | `127.0.0.1:6002/terminal/ws` |

- Ports `6001` and `6002` are not exposed directly by the Serve hostname.
  They remain reachable over `tailscale0` only for the direct-IP fallback used
  by Coolify when Serve path routing is unavailable. The direct-IP form is
  `http://<tailscale-ip>:8000`, with `:6001` and `:6002` for the real-time and
  terminal endpoints.
- Docker publishes these ports through the FORWARD chain, so Ansible adds
  matching `ufw route` rules scoped to `tailscale0`, on top of the
  `ufw-docker` default-deny for public traffic.
- Keep the `ufw route` rules for `6001` and `6002`; they are required for the
  direct-IP fallback. Do not expose any of these ports publicly.

Complete the following instance hardening once, in the Coolify UI:

1. **Settings → Configuration → Advanced**: enable API access only if
   needed and set **Allowed IPs for API Access** to `100.64.0.0/10`
   (the Tailscale CGNAT range).
2. **Settings → Authentication**: disable **Registration Allowed**.
3. Enable two-factor authentication for every account with elevated access.
4. Confirm the dashboard is not reachable from outside the tailnet:
   `curl -m 5 http://<public-ip>:8000/api/v1/health` must fail, while
   `curl http://<tailscale-ip>:8000/api/v1/health` returns `200`.

## Normal deployment flow

1. Push reviewed changes to `main` or `staging`.
2. Wait for `CI` to pass.
3. Confirm `Deploy Infrastructure` starts automatically.
4. Confirm Ansible converge succeeds.
5. Confirm the Coolify application has the secrets needed for runtime (added manually after first deploy).
6. Confirm the Coolify deployment finishes successfully. This proves the web
   container started, not that migrations and seeds completed.
7. Confirm the app health endpoint (`/api/health`) returns `200`.
8. Confirm the deploy job reached the readiness gate. It fails unless
   `/api/ready` returns `{"status": "ready"}`; if it failed, inspect the
   `django-init` logs and bootstrap state.

## Async bootstrap (migrations and seeds)

Production bootstrap runs in the one-shot `django-init` Compose service, not in
the web container. Static assets are collected during the image build, so the
`django` service starts Gunicorn directly; migrations, `seed_app`, and
`ensure_superuser --require` run concurrently in `django-init`. The init service is
excluded from Coolify health.

Consequences:

- `/api/health` and the Compose health check prove only that Gunicorn is up.
  They do **not** prove that migrations or seeds completed.
- A deployment can finish while `django-init` is still running, but the deploy
  job does not report success until `/api/ready` returns `ready`.
- A failed `django-init` records the failure in bootstrap state and logs it.
  The one-shot service exits non-zero so the failure is visible; because it has
  no restart policy, the stack remains available for inspection and the Ansible
  readiness gate fails the deployment.
- Non-health traffic is gated with `503` until the full bootstrap completes, so
  users do not see partially migrated or partially seeded content.
- Celery worker and beat wait for bootstrap completion before starting. They
  remain blocked and log while bootstrap is incomplete; they do not start
  against a partial schema.
- Container-level failures such as an image pull failure, OOM kill, or secret
  injection failure can also fail the deployment.

Check after every deployment:

1. Open the Coolify deployment logs or the `django-init` container logs.
2. Confirm `django-init` exited `0` and all seeds completed.
3. Confirm `/api/ready` reports `ready` before treating the release as live.
4. If init failed, fix the cause and rerun the bootstrap command in a one-off
   `django` container. The running web gate and Celery wait observe the state
   change without a redeploy.

## Bootstrap snapshot

The public `/status/` page is admin-authored and frozen into the private bucket
when published. The freeze task runs in Celery; publishing never fails because
the sidecar or S3 is unavailable.

- `manage.py freeze_bootstrap_page` rebuilds the latest live page.
- `manage.py freeze_bootstrap_page --page-id <id>` rebuilds a specific page.
- `manage.py freeze_bootstrap_page --status` prints the page, timestamp and
  stored object metadata without rebuilding.
- The renderer keeps only text-safe blocks (`header`, `text`, `rich_text`,
  `list`, `link_list`, `divider`). Feeds, calendars, actions, reusable content,
  images, embeds, cards and form inputs are silently omitted.
- Images, embeds, forms, scripts, buttons or external URLs at the top level are
  omitted with their block. The same content inside a retained nested block
  causes validation to fail; the previous snapshot and timestamp stay in place.
- The Celery worker must be on the `go_internal` network and receive
  `TAILWIND_CSS_API` so freezes can reach the sidecar.

A running web process caches a `COMPLETE` bootstrap state indefinitely. To
simulate `MIGRATING` after a completed deployment, write the state and restart
the web container.

## Deployment Workflow

The deployment pipeline is a hybrid of automated Ansible provisioning and
manual Coolify platform configuration. The complete flow:

### Step 1 — Ansible: Infrastructure Provisioning (automated)
Playbook `setup_coolify.yml` installs and configures:
- Coolify (PaaS dashboard)
- Tailscale (private networking)
- CrowdSec (WAF / IPS)
- Fail2Ban with SSH hardening
- UFW firewall rules
- SSH key generation for Coolify host server

### Step 2 — Developer: Enable Coolify API (manual)
1. Log into Coolify dashboard over Tailscale
2. Go to Settings → API → enable the API
3. Copy the API token shown on-screen
4. Store it in Bitwarden Secrets Manager as `COOLIFY_ADMIN_TOKEN`
   (This step CANNOT be automated — Coolify requires interactive login)

### Step 3 — Ansible: Server Reachability (automated)
Task file `configure_coolify_api.yml` (imported by `setup_coolify.yml`):
- Verifies Coolify API health
- Generates an ed25519 SSH key for the Coolify host
- Registers the key with Coolify via the API
- Validates the host server is reachable from Coolify

### Step 4 — Developer: Enable Traefik Access Logs for CrowdSec (manual)
1. In Coolify, navigate to the Traefik proxy service
2. Under the `command` field, append:
```
- '--accesslog=true'
- '--accesslog.format=json'
```
3. Under `labels`, append:
```
- crowdsec.enable=true
- crowdsec.labels.type=traefik
```
4. Under `ports`, remove port `8080`.

(This CANNOT be automated initially, as the compose file will not be available until everything is valid)

### Step 5 — Developer: Store the Coolify API token
1. The API token created in Step 2 is stored in Bitwarden as
   `COOLIFY_ADMIN_TOKEN`.
2. `deploy_application.yml` and `configure_coolify_api.yml` read that
   token; no separate deploy-only token is used.

### Summary Diagram
[Ansible] → installs Coolify + Tailscale + CrowdSec + Fail2Ban
 ↓
[Manual] → enable Coolify API, copy token
 ↓
[Ansible] → SSH key generation, server reachability validation
 ↓
[Manual] → configure Traefik access logs for CrowdSec
 ↓
[Ansible] → deploy_application.yml: project / env / app creation

## Help content on deploy

Production seeds run in the `django-init` service via `manage.py bootstrap`,
not in the production web `/start`. Local development seeds remain in
`compose/local/django/start`.

Every production deploy runs `manage.py bootstrap`, which applies migrations
and runs `seed_app` before `ensure_superuser --require`. `seed_app` converges
the code-owned themes, pages, forms, feeds, menus, error pages, cookies, auth
pages, help rows, Dashboard body and email templates, then validates detail
pages. Admin edits to overwritten content are lost on deploy; author lasting
changes in the YAML/code and merge via the normal review process. A failed init
exits non-zero, records the failure in bootstrap state, and fails the
deployment at the readiness gate; confirm the init logs before assuming content
was refreshed.
