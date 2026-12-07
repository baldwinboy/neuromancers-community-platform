# Cloudflare Tunnel and authoritative DNS

This runbook covers the production ingress:

- Cloudflare is the authoritative DNS provider.
- IONOS remains the registrar and retains the rollback zone.
- `cloudflared` runs only in production from
  `docker-compose.coolify.production.yml`.
- The tunnel origin is `http://django:5000` on the private Compose network.
- Public `80`, `443` and `8080` are closed after the tunnel is verified.

The DNS move, tunnel creation and canonical `A`/`AAAA` record corrections are
manual Cloudflare/IONOS operations. They are not automated by this repository.

## Manual DNS and tunnel verification

Record the following evidence before deploying the connector:

```bash
dig +short NS CANONICAL_DOMAIN
dig +short A CANONICAL_DOMAIN
dig +short MX CANONICAL_DOMAIN
dig +short TXT CANONICAL_DOMAIN
```

Expected:

- `NS` returns only `*.ns.cloudflare.com.`
- `A` returns Cloudflare proxy addresses.
- `MX` and `TXT` still resolve.
- The Cloudflare zone is **Active** with the assigned nameserver pair.
- The tunnel identified by `CLOUDFLARE_TUNNEL_ID` has a public hostname
  `CANONICAL_DOMAIN → http://django:5000`.
- The canonical DNS record is a proxied CNAME to
  `<CLOUDFLARE_TUNNEL_ID>.cfargotunnel.com`, not an origin `A`/`AAAA`.
- **Always Use HTTPS** is enabled.
- Cloudflare Access, if used, excludes `/api/health`.

Before the connector is running, `https://CANONICAL_DOMAIN/api/health` may
return Cloudflare `521`/`1016`. That is expected.

## Deployment

The deploy selects the Compose file from `git_environment`:

- production: `/docker-compose.coolify.production.yml`
- staging: `/docker-compose.coolify.yml`

Production preflight requires:

- `CANONICAL_DOMAIN` — bare FQDN, no scheme or path.
- `CLOUDFLARE_TUNNEL_TOKEN` — runtime tunnel token.
- `CLOUDFLARE_TUNNEL_ID` — setup/verification only.
- Cloudflare nameservers for `CANONICAL_DOMAIN`.

`CLOUDFLARE_TUNNEL_TOKEN` and `CANONICAL_DOMAIN` are pushed to Coolify.
`CLOUDFLARE_TUNNEL_ID` and `IONOS_API_KEY` are not.

Staging derives `CANONICAL_DOMAIN` from `{{ tailscale_app_domain }}`. Do not
store `CANONICAL_DOMAIN` in the staging Bitwarden project: `bws run` overrides
inherited environment variables with Bitwarden secrets. The entrypoint
explicitly preserves the Coolify value for `CANONICAL_DOMAIN`.

## Verification

After a production deploy:

```bash
docker ps -q --filter "label=com.docker.compose.service=cloudflared"
docker logs --tail 200 <container-id> 2>&1 | grep "Registered tunnel connection"
curl -sSI https://CANONICAL_DOMAIN/api/health
curl -sSI https://CANONICAL_DOMAIN/
```

Expected:

- A `cloudflared` container is running.
- Its logs contain `Registered tunnel connection`.
- `/api/health` returns `200` and `{"status": "ok"}`.
- The home page does not redirect in a loop.
- `Strict-Transport-Security` is present.

Check `/api/ready` before treating the release as live. `/api/health` proves
Gunicorn is up; it does not prove the bootstrap and seeds completed.

## Visitor IPs

Production sets:

- `RATELIMIT_TRUSTED_PROXIES` to the private Compose ranges.
- `ALLAUTH_TRUSTED_CLIENT_IP_HEADER=CF-Connecting-IP`.

`django-smart-ratelimit` uses the trusted proxy chain for rate-limit keys,
IP bans and audit rows. `django-allauth` uses the Cloudflare-supplied
`CF-Connecting-IP` header for login/signup/reset rate limits.

The optional `django-smart-ratelimit` analytics rows (`RATELIMIT_LOG_EVENTS`)
are off by default. If enabled, that package records `REMOTE_ADDR`; do not use
those rows as visitor-IP evidence. Use the audit trail and the two-client
rate-limit check instead.

## Canonical Site record

`seed_brand_identity` owns the default Site identity:

- Django Site domain = `CANONICAL_DOMAIN`.
- Wagtail Site hostname = `CANONICAL_DOMAIN`.
- Wagtail Site port = `443` so `Site.root_url` is `https://...`.

Do not edit `neuromancers_network/contrib/sites/migrations/0003_set_site_domain_and_name.py`
to change the domain. It is an applied data migration; the seed reconciles the
record on every `seed_pages` run.

## Closing public web ports

After the tunnel has passed production verification, apply the firewall change.
The production allow list keeps only `22`, CrowdSec and the tailnet.

Verify against the **origin IP**, not the Cloudflare hostname:

```bash
ufw status numbered
nmap -Pn -p 80,443,8080 <ORIGIN_IP>
curl -sSI https://CANONICAL_DOMAIN/api/health
```

If `80` remains open because `ports_mappings: "80:5000"` publishes Django, stop
and escalate. Do not add ad-hoc iptables rules.

## Rollback

1. Reopen production `80`/`443` if the tunnel is unavailable.
2. Change the nameservers at IONOS back to the original IONOS pair.
3. Keep the IONOS zone and records; they are the rollback source of truth.
4. Disable or repoint the Cloudflare tunnel route.
5. Verify `dig +short NS CANONICAL_DOMAIN` and the origin health endpoint.

Record the time of the nameserver change and the expected TTL/propagation
window. Do not delete the IONOS zone.

## Troubleshooting

- **`521`/`1016`:** the tunnel route exists but no connector is registered.
  Check the `cloudflared` container and logs.
- **Redirect loop:** verify Cloudflare sends `X-Forwarded-Proto: https`. If it
  does not, add a Cloudflare request-header transform rule for the canonical
  host before treating the deploy as successful.
- **`403` from Cloudflare Access:** exclude `/api/health` from the Access
  application.
- **Tunnel cannot connect:** verify outbound port `7844` is allowed. QUIC uses
  UDP; `cloudflared` falls back to HTTP/2 over TCP.
- **Staging uses the production domain:** confirm `CANONICAL_DOMAIN` is not in
  the staging Bitwarden project and that Ansible pushed the Tailscale hostname
  to Coolify.
