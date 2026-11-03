#!/usr/bin/env bash
# deploy/restore_test.sh - restore a dump into a scratch database and compare row counts
set -euo pipefail
cd "$(dirname "$0")/.."
DC=(docker compose -f deploy/docker-compose.prod.yml --env-file deploy/.env)
BACKUP_DIR="${BACKUP_DIR:-$HOME/backups}"
dumps=("$BACKUP_DIR"/knowledgehub-*.dump)   # names hold a UTC timestamp, so the last one is the newest
DUMP="${1:-${dumps[-1]}}"
[ -f "$DUMP" ] || { echo "no dump found: $DUMP" >&2; exit 1; }
SCRATCH=kh_restore_test

echo "restoring $DUMP into $SCRATCH"
"${DC[@]}" exec -T db dropdb -U kh --if-exists "$SCRATCH"
"${DC[@]}" exec -T db createdb -U kh "$SCRATCH"
"${DC[@]}" exec -T db pg_restore -U kh -d "$SCRATCH" --no-owner --exit-on-error < "$DUMP"

count() { "${DC[@]}" exec -T db psql -U kh -d "$1" -tAc "SELECT count(*) FROM $2"; }
status=0
for t in users knowledge_bases documents chunks conversations messages inventory.orders; do
  live=$(count knowledgehub "$t"); restored=$(count "$SCRATCH" "$t")
  if [ "$live" = "$restored" ]; then mark=OK; else mark=DIFF; status=1; fi
  printf '%-22s live=%-8s restored=%-8s %s\n' "$t" "$live" "$restored" "$mark"
done

if "${DC[@]}" exec -T db psql -U kh -d "$SCRATCH" -tAc \
    "SELECT (embedding <=> embedding) < 1e-6 FROM chunks WHERE embedding IS NOT NULL LIMIT 1" | grep -q t; then
  echo "vector query on restored chunks: OK"
else
  echo "vector query on restored chunks: FAILED"; status=1
fi

"${DC[@]}" exec -T db dropdb -U kh "$SCRATCH"
if [ "$status" -eq 0 ]; then echo "restore test PASSED"; else echo "restore test FAILED"; fi
exit "$status"
