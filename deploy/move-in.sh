#!/bin/bash
# Bring Ecclesia's records into this server: from another Ecclesia server, or from Render.
#
# On the NEW server, after install.sh has finished:
#
#   From another Ecclesia server (for example Oracle): run the line deploy/move-out.sh printed there,
#     cd /opt/ecclesia && sudo bash deploy/move-in.sh 'https://.../ecclesia.move' '<key>'
#   (or give the path of the package file instead of the link, if you copied it here yourself).
#
#   From Render (or any PostgreSQL database), with Render's "External Database URL"
#   (Render -> ecclesia-db -> Connect -> External):
#     cd /opt/ecclesia && sudo bash deploy/move-in.sh 'postgres://user:password@host/dbname'
#
#   From a backup in /opt/ecclesia-backups (to undo a move, or go back to a night's backup):
#     cd /opt/ecclesia && sudo bash deploy/move-in.sh /opt/ecclesia-backups/<file>.sql.gz
#
# This REPLACES this server's records with the copy. A backup of what was here is kept first
# in /opt/ecclesia-backups. Logins, passwords, churches and the super admin come across too.
set -euo pipefail

SOURCE="${1:-}"
KEY="${2:-}"
if [ -z "$SOURCE" ]; then
  echo "Give where the records come from, in single quotes:" >&2
  echo "  from another server: the line that deploy/move-out.sh printed there" >&2
  echo "  from Render:         sudo bash deploy/move-in.sh 'postgres://user:password@host/dbname'" >&2
  echo "  from a backup:       sudo bash deploy/move-in.sh /opt/ecclesia-backups/<file>.sql.gz" >&2
  exit 1
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "Run it with sudo:  sudo bash deploy/move-in.sh ..." >&2
  exit 1
fi
cd "$(dirname "$0")/.."
BACKUP_DIR=/opt/ecclesia-backups
LOG=/var/log/ecclesia-move.log
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
WORK=$(mktemp -d /var/tmp/ecclesia-move.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

case "$SOURCE" in
  postgres://*|postgresql://*)
    echo "--- Checking the source database"
    VERSION=$(docker run --rm --network host postgres:17-alpine psql "$SOURCE" -At -c "SHOW server_version_num")
    MAJOR=$((VERSION / 10000))
    echo "The source is PostgreSQL $MAJOR."
    echo "--- Copying the records (a few minutes)"
    # Use the source's own version of pg_dump, so every feature it uses is understood.
    docker run --rm --network host "postgres:${MAJOR}-alpine" pg_dump --no-owner --no-privileges "$SOURCE" | gzip > "$WORK/database.sql.gz"
    ;;
  *.sql.gz|*.sql)
    if [ ! -f "$SOURCE" ]; then
      echo "There is no file at $SOURCE" >&2
      exit 1
    fi
    echo "--- Using the backup $SOURCE"
    case "$SOURCE" in
      *.gz) cp "$SOURCE" "$WORK/database.sql.gz" ;;
      *) gzip -c "$SOURCE" > "$WORK/database.sql.gz" ;;
    esac
    ;;
  *)
    if [ -z "$KEY" ]; then
      echo "The key is missing: run the whole line that deploy/move-out.sh printed on the old server." >&2
      exit 1
    fi
    case "$SOURCE" in
      https://*|http://*)
        echo "--- Downloading the package"
        curl -fSL --retry 3 --progress-bar -o "$WORK/package" "$SOURCE"
        ;;
      *)
        if [ ! -f "$SOURCE" ]; then
          echo "There is no file at $SOURCE" >&2
          exit 1
        fi
        cp "$SOURCE" "$WORK/package"
        ;;
    esac
    echo "--- Unlocking the package"
    mkdir "$WORK/package.d"
    if ! gpg --batch --quiet --pinentry-mode loopback --no-symkey-cache --passphrase-fd 3 \
        --decrypt "$WORK/package" 3<<<"$KEY" 2>/dev/null | tar -C "$WORK/package.d" -xf - 2>/dev/null; then
      echo "The package could not be unlocked: check that the whole line was copied, key included." >&2
      exit 1
    fi
    rm -f "$WORK/package"
    if [ ! -f "$WORK/package.d/PACKAGE" ] || [ ! -f "$WORK/package.d/database.sql.gz" ]; then
      echo "That file is not an Ecclesia package from deploy/move-out.sh." >&2
      exit 1
    fi
    mv "$WORK/package.d/"* "$WORK/"
    ;;
esac
echo "Copied $(du -h "$WORK/database.sql.gz" | cut -f1) of records (compressed)."

echo "--- Keeping a backup of this server's current records"
docker compose exec -T db pg_dump -U ecclesia ecclesia | gzip > "$BACKUP_DIR/before-move-$(date +%F-%H%M).sql.gz"

echo "--- Replacing this server's records with the copy"
docker compose stop admin members
docker compose exec -T db psql -U ecclesia -d postgres -q -c "DROP DATABASE IF EXISTS ecclesia WITH (FORCE)" -c "CREATE DATABASE ecclesia OWNER ecclesia"
# Settings a newer pg_dump writes that an older PostgreSQL doesn't know are reported and skipped.
gunzip -c "$WORK/database.sql.gz" | docker compose exec -T db psql -U ecclesia -d ecclesia -q > "$LOG" 2>&1 || true
SKIPPED=$(grep -c 'ERROR' "$LOG" || true)
if [ "$SKIPPED" -gt 0 ]; then
  echo "$SKIPPED line(s) were skipped; usually harmless settings. Details: $LOG"
fi

if [ -f "$WORK/media.tar.gz" ]; then
  echo "--- Copying the uploaded files (receipts, sermons)"
  docker compose run --rm --no-deps -T --entrypoint tar admin -C /app/media -xzf - < "$WORK/media.tar.gz"
fi

if [ -s "$WORK/settings.env" ]; then
  echo "--- Copying the file storage, email and M-Pesa settings"
  umask 077
  while IFS= read -r line; do
    name=${line%%=*}
    # Only these settings move; this server keeps its own addresses, passwords and keys.
    [[ "$name" =~ ^(S3_[A-Z0-9_]*|EMAIL_[A-Z0-9_]*|DEFAULT_FROM_EMAIL|MPESA_[A-Z0-9_]*|MAX_UPLOAD_MB|SERMON_MAX_UPLOAD_MB|SESSION_HOURS|TIME_ZONE|ALWAYS_ON)$ ]] || continue
    if grep -q "^$name=" .env; then
      N="$name" L="$line" awk 'index($0, ENVIRON["N"] "=") == 1 { print ENVIRON["L"]; next } { print }' .env > .env.new
      mv .env.new .env
    else
      printf '%s\n' "$line" >> .env
    fi
  done < "$WORK/settings.env"
  chmod 600 .env
  umask 022
fi

echo "--- Starting Ecclesia (it brings the copied records up to date)"
docker compose up -d admin members
for _ in $(seq 1 60); do
  if curl -fsS http://127.0.0.1:8000/healthz/ >/dev/null 2>&1 && curl -fsS http://127.0.0.1:8001/healthz/ >/dev/null 2>&1; then
    break
  fi
  sleep 5
done
curl -fsS http://127.0.0.1:8000/healthz/ && echo
CHURCHES=$(docker compose exec -T db psql -U ecclesia -d ecclesia -At -c "SELECT count(*) FROM tenants_church" 2>/dev/null || echo "?")
echo "Churches on this server now: $CHURCHES"
echo "=== Done. Sign in with the same usernames and passwords as before. Details: $LOG ==="
