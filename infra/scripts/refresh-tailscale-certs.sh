#!/usr/bin/env bash
# Renew the Tailscale certificate used by Coolify when it is about to expire.
#
# tailscale cert writes files to disk, so renewal is not automatic
# (https://tailscale.com/kb/1153/enabling-https). Certificates are valid for
# 90 days, so renew inside the final 24 hours. The cron entry in
# infra/playbooks/tasks/schedule_maintenance.yml runs every six hours; that
# keeps retries inside the window without requesting certificates more often
# than Let's Encrypt rate limits allow.
set -euo pipefail

CERT="/certs/paas/cert.pem"
KEY="/certs/paas/key.pem"
REFRESH_WITHIN_SECONDS=$((24 * 60 * 60))
MIN_REMAINING_AFTER_REFRESH=$((80 * 24 * 60 * 60))

log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*"; }

if ! command -v openssl >/dev/null 2>&1; then
    log "ERROR: openssl is required to read the certificate expiry"
    exit 1
fi

needs_refresh=true
if [[ -s "$CERT" ]]; then
    if enddate="$(openssl x509 -enddate -noout -in "$CERT" 2>/dev/null)"; then
        if expiry="$(date -d "${enddate#notAfter=}" +%s 2>/dev/null)"; then
            if (( expiry - $(date +%s) > REFRESH_WITHIN_SECONDS )); then
                needs_refresh=false
            fi
        else
            log "WARNING: certificate expiry is not parseable; renewing"
        fi
    else
        log "WARNING: certificate is unreadable; renewing"
    fi
fi

if [[ "$needs_refresh" == false ]]; then
    log "Certificate valid for more than 24 hours; nothing to do"
    exit 0
fi

if [[ -z "${TS_PAAS_DOMAIN:-}" ]]; then
    log "ERROR: TS_PAAS_DOMAIN is not set"
    exit 1
fi

if ! tailscale status >/dev/null 2>&1; then
    log "ERROR: tailscaled is not running"
    exit 1
fi

log "Requesting certificate for ${TS_PAAS_DOMAIN}"
tailscale cert --cert-file "$CERT" --key-file "$KEY" "$TS_PAAS_DOMAIN"

enddate="$(openssl x509 -enddate -noout -in "$CERT")"
expiry="$(date -d "${enddate#notAfter=}" +%s)"
if (( expiry - $(date +%s) < MIN_REMAINING_AFTER_REFRESH )); then
    log "ERROR: refreshed certificate expires too soon (${enddate#notAfter=})"
    exit 1
fi

log "Certificate refreshed; expires ${enddate#notAfter=}"
