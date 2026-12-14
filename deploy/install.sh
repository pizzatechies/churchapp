#!/bin/bash
# Ecclesia: one-step server setup for Ubuntu 24.04 (Oracle Cloud, AWS Lightsail or EC2, or any VPS).
#
# Paste this whole file into "Initialization script" when you create the server
# (see deploy/ORACLE.md), or run it on the server with:  sudo bash install.sh  (see deploy/AWS.md).
# Running it again is safe: it keeps the records and updates the web addresses if they changed.
#
# It installs Docker and Caddy, downloads Ecclesia, starts both apps with their own
# PostgreSQL database, turns on HTTPS, opens the firewall and schedules nightly backups.
# Progress is logged to /var/log/ecclesia-install.log; when it finishes, the addresses
# are in /root/ecclesia-READY.txt and at http://<server IP>/.

# ---- Change these before you use the script ------------------------------------
# Keep the single quotes around each value, and don't use ' inside a value.
CHURCH_NAME='LifeSource Church'
CHURCH_COUNTRY='KE'                     # KE = Kenya (KSh, Kenyan payroll). Two-letter code.
ADMIN_USERNAME='admin'
# Change this! At least 8 characters: letters, numbers and . _ ! @ % + = , : - (no spaces).
ADMIN_PASSWORD='Choose-A-Long-Password'
ADMIN_EMAIL='pizzatechies@gmail.com'
# Your own web addresses, if you have them (point both at the server's IP first).
# Leave empty to use free addresses made from the server's IP, e.g. admin.203-0-113-5.sslip.io
ADMIN_DOMAIN=''
MEMBERS_DOMAIN=''
# DEMO='yes' loads the sample church with one-click demo logins and resets it every
# night, for showing Ecclesia to visitors. Never use it for a real church.
DEMO='no'
# Off-server backups (optional): an Amazon S3 bucket that gets a copy of every nightly backup.
# On AWS, give the server an IAM role that may write to the bucket (see deploy/AWS.md, "Backups"),
# then put the bucket's name and region here, e.g. 'lifesource-backups' and 'eu-north-1'.
# Once set, it's remembered: later runs can leave these empty.
BACKUP_S3_BUCKET=''
BACKUP_S3_REGION=''
REPO='https://github.com/pizzatechies/churchapp.git'
# ---------------------------------------------------------------------------------

set -euo pipefail
exec > >(tee -a /var/log/ecclesia-install.log) 2>&1
echo "=== Ecclesia install started $(date -u) ==="
export DEBIAN_FRONTEND=noninteractive
export HOME="${HOME:-/root}"
APP_DIR=/opt/ecclesia
BACKUP_DIR=/opt/ecclesia-backups
APT="apt-get -o DPkg::Lock::Timeout=900 -y -q"

if ! [[ "$ADMIN_PASSWORD" =~ ^[A-Za-z0-9._!@%+=,:-]{8,}$ ]]; then
  echo "ADMIN_PASSWORD must be at least 8 characters, using only letters, numbers and . _ ! @ % + = , : -" >&2
  exit 1
fi

# Small servers (such as Oracle's free 1 GB VM.Standard.E2.1.Micro, or a 1 or 2 GB
# Lightsail server) get swap space and fewer workers, so the database and both apps fit.
MEM_MB=$(awk '/^MemTotal/ {print int($2 / 1024)}' /proc/meminfo)
WORKERS=3
if [ "$MEM_MB" -lt 1500 ]; then
  WORKERS=1
elif [ "$MEM_MB" -lt 3000 ]; then
  WORKERS=2
fi
if [ "$MEM_MB" -lt 3000 ]; then
  if ! swapon --show=NAME --noheadings | grep -q .; then
    echo "--- Adding 2 GB of swap space (this server has ${MEM_MB} MB of memory)"
    fallocate -l 2G /swapfile
    chmod 600 /swapfile
    mkswap /swapfile
    swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  fi
fi

echo "--- Installing Docker, Caddy and Git"
$APT update
$APT install ca-certificates curl git openssl caddy
if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi
systemctl enable --now docker

echo "--- Opening ports 80 and 443"
# Oracle's Ubuntu images block everything but SSH in iptables, as well as in the cloud firewall.
if iptables -S INPUT 2>/dev/null | grep -q -- "-j REJECT"; then
  for port in 443 80; do
    iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null || iptables -I INPUT -p tcp --dport "$port" -j ACCEPT
  done
  if command -v netfilter-persistent >/dev/null; then netfilter-persistent save; fi
fi
if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow 80/tcp
  ufw allow 443/tcp
fi

