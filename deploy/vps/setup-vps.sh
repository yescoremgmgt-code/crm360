#!/usr/bin/env bash
# =============================================================================
# Yes Print CRM 360 - ONE-TIME setup of a fresh Ubuntu 24.04 VPS (Hostinger KVM).
#
# Before running, upload a folder /root/crm-upload from your laptop containing:
#     setup-vps.sh              (this file)
#     .env                      (the laptop's backend\.env - private!)
#     backup/coreteam360.dump   (+ backup/storage.zip)   from scripts\backup.ps1
#     cloudflared/config.yml    + cloudflared/<tunnel-id>.json   (from C:\Users\<you>\.cloudflared)
#     laptop.pub                (your laptop's SSH public key, for updates without a password)
#
# Run as root:
#     bash /root/crm-upload/setup-vps.sh <github-ssh-url> <postgres-major-version>
# Example:
#     bash /root/crm-upload/setup-vps.sh git@github.com:himanshu/coreteam360.git 16
#
# Safe to run again if it stops half-way: finished steps are skipped.
# =============================================================================
set -euo pipefail

REPO="${1:-}"
PG="${2:-16}"
UP=/root/crm-upload
APP=/opt/coreteam360
APP_USER=crm

say()  { echo -e "\n\033[1;36m==> $*\033[0m"; }
ok()   { echo -e "\033[1;32m    $*\033[0m"; }
die()  { echo -e "\n\033[1;31mSTOPPED: $*\033[0m\n"; exit 1; }
as_app() { sudo -u "$APP_USER" -H bash -c "$*"; }

[ "$(id -u)" = 0 ] || die "Run this as root."
[ -n "$REPO" ] || die "Give the GitHub address, e.g.  bash setup-vps.sh git@github.com:you/coreteam360.git 16"
[ -f "$UP/.env" ] || die "$UP/.env is missing. Upload the laptop's backend\\.env there first."
grep -q '^DATABASE_URL=' "$UP/.env" || die "DATABASE_URL is missing in $UP/.env"
. /etc/os-release
[ "${VERSION_ID:-}" = "24.04" ] || echo "Warning: made for Ubuntu 24.04, this is ${PRETTY_NAME:-unknown}."

# --- 1. System packages ------------------------------------------------------------
say "1/12  Updating Ubuntu and installing basic tools (a few minutes)"
export DEBIAN_FRONTEND=noninteractive
wait_apt() {  # a fresh VPS runs Ubuntu's own updates in the background for a few minutes
    while pgrep -x apt-get >/dev/null || pgrep -x apt >/dev/null || pgrep -x dpkg >/dev/null; do
        echo "    Waiting for Ubuntu's own background update to finish..."; sleep 10
    done
}
wait_apt
wait_apt; apt-get update -y
apt-get upgrade -y
apt-get install -y curl git ufw fail2ban unzip zip ca-certificates gnupg build-essential \
    python3 python3-venv python3-dev lsb-release
timedatectl set-timezone Asia/Kolkata || true
ok "Time zone: $(timedatectl show -p Timezone --value 2>/dev/null || echo Asia/Kolkata)"

# swap: keeps the website build from running out of memory
if ! swapon --show | grep -q .; then
    fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
    grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
    ok "2 GB swap added"
fi

# --- 2. PostgreSQL (same major version as the laptop, from the official PostgreSQL apt repo) --
say "2/12  PostgreSQL $PG"
if ! command -v "/usr/lib/postgresql/$PG/bin/postgres" >/dev/null 2>&1; then
    install -d /usr/share/postgresql-common/pgdg
    curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc
    echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt $(lsb_release -cs)-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list
    wait_apt; apt-get update -y
    apt-get install -y "postgresql-$PG" "postgresql-client-$PG"
fi
systemctl enable --now postgresql
ok "$(sudo -u postgres psql -tAc 'SELECT version()' | cut -d, -f1)"

# --- 3. Node.js 22 LTS ------------------------------------------------------------------
say "3/12  Node.js"
if ! command -v node >/dev/null || [ "$(node -v | cut -c2- | cut -d. -f1)" -lt 20 ]; then
    curl -fsSL https://deb.nodesource.com/setup_22.x | bash -
    apt-get install -y nodejs
fi
ok "Node $(node -v), npm $(npm -v)"

