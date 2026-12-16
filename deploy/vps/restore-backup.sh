#!/usr/bin/env bash
# =============================================================================
# Yes Print CRM 360 - put the CRM back to a backup (v2.71.1).
#     bash /opt/coreteam360/deploy/vps/restore-backup.sh                 (lists the backups)
#     bash /opt/coreteam360/deploy/vps/restore-backup.sh <backup-name>   (restores it)
# Restores the DATABASE and, if the backup has them, the UPLOADED FILES as they were then.
# Everything typed into the CRM after that backup is lost - a safety backup of "now" is made first.
# Run as root.
# =============================================================================
set -euo pipefail
APP=/opt/coreteam360
B=$APP/backups
die() { echo -e "\n\033[1;31mSTOPPED: $*\033[0m\n"; exit 1; }
[ "$(id -u)" = 0 ] || die "Run this as root."

NAME="${1:-}"
if [ -z "$NAME" ]; then
    echo "Backups (newest first):"
    for d in $(ls -1d "$B"/20*/ 2>/dev/null | sort -r); do
        n=$(basename "$d"); f="files"; [ -d "$d/files" ] || f="database only"
        [ -f "$d/storage.zip" ] && f="files (old zip)"
        echo "   $n   ($f)"
    done
    echo; echo "Restore one with:  bash $0 <name>"
    exit 0
fi
SRC="$B/$NAME"
[ -f "$SRC/coreteam360.dump" ] || die "No backup called $NAME."

echo "This puts the CRM back to $NAME. Everything entered after that is lost."
read -r -p "Type YES to continue: " ans
[ "$ans" = "YES" ] || die "Cancelled - nothing was changed."

echo "==> Safety backup of the CRM as it is now"
sudo -u crm bash -c "cd $APP/backend && .venv/bin/python -m app.cli backup"

echo "==> Stopping the CRM"
systemctl stop coreteam-frontend coreteam-backend

mapfile -t DB < <(python3 - "$APP/backend/.env" <<'PY'
import sys, re
from urllib.parse import urlsplit, unquote
url = next(l.split("=", 1)[1].strip().strip('"').strip("'") for l in open(sys.argv[1]) if l.startswith("DATABASE_URL="))
u = urlsplit(re.sub(r"^postgres(ql)?(\+\w+)?://", "postgresql://", url))
print(unquote(u.username or "")); print(unquote(u.password or "")); print(u.path.lstrip("/"))
PY
)
DBUSER="${DB[0]:-}"; DBPASS="${DB[1]:-}"; DBNAME="${DB[2]:-}"
[ -n "$DBUSER" ] && [ -n "$DBNAME" ] || die "Could not read DATABASE_URL in backend/.env"

echo "==> Restoring the database ($DBNAME)"
PGPASSWORD="$DBPASS" pg_restore -h 127.0.0.1 -U "$DBUSER" -d "$DBNAME" --clean --if-exists --no-owner --single-transaction \
    "$SRC/coreteam360.dump" || { systemctl start coreteam-backend coreteam-frontend; die "pg_restore failed - the database was NOT changed; the CRM is started again."; }

if [ -d "$SRC/files" ]; then
    echo "==> Restoring the uploaded files"
    rsync -a --delete --exclude '*.part' "$SRC/files/" "$APP/storage/"
elif [ -f "$SRC/storage.zip" ]; then
    echo "==> Restoring the uploaded files (old zip)"
    unzip -oq "$SRC/storage.zip" -d "$APP/storage" || [ $? -eq 1 ]
else
    echo "    This backup has no files (database-only); uploaded files are left as they are."
fi
chown -R crm:crm "$APP/storage"
find "$APP/storage" -type d -exec chmod 755 {} + ; find "$APP/storage" -type f -exec chmod 644 {} +

echo "==> Starting the CRM"
systemctl start coreteam-backend coreteam-frontend
sleep 8
curl -fsS http://127.0.0.1:8000/api/health && echo -e "\n\033[1;32mDone - restored $NAME.\033[0m"