# The church's own address name, from its name: "LifeSource Church" -> /church/lifesource/
CHURCH_SLUG=$(printf '%s' "$CHURCH_NAME" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/^-+//; s/-+$//; s/-church$//' | cut -c1-40)
CHURCH_SLUG=${CHURCH_SLUG:-main}

echo "--- Working out the web addresses"
IP=$(curl -fsS --max-time 15 https://api.ipify.org || curl -fsS --max-time 15 https://ifconfig.me)
if [ -z "$ADMIN_DOMAIN" ]; then ADMIN_DOMAIN="admin.${IP//./-}.sslip.io"; fi
if [ -z "$MEMBERS_DOMAIN" ]; then MEMBERS_DOMAIN="members.${IP//./-}.sslip.io"; fi
echo "Server IP: $IP"
echo "Ecclesia Admin:   https://$ADMIN_DOMAIN"
echo "Ecclesia Connect: https://$MEMBERS_DOMAIN"

echo "--- Downloading Ecclesia"
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull --ff-only
else
  git clone --depth 1 "$REPO" "$APP_DIR"
fi
cd "$APP_DIR"

FIRST_INSTALL=no
if [ ! -f .env ]; then
  FIRST_INSTALL=yes
  echo "--- Writing settings (.env)"
  umask 077
  cat > .env <<EOF
SECRET_KEY=$(openssl rand -hex 32)
DEBUG=0
ALLOWED_HOSTS=$ADMIN_DOMAIN,$MEMBERS_DOMAIN,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://$ADMIN_DOMAIN,https://$MEMBERS_DOMAIN
POSTGRES_DB=ecclesia
POSTGRES_USER=ecclesia
POSTGRES_PASSWORD=$(openssl rand -hex 24)
CHURCH_COUNTRY=$CHURCH_COUNTRY
ECCLESIA_DEFAULT_CHURCH=$CHURCH_SLUG
CHURCH_NAME=$CHURCH_NAME
ADMIN_USERNAME=$ADMIN_USERNAME
ADMIN_PASSWORD=$ADMIN_PASSWORD
ADMIN_EMAIL=$ADMIN_EMAIL
TIME_ZONE=Africa/Nairobi
SECURE_COOKIES=1
WEB_CONCURRENCY=$WORKERS
EOF
  if [ "$DEMO" = "yes" ]; then
    echo "ECCLESIA_DEMO_MODE=1" >> .env
  fi
  umask 022
else
  # Run again: keep the settings, but follow a new IP address or your own domain.
  # Anything added after the first two addresses (such as a church's own domain) is kept.
  OLD_HOSTS=$(sed -n 's/^ALLOWED_HOSTS=//p' .env | cut -d, -f3-)
  OLD_ORIGINS=$(sed -n 's/^CSRF_TRUSTED_ORIGINS=//p' .env | cut -d, -f3-)
  NEW_HOSTS="$ADMIN_DOMAIN,$MEMBERS_DOMAIN${OLD_HOSTS:+,$OLD_HOSTS}"
  NEW_ORIGINS="https://$ADMIN_DOMAIN,https://$MEMBERS_DOMAIN${OLD_ORIGINS:+,$OLD_ORIGINS}"
  sed -i "s|^ALLOWED_HOSTS=.*|ALLOWED_HOSTS=$NEW_HOSTS|; s|^CSRF_TRUSTED_ORIGINS=.*|CSRF_TRUSTED_ORIGINS=$NEW_ORIGINS|" .env
fi
# The server's IP and main addresses: the console shows them, and churches point their own addresses at the IP.
set_env() { if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi; }
set_env SERVER_IP "$IP"
set_env ADMIN_APP_URL "https://$ADMIN_DOMAIN"
set_env MEMBERS_APP_URL "https://$MEMBERS_DOMAIN"
if [ -n "$BACKUP_S3_BUCKET" ]; then
  set_env BACKUP_S3_BUCKET "$BACKUP_S3_BUCKET"
  set_env BACKUP_S3_REGION "$BACKUP_S3_REGION"
fi

echo "--- Building and starting Ecclesia (this takes a few minutes the first time)"
docker compose up -d --build

echo "--- Waiting for Ecclesia to answer"
for _ in $(seq 1 120); do
  if curl -fsS http://127.0.0.1:8000/healthz/ >/dev/null 2>&1 && curl -fsS http://127.0.0.1:8001/healthz/ >/dev/null 2>&1; then
    break
  fi
  sleep 5
done
curl -fsS http://127.0.0.1:8000/healthz/ && echo

if [ "$FIRST_INSTALL" = "yes" ] && [ "$DEMO" != "yes" ]; then
  docker compose exec -T admin python manage.py setup_church --name "$CHURCH_NAME"
fi

echo "--- Turning on HTTPS"
# Churches' own web addresses (added in the super admin console) are kept in their own file.
DOMAINS_CONF=/etc/caddy/ecclesia-domains.caddy
[ -f "$DOMAINS_CONF" ] || echo "# Churches' own web addresses. Written by /usr/local/bin/ecclesia-domains." > "$DOMAINS_CONF"
cat > /etc/caddy/Caddyfile <<EOF
$ADMIN_DOMAIN {
	encode gzip
	reverse_proxy 127.0.0.1:8000
}

$MEMBERS_DOMAIN {
	encode gzip
	reverse_proxy 127.0.0.1:8001
}

http://$IP {
	respond "Ecclesia is running.
Office app (Ecclesia Admin):    https://$ADMIN_DOMAIN
Members app (Ecclesia Connect): https://$MEMBERS_DOMAIN
" 200
}

import $DOMAINS_CONF
EOF
systemctl enable caddy
systemctl restart caddy

echo "--- Setting up churches' own web addresses"
# Every 2 minutes: check the own addresses added in the console, then let Caddy serve
# (and get HTTPS certificates for) those whose DNS points here.
cat > /usr/local/bin/ecclesia-domains <<'SCRIPT'
#!/bin/bash
# Keeps churches' own web addresses (added in the super admin console) working over HTTPS.
# cron runs it every 2 minutes (/etc/cron.d/ecclesia); it's safe to run by hand.
# What it found: /var/log/ecclesia-domains.log
set -uo pipefail
APP_DIR=/opt/ecclesia
CONF=/etc/caddy/ecclesia-domains.caddy
LOG=/var/log/ecclesia-domains.log
cd "$APP_DIR" || exit 0
IP=$(sed -n 's/^SERVER_IP=//p' .env)
# Addresses Caddy already serves that answer over HTTPS.
ACTIVE=""
for d in $(sed -n 's/^\([a-z0-9.-]*\) {$/\1/p' "$CONF" 2>/dev/null); do
  if curl -fsS -o /dev/null --max-time 10 --resolve "$d:443:127.0.0.1" "https://$d/healthz/" 2>/dev/null; then
    ACTIVE="$ACTIVE,$d"
  fi
done
NEW=$(mktemp)
OLD=$(mktemp)
trap 'rm -f "$NEW" "$OLD"' EXIT
docker compose exec -T admin python manage.py church_domains --caddy --server-ip "$IP" --active "${ACTIVE#,}" > "$NEW" 2> "$LOG" || exit 0
[ -s "$NEW" ] || exit 0
cmp -s "$NEW" "$CONF" && exit 0
cp "$CONF" "$OLD" 2>/dev/null || true
install -m 644 "$NEW" "$CONF"
if ! { caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null 2>&1 && systemctl reload caddy; }; then
  install -m 644 "$OLD" "$CONF"
  systemctl reload caddy || true
  echo "$(date -u): Caddy refused the new settings, so the previous ones were kept." >> "$LOG"
fi
SCRIPT
chmod 755 /usr/local/bin/ecclesia-domains
/usr/local/bin/ecclesia-domains || true

echo "--- Scheduling nightly backups"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
cat > /usr/local/bin/ecclesia-backup <<'SCRIPT'
#!/bin/bash
# Backs up Ecclesia: the database (every church's records) and the uploaded files (photos,
# posters, sermons, receipts, logos). cron runs it every night at 02:30 (/etc/cron.d/ecclesia);
# it's safe to run by hand any time:  sudo ecclesia-backup
#
#   /opt/ecclesia-backups/ecclesia-<date>.sql.gz   the database, one per night, kept 14 days
#   /opt/ecclesia-backups/media/                   the uploaded files, brought up to date each night
#
# With BACKUP_S3_BUCKET in /opt/ecclesia/.env, both are also copied to that S3 bucket, using the
# server's IAM role (no keys are kept on the server). What happened: /var/log/ecclesia-backup.log
set -uo pipefail
APP_DIR=/opt/ecclesia
BACKUP_DIR=/opt/ecclesia-backups
LOG=/var/log/ecclesia-backup.log
cd "$APP_DIR" || exit 1
exec >> "$LOG" 2>&1
setting() { sed -n "s/^$1=//p" .env | tail -n 1; }
FAILED=""
echo "=== $(date -u '+%F %T') UTC: backup started"
mkdir -p "$BACKUP_DIR/media"
chmod 700 "$BACKUP_DIR"

# 1. The database.
DUMP="$BACKUP_DIR/ecclesia-$(date +%F).sql.gz"
DB_USER=$(setting POSTGRES_USER); DB_NAME=$(setting POSTGRES_DB)
if docker compose exec -T db pg_dump -U "${DB_USER:-ecclesia}" "${DB_NAME:-ecclesia}" | gzip > "$DUMP.part" \
   && [ "$(gzip -dc "$DUMP.part" | head -c 100 | wc -c)" -gt 0 ]; then
  mv "$DUMP.part" "$DUMP"
  echo "database: $(du -h "$DUMP" | cut -f1)"
else
  rm -f "$DUMP.part"
  FAILED="$FAILED database"
fi
find "$BACKUP_DIR" -maxdepth 1 -name 'ecclesia-*.sql.gz' -mtime +14 -delete

# 2. The uploaded files: copy what's new into the backup folder. Files deleted in Ecclesia stay
#    here, so the folder also holds anything that was removed by mistake.
CONTAINER=$(docker compose ps -q admin | head -n 1)
MEDIA=""
if [ -n "$CONTAINER" ]; then
  MEDIA=$(docker inspect -f '{{ range .Mounts }}{{ if eq .Destination "/app/media" }}{{ .Source }}{{ end }}{{ end }}' "$CONTAINER")
fi
if [ -n "$MEDIA" ] && [ -d "$MEDIA" ]; then
  if cp -a --update "$MEDIA/." "$BACKUP_DIR/media/"; then
    echo "files: $(find "$BACKUP_DIR/media" -type f | wc -l) files, $(du -sh "$BACKUP_DIR/media" | cut -f1)"
  else
    FAILED="$FAILED files"
  fi
else
  FAILED="$FAILED files(not-found)"
fi

# 3. A copy away from this server.
BUCKET=$(setting BACKUP_S3_BUCKET)
if [ -n "$BUCKET" ]; then
  REGION=$(setting BACKUP_S3_REGION)
  if docker run --rm --network host -e AWS_DEFAULT_REGION="${REGION:-us-east-1}" \
       -v "$BACKUP_DIR":/backup:ro amazon/aws-cli s3 sync /backup "s3://$BUCKET/ecclesia/" \
       --exclude '*.part' --only-show-errors; then
    echo "copied to s3://$BUCKET/ecclesia/"
  else
    FAILED="$FAILED s3"
  fi
fi

if [ -n "$FAILED" ]; then
  echo "=== backup FAILED:$FAILED"
  exit 1
fi
echo "=== backup finished OK"
SCRIPT
chmod 755 /usr/local/bin/ecclesia-backup
# A first backup now, so a problem shows up today rather than tonight.
/usr/local/bin/ecclesia-backup || echo "The backup didn't finish: see /var/log/ecclesia-backup.log"
tail -n 4 /var/log/ecclesia-backup.log 2>/dev/null || true
cat > /etc/cron.d/ecclesia <<EOF
# Nightly backup of the database and the uploaded files (see /usr/local/bin/ecclesia-backup).
30 2 * * * root /usr/local/bin/ecclesia-backup > /dev/null 2>&1
# Churches' own web addresses: check them and keep their HTTPS working.
*/2 * * * * root /usr/local/bin/ecclesia-domains > /dev/null 2>&1
# Churches' events: read again from their websites' events pages (Admin → Events).
17 * * * * root cd $APP_DIR && docker compose exec -T admin python manage.py sync_website_events > /var/log/ecclesia-events.log 2>&1
EOF
if [ "$DEMO" = "yes" ]; then
  echo "0 3 * * * root cd $APP_DIR && docker compose exec -T admin python manage.py reset_demo > /dev/null" >> /etc/cron.d/ecclesia
fi

cat > /root/ecclesia-READY.txt <<EOF
Ecclesia is installed.

Ecclesia Admin (church office):  https://$ADMIN_DOMAIN
Ecclesia Connect (members):      https://$MEMBERS_DOMAIN
Super admin console:             https://$ADMIN_DOMAIN/platform/
$CHURCH_NAME also opens at:      https://$ADMIN_DOMAIN/church/$CHURCH_SLUG/
Administrator login:             $ADMIN_USERNAME (the password you chose in the install script),
                                 for the church and for the super admin console

In the apps, enter $ADMIN_DOMAIN (Windows app) or $MEMBERS_DOMAIN (Android app).
Settings: $APP_DIR/.env   Backups: $BACKUP_DIR (sudo ecclesia-backup)   Log: /var/log/ecclesia-install.log
Update Ecclesia later with:  cd $APP_DIR && sudo git pull && sudo docker compose up -d --build
EOF
cat /root/ecclesia-READY.txt
echo "=== Ecclesia install finished $(date -u) ==="