# --- 4. Cloudflared ------------------------------------------------------------------------
say "4/12  Cloudflare tunnel program"
if ! command -v cloudflared >/dev/null; then
    install -d -m 0755 /usr/share/keyrings
    curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg
    echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" \
        > /etc/apt/sources.list.d/cloudflared.list
    wait_apt; apt-get update -y
    apt-get install -y cloudflared
fi
ok "$(cloudflared --version 2>&1 | head -1)"

# --- 5. App user + SSH keys -----------------------------------------------------------------
say "5/12  User '$APP_USER' and SSH keys"
id "$APP_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$APP_USER"
install -d -m 700 -o "$APP_USER" -g "$APP_USER" "/home/$APP_USER/.ssh"
if [ -f "$UP/laptop.pub" ]; then
    touch "/home/$APP_USER/.ssh/authorized_keys"
    grep -qxF "$(cat "$UP/laptop.pub")" "/home/$APP_USER/.ssh/authorized_keys" || cat "$UP/laptop.pub" >> "/home/$APP_USER/.ssh/authorized_keys"
    chown "$APP_USER:$APP_USER" "/home/$APP_USER/.ssh/authorized_keys"; chmod 600 "/home/$APP_USER/.ssh/authorized_keys"
    ok "Laptop key added - update-vps.ps1 will log in as '$APP_USER' without a password"
else
    echo "    (no laptop.pub uploaded - add it later to /home/$APP_USER/.ssh/authorized_keys)"
fi
if [ ! -f "/home/$APP_USER/.ssh/id_ed25519" ]; then
    as_app "ssh-keygen -t ed25519 -N '' -C 'coreteam360-vps' -f ~/.ssh/id_ed25519 -q"
fi
as_app "ssh-keyscan -t ed25519 github.com >> ~/.ssh/known_hosts 2>/dev/null; sort -u -o ~/.ssh/known_hosts ~/.ssh/known_hosts"

# --- 6. Get the code from GitHub ------------------------------------------------------------
say "6/12  Code from GitHub"
install -d -o "$APP_USER" -g "$APP_USER" "$APP"
if [ ! -d "$APP/.git" ]; then
    until as_app "git ls-remote '$REPO' >/dev/null 2>&1"; do
        echo
        echo "  GitHub does not let this server read the repository yet."
        echo "  On GitHub: open the repository -> Settings -> Deploy keys -> Add deploy key"
        echo "  Title: VPS     Key (copy the whole line below)     leave 'Allow write access' OFF"
        echo
        cat "/home/$APP_USER/.ssh/id_ed25519.pub"
        echo
        read -r -p "  Press Enter after adding it (Ctrl+C to stop)... " _
    done
    as_app "git clone '$REPO' '$APP'"
fi
ok "Code at $APP ($(as_app "git -C $APP log -1 --format='%h %s'"))"

# --- 7. Private settings ---------------------------------------------------------------------
say "7/12  Private settings (.env)"
if [ ! -f "$APP/backend/.env" ]; then
    install -m 600 -o "$APP_USER" -g "$APP_USER" "$UP/.env" "$APP/backend/.env"
fi
# Settings that differ on the server
setenv() {  # setenv KEY VALUE  -> replace or add in backend/.env
    if grep -q "^$1=" "$APP/backend/.env"; then sed -i "s|^$1=.*|$1=$2|" "$APP/backend/.env"; else echo "$1=$2" >> "$APP/backend/.env"; fi
}
setenv ENVIRONMENT production
setenv COOKIE_SECURE true
chown "$APP_USER:$APP_USER" "$APP/backend/.env"; chmod 600 "$APP/backend/.env"
install -d -o "$APP_USER" -g "$APP_USER" "$APP/storage" "$APP/backups" "$APP/logs"
ok "backend/.env in place (only '$APP_USER' can read it)"

# --- 8. Database: create login + database, restore the laptop backup -------------------------
say "8/12  Database"
mapfile -t DB < <(python3 - "$APP/backend/.env" <<'PY'
import sys, re
from urllib.parse import urlsplit, unquote
url = next(l.split("=", 1)[1].strip().strip('"').strip("'") for l in open(sys.argv[1]) if l.startswith("DATABASE_URL="))
u = urlsplit(re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql://", url))
print(unquote(u.username or "")); print(unquote(u.password or "")); print(u.path.lstrip("/"))
PY
)
DBUSER="${DB[0]:-}"; DBPASS="${DB[1]:-}"; DBNAME="${DB[2]:-}"
[ -n "$DBUSER" ] && [ -n "$DBNAME" ] || die "Could not read DATABASE_URL in .env"
sudo -u postgres psql -v ON_ERROR_STOP=1 -q -v u="$DBUSER" -v p="$DBPASS" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'u', :'p')
 WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'u') \gexec
