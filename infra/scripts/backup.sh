#!/usr/bin/env bash
# ----------------------------------------------------------------------------
# Neuromancers Network — Database backup
#
# Scheduled by .github/workflows/backup.yml, which runs it through `bws run` so
# the AWS_* variables come from Bitwarden Secrets Manager.
# ----------------------------------------------------------------------------
set -euo pipefail

# ── Configuration ────────────────────────────────────────────────────────
: "${AWS_ENDPOINT_URL_S3:?AWS_ENDPOINT_URL_S3 is required}"
: "${AWS_S3_BUCKET_NAME:?AWS_S3_BUCKET_NAME is required}"
: "${AWS_ACCESS_KEY_ID:?AWS_ACCESS_KEY_ID is required}"
: "${AWS_SECRET_ACCESS_KEY:?AWS_SECRET_ACCESS_KEY is required}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
BACKUP_DIR="/opt/backups"
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"

if [[ ! "$RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
    echo "[$(date)] ERROR: RETENTION_DAYS must be a whole number of days." >&2
    exit 1
fi

if [[ -z "${AWS_DEFAULT_REGION:-}" && -n "${AWS_REGION:-}" ]]; then
    export AWS_DEFAULT_REGION="$AWS_REGION"
fi

if ! command -v aws >/dev/null 2>&1; then
    echo "[$(date)] ERROR: aws CLI not found." >&2
    exit 1
fi

# ── Locate the application database ──────────────────────────────────────
mapfile -t db_containers < <(
    docker ps --filter 'label=com.docker.compose.service=postgres' --format '{{.Names}}'
)
if (( ${#db_containers[@]} == 0 )); then
    echo "[$(date)] ERROR: no PostgreSQL container found." >&2
    exit 1
fi
if (( ${#db_containers[@]} > 1 )); then
    echo "[$(date)] ERROR: several PostgreSQL containers found: ${db_containers[*]}" >&2
    exit 1
fi
DB_CONTAINER="${db_containers[0]}"

mkdir -p "$BACKUP_DIR"
DUMP_TMP="$BACKUP_DIR/postgres-$TIMESTAMP.sql.partial"
DUMP_FILE="$BACKUP_DIR/postgres-$TIMESTAMP.sql"
trap 'rm -f "$DUMP_TMP"' EXIT

echo "[$(date)] Dumping database from container: $DB_CONTAINER"
# The role comes from the container's own POSTGRES_USER; the image creates it.
if ! docker exec "$DB_CONTAINER" sh -c 'test -n "$POSTGRES_USER" && pg_dumpall -U "$POSTGRES_USER"' > "$DUMP_TMP"; then
    echo "[$(date)] ERROR: pg_dumpall failed." >&2
    exit 1
fi

if [[ ! -s "$DUMP_TMP" ]]; then
    echo "[$(date)] ERROR: database dump is empty." >&2
    exit 1
fi

mv "$DUMP_TMP" "$DUMP_FILE"
gzip -f "$DUMP_FILE"
echo "[$(date)] Database dump complete: ${DUMP_FILE}.gz"

# ── Upload to S3 ─────────────────────────────────────────────────────────
echo "[$(date)] Uploading backups to s3://$AWS_S3_BUCKET_NAME/"
for file in "$BACKUP_DIR"/*"$TIMESTAMP"*.gz; do
    [[ -f "$file" ]] || continue
    aws --endpoint-url "$AWS_ENDPOINT_URL_S3" s3 cp "$file" "s3://$AWS_S3_BUCKET_NAME/" \
        --sse AES256 \
        --only-show-errors
done

# ── Retention ────────────────────────────────────────────────────────────
echo "[$(date)] Removing local backups older than $RETENTION_DAYS days..."
find "$BACKUP_DIR" -type f -mtime "+$RETENTION_DAYS" -delete

echo "[$(date)] Removing remote backups older than $RETENTION_DAYS days..."
cutoff="$(date -u -d "-${RETENTION_DAYS} days" +%Y-%m-%d)"
continuation=()
while :; do
    page="$(aws --endpoint-url "$AWS_ENDPOINT_URL_S3" s3api list-objects-v2 \
        --bucket "$AWS_S3_BUCKET_NAME" \
        "${continuation[@]}" \
        --query "{keys: Contents[?LastModified<='${cutoff}'].Key, next: NextContinuationToken}" \
        --output json)"
    while IFS= read -r key; do
        [[ -n "$key" ]] || continue
        aws --endpoint-url "$AWS_ENDPOINT_URL_S3" s3 rm \
            "s3://$AWS_S3_BUCKET_NAME/$key" --only-show-errors
    done < <(jq -r '.keys[]? // empty' <<<"$page")
    next_token="$(jq -r '.next // empty' <<<"$page")"
    if [[ -z "$next_token" ]]; then
        break
    fi
    continuation=(--continuation-token "$next_token")
done

echo "[$(date)] Backup job finished."
