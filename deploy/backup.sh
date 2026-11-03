#!/usr/bin/env bash
# deploy/backup.sh - nightly logical backup of the KnowledgeHub database (custom format)
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

DC=(docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env)
BACKUP_DIR="${BACKUP_DIR:-$HOME/backups}"
KEEP_DAYS="${KEEP_DAYS:-7}"
mkdir -p "$BACKUP_DIR"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$BACKUP_DIR/knowledgehub-$stamp.dump"
tmp="$target.partial"
trap 'rm -f "$tmp"' ERR

"${DC[@]}" exec -T db pg_dump -U kh -d knowledgehub --format=custom > "$tmp"

# A custom-format dump starts with the bytes PGDMP; anything else is a failed backup.
if [ "$(head -c 5 "$tmp")" != "PGDMP" ]; then
  echo "$(date -u +%FT%TZ) backup FAILED: not a valid custom-format dump" >&2
  rm -f "$tmp"
  exit 1
fi

mv "$tmp" "$target"
find "$BACKUP_DIR" -name 'knowledgehub-*.dump' -type f -mtime +"$KEEP_DAYS" -delete
echo "$(date -u +%FT%TZ) backup ok $target $(du -h "$target" | cut -f1)"