SELECT format('ALTER ROLE %I LOGIN PASSWORD %L', :'u', :'p') \gexec
SQL
if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='$DBNAME'" | grep -q 1; then
    sudo -u postgres createdb -O "$DBUSER" "$DBNAME"
fi
ok "Database '$DBNAME' owned by '$DBUSER'"

RESTORED_FLAG="$APP/backups/.restored-from-laptop"
if [ -f "$UP/backup/coreteam360.dump" ] && [ ! -f "$RESTORED_FLAG" ]; then
    echo "    Restoring the laptop backup into the database..."
    PGPASSWORD="$DBPASS" \
        pg_restore -h 127.0.0.1 -U "$DBUSER" -d "$DBNAME" --clean --if-exists --no-owner --single-transaction \
        "$UP/backup/coreteam360.dump" || die "pg_restore failed (see above). Is PostgreSQL $PG the same main version as on the laptop?"
    if [ -f "$UP/backup/storage.zip" ]; then
        echo "    Unpacking uploaded files..."
        # zips made on Windows use \ in paths: unzip fixes them but exits with 1 (warning) - that is fine
        unzip -oq "$UP/backup/storage.zip" -d "$APP/storage" || [ $? -eq 1 ] || die "Unpacking storage.zip failed"
        # Windows zips can leave folders without the "x" bit -> uploads fail (500). Normalise.
        find "$APP/storage" -type d -exec chmod 755 {} +
        find "$APP/storage" -type f -exec chmod 644 {} +
        chown -R "$APP_USER:$APP_USER" "$APP/storage"
    fi
    touch "$RESTORED_FLAG"
    ok "Laptop data restored"
elif [ -f "$RESTORED_FLAG" ]; then
    ok "Laptop data was already restored earlier - skipped"
else
    echo "    No backup/coreteam360.dump uploaded - starting with an empty database."
fi
unset DBPASS

# --- 9. Backend (Python) + database update ------------------------------------------------------
say "9/12  Backend"
as_app "cd $APP/backend && [ -d .venv ] || python3 -m venv .venv"
as_app "cd $APP/backend && .venv/bin/pip install -q --upgrade pip && .venv/bin/pip install -q -r requirements.txt"
as_app "cd $APP/backend && .venv/bin/python -m alembic upgrade head"
ok "Backend ready"

# --- 10. Website build ----------------------------------------------------------------------------
say "10/12  Website (build takes 2-4 minutes)"
as_app "cd $APP/frontend && npm install --no-audit --no-fund && npm run build"
ok "Website built"

# --- 11. Services: start at boot, restart if they stop ------------------------------------------
say "11/12  Services"
cat > /etc/systemd/system/coreteam-backend.service <<EOF
[Unit]
Description=Yes Print CRM 360 - backend
After=network-online.target postgresql.service
Wants=network-online.target
Requires=postgresql.service

[Service]
User=$APP_USER
WorkingDirectory=$APP/backend
ExecStart=$APP/backend/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5
StandardOutput=append:$APP/logs/backend.log
StandardError=append:$APP/logs/backend-error.log

[Install]
WantedBy=multi-user.target
EOF
cat > /etc/systemd/system/coreteam-frontend.service <<EOF
[Unit]
Description=Yes Print CRM 360 - website
After=network-online.target coreteam-backend.service

[Service]
User=$APP_USER
WorkingDirectory=$APP/frontend
Environment=NODE_ENV=production
ExecStart=/usr/bin/npm start -- -H 127.0.0.1
Restart=always
RestartSec=5
StandardOutput=append:$APP/logs/frontend.log
StandardError=append:$APP/logs/frontend-error.log

