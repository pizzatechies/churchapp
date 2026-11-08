#!/bin/bash
# Copy every church's records from Render (or any PostgreSQL database) into this server's Ecclesia.
#
# On the new server, after install.sh has finished:
#   cd /opt/ecclesia && sudo bash deploy/move-from-render.sh 'postgres://...'
# using Render's "External Database URL" (Render -> ecclesia-db -> Connect -> External).
#
# This REPLACES this server's records with the copy. A backup of what was here is kept first
# in /opt/ecclesia-backups. Logins, passwords, churches and the super admin come across too.
# Uploaded files (receipts, sermons) live in your file storage (e.g. Cloudflare R2), not the
# database: put the same S3_* settings in /opt/ecclesia/.env to keep using them.
set -euo pipefail

SOURCE="${1:-}"
if [ -z "$SOURCE" ]; then
  echo "Give the External Database URL from Render, in single quotes:" >&2
  echo "  sudo bash deploy/move-from-render.sh 'postgres://user:password@host/dbname'" >&2
  exit 1
fi
cd "$(dirname "$0")/.."
BACKUP_DIR=/opt/ecclesia-backups
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
DUMP=$(mktemp /tmp/ecclesia-move.XXXXXX.sql)
trap 'rm -f "$DUMP"' EXIT

echo "--- Checking the source database"
VERSION=$(docker run --rm --network host postgres:17-alpine psql "$SOURCE" -At -c "SHOW server_version_num")
MAJOR=$((VERSION / 10000))
echo "The source is PostgreSQL $MAJOR."

echo "--- Copying the records (a few minutes)"
# Use the source's own version of pg_dump, so every feature it uses is understood.
docker run --rm --network host "postgres:${MAJOR}-alpine" pg_dump --no-owner --no-privileges "$SOURCE" > "$DUMP"
echo "Copied $(du -h "$DUMP" | cut -f1)."

echo "--- Keeping a backup of this server's current records"
docker compose exec -T db pg_dump -U ecclesia ecclesia | gzip > "$BACKUP_DIR/before-move-$(date +%F-%H%M).sql.gz"

echo "--- Replacing this server's records with the copy"
docker compose stop admin members
docker compose exec -T db psql -U ecclesia -d postgres -q -c "DROP DATABASE IF EXISTS ecclesia WITH (FORCE)" -c "CREATE DATABASE ecclesia OWNER ecclesia"
# Settings a newer pg_dump writes that an older PostgreSQL doesn't know are reported and skipped.
docker compose exec -T db psql -U ecclesia -d ecclesia -q < "$DUMP" > /var/log/ecclesia-move.log 2>&1 || true
SKIPPED=$(grep -c 'ERROR' /var/log/ecclesia-move.log || true)
[ "$SKIPPED" -gt 0 ] && echo "$SKIPPED line(s) were skipped; usually harmless settings. Details: /var/log/ecclesia-move.log"

echo "--- Starting Ecclesia (it brings the copied records up to date)"
docker compose start admin members
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/healthz/ >/dev/null 2>&1 && curl -fsS http://127.0.0.1:8001/healthz/ >/dev/null 2>&1; then
    break
  fi
  sleep 5
done
curl -fsS http://127.0.0.1:8000/healthz/ && echo
CHURCHES=$(docker compose exec -T db psql -U ecclesia -d ecclesia -At -c "SELECT count(*) FROM tenants_church" 2>/dev/null || echo "?")
echo "Churches on this server now: $CHURCHES"
echo "=== Done. Sign in with the same usernames and passwords as on Render. Details: /var/log/ecclesia-move.log ==="
