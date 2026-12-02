#!/bin/bash
# Pack this server's Ecclesia to move it to a new server (for example from Oracle to AWS).
#
# On the OLD server:
#   cd /opt/ecclesia && sudo git pull && sudo bash deploy/move-out.sh
#
# It packs every church's records, the uploaded files (receipts, sermons) and the file-storage,
# email and M-Pesa settings into one locked (encrypted) package, and prints ONE LINE. Run that
# line on the NEW server once install.sh has finished there; it downloads and unlocks the package.
#
# The download link works for 3 hours, then the package is deleted. To delete it sooner:
#   sudo bash deploy/move-out.sh --stop
# Ecclesia keeps running here. Anything entered after packing is not in the package.
set -euo pipefail
cd "$(dirname "$0")/.."
APP_DIR=$(pwd)
OUT_DIR=/var/lib/ecclesia-move
CADDYFILE=/etc/caddy/Caddyfile
SAVED_CADDYFILE=/etc/caddy/Caddyfile.before-move
HOURS=3

stop_link() {
  systemctl stop ecclesia-move-stop.timer >/dev/null 2>&1 || true
  if [ -f "$SAVED_CADDYFILE" ]; then
    cp "$SAVED_CADDYFILE" "$CADDYFILE"
    rm -f "$SAVED_CADDYFILE"
    systemctl reload caddy || true
  fi
  rm -rf "$OUT_DIR"
}

if [ "${1:-}" = "--stop" ]; then
  stop_link
  echo "The package and its download link are deleted."
  exit 0
fi
if [ "$(id -u)" -ne 0 ]; then
  echo "Run it with sudo:  sudo bash deploy/move-out.sh" >&2
  exit 1
fi
stop_link  # an earlier package, if any

WORK=$(mktemp -d /var/tmp/ecclesia-pack.XXXXXX)
trap 'rm -rf "$WORK"' EXIT

echo "--- Copying the records"
docker compose exec -T db pg_dump -U ecclesia ecclesia | gzip > "$WORK/database.sql.gz"
echo "--- Copying the uploaded files"
docker compose exec -T admin tar -C /app/media -czf - . > "$WORK/media.tar.gz"
echo "--- Copying the file storage, email and M-Pesa settings"
grep -E '^(S3_[A-Z0-9_]*|EMAIL_[A-Z0-9_]*|DEFAULT_FROM_EMAIL|MPESA_[A-Z0-9_]*|MAX_UPLOAD_MB|SERMON_MAX_UPLOAD_MB|SESSION_HOURS|TIME_ZONE|ALWAYS_ON)=' .env > "$WORK/settings.env" || true
echo "ecclesia-move 1 $(date -u +%FT%TZ)" > "$WORK/PACKAGE"

echo "--- Locking the package"
KEY=$(openssl rand -hex 24)
TOKEN=$(openssl rand -hex 16)
mkdir -p "$OUT_DIR/$TOKEN"
chmod 711 "$OUT_DIR" "$OUT_DIR/$TOKEN"  # the web server can fetch the file but not list the folders
PACKAGE="$OUT_DIR/$TOKEN/ecclesia.move"
tar -C "$WORK" -cf - . | gpg --batch --quiet --yes --pinentry-mode loopback --no-symkey-cache \
  --passphrase-fd 3 --symmetric --cipher-algo AES256 --compress-algo none -o "$PACKAGE" 3<<<"$KEY"
chmod 644 "$PACKAGE"
SIZE=$(du -h "$PACKAGE" | cut -f1)

# Offer the package for download on this server's own HTTPS address, for a few hours.
LINK=""
ADMIN_DOMAIN=$(sed -n 's/^ALLOWED_HOSTS=//p' .env | cut -d, -f1)
if [ -n "$ADMIN_DOMAIN" ] && [ -f "$CADDYFILE" ] && grep -qxF "$ADMIN_DOMAIN {" "$CADDYFILE"; then
  cp "$CADDYFILE" "$SAVED_CADDYFILE"
  SITE="$ADMIN_DOMAIN {" awk '
    { print }
    $0 == ENVIRON["SITE"] {
      print "\thandle_path /ecclesia-move/* {"
      print "\t\troot * /var/lib/ecclesia-move"
      print "\t\tfile_server"
      print "\t}"
    }' "$SAVED_CADDYFILE" > "$CADDYFILE"
  if caddy validate --config "$CADDYFILE" --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy; then
    LINK="https://$ADMIN_DOMAIN/ecclesia-move/$TOKEN/ecclesia.move"
  else
    cp "$SAVED_CADDYFILE" "$CADDYFILE"
    rm -f "$SAVED_CADDYFILE"
    systemctl reload caddy || true
  fi
fi
systemctl reset-failed ecclesia-move-stop.timer ecclesia-move-stop.service >/dev/null 2>&1 || true
CLEANUP="is deleted from this server in $HOURS hours"
if ! systemd-run --quiet --unit=ecclesia-move-stop --on-active="${HOURS}h" /bin/bash "$APP_DIR/deploy/move-out.sh" --stop; then
  CLEANUP="stays on this server until you run: sudo bash deploy/move-out.sh --stop"
fi

echo
echo "=== Packed ($SIZE). The package is locked; the key is in the line below. Keep it private."
if [ -n "$LINK" ]; then
  echo "On the NEW server, after install.sh has finished there, run this one line:"
  echo
  echo "cd /opt/ecclesia && sudo bash deploy/move-in.sh '$LINK' '$KEY'"
  echo
  echo "The package $CLEANUP. Delete it sooner with: sudo bash deploy/move-out.sh --stop"
else
  echo "This server can't offer it as a download link, so copy the file to the new server yourself"
  echo "(for example with scp): $PACKAGE"
  echo "Then, on the NEW server, run (with the place you copied it to):"
  echo
  echo "cd /opt/ecclesia && sudo bash deploy/move-in.sh /home/ubuntu/ecclesia.move '$KEY'"
  echo
  echo "The package $CLEANUP."
fi