[Install]
WantedBy=multi-user.target
EOF
# the app user may restart only these two services (used by update.sh), nothing else
cat > /etc/sudoers.d/coreteam360 <<EOF
$APP_USER ALL=(root) NOPASSWD: /usr/bin/systemctl restart coreteam-backend, /usr/bin/systemctl restart coreteam-frontend, /usr/bin/systemctl stop coreteam-backend, /usr/bin/systemctl stop coreteam-frontend, /usr/bin/systemctl start coreteam-backend, /usr/bin/systemctl start coreteam-frontend
EOF
chmod 440 /etc/sudoers.d/coreteam360
visudo -cf /etc/sudoers.d/coreteam360 >/dev/null || die "sudoers file check failed"
# log rotation
cat > /etc/logrotate.d/coreteam360 <<EOF
$APP/logs/*.log {
    weekly
    rotate 8
    compress
    missingok
    notifempty
    copytruncate
}
EOF
systemctl daemon-reload
systemctl enable --now coreteam-backend coreteam-frontend
systemctl restart coreteam-backend coreteam-frontend

# Cloudflare tunnel - same tunnel as on the laptop, so yescore.dpdns.org keeps working
CRED=$(ls "$UP"/cloudflared/*.json 2>/dev/null | head -1 || true)
if [ -n "$CRED" ] && [ -f "$UP/cloudflared/config.yml" ]; then
    install -d -m 700 /etc/cloudflared
    install -m 600 "$CRED" /etc/cloudflared/
    sed -E "s|^credentials-file:.*|credentials-file: /etc/cloudflared/$(basename "$CRED")|" "$UP/cloudflared/config.yml" > /etc/cloudflared/config.yml
    chmod 600 /etc/cloudflared/config.yml
    # v2.66: "localhost" can mean IPv6 on Linux; and /api/* goes straight to the backend (faster downloads)
    sed -i 's#://localhost:#://127.0.0.1:#g' /etc/cloudflared/config.yml
    HOST=$(grep -m1 -oE 'hostname: [^ ]+' /etc/cloudflared/config.yml | awk '{print $2}')
    if [ -n "$HOST" ] && ! grep -q 'path: \^/api/' /etc/cloudflared/config.yml; then
        sed -i "0,/^  - hostname: $HOST\$/s##  - hostname: $HOST\n    path: ^/api/\n    service: http://127.0.0.1:8000\n  - hostname: $HOST#" /etc/cloudflared/config.yml
    fi
    if [ ! -f /etc/systemd/system/cloudflared.service ]; then cloudflared service install || true; fi
    [ -f /etc/systemd/system/cloudflared.service ] || die "Could not install the tunnel service (see above)."
    systemctl enable --now cloudflared
    systemctl restart cloudflared
    ok "Tunnel running (MAKE SURE the tunnel on the laptop is stopped)"
else
    echo "    No cloudflared/config.yml + <id>.json uploaded - tunnel NOT set up."
fi

# --- 12. Firewall, daily backup, check -----------------------------------------------------------
say "12/12  Firewall, daily backup, final check"
ufw allow OpenSSH >/dev/null
ufw --force enable >/dev/null
ok "Firewall on: only SSH is open (the website goes through the Cloudflare tunnel)"
systemctl enable --now fail2ban >/dev/null 2>&1 || true

cat > /etc/cron.d/coreteam360-backup <<EOF
# Daily backup at 9:30 pm India time (database + uploaded files; unchanged files are not stored again; 14 days kept)
30 21 * * * $APP_USER cd $APP/backend && .venv/bin/python -m app.cli backup >> $APP/logs/backup.log 2>&1
EOF
chmod 644 /etc/cron.d/coreteam360-backup
ok "Daily backup at 21:30 into $APP/backups"

echo "    Waiting for the CRM to answer..."
VER=""
for _ in $(seq 1 30); do
    VER=$(curl -fsS http://127.0.0.1:8000/api/health 2>/dev/null | python3 -c "import sys,json;print(json.load(sys.stdin).get('version') or 'ok')" 2>/dev/null || true)
    [ -n "$VER" ] && break
    sleep 3
done
WEB=$(curl -fsS -o /dev/null -w '%{http_code}' http://127.0.0.1:3000/login 2>/dev/null || echo "no answer")
echo
if [ -n "$VER" ]; then
    echo -e "\033[1;32m=====================================================\033[0m"
    echo -e "\033[1;32m  DONE. CRM v$VER is running on this VPS.\033[0m"
    echo -e "\033[1;32m  Website check: $WEB   Open https://yescore.dpdns.org\033[0m"
    echo -e "\033[1;32m=====================================================\033[0m"
    echo "  When everything is checked, delete the upload folder:  rm -rf $UP"
else
    echo -e "\033[1;31m  The backend did not answer. Last errors:\033[0m"
    tail -n 40 "$APP/logs/backend-error.log" || true
fi
