#!/usr/bin/env bash
# Yes Print CRM 360 - install the newest version from GitHub on this VPS.
# Runs as the 'crm' user (update-vps.ps1 on the laptop calls it over SSH):
#     bash /opt/coreteam360/deploy/vps/update.sh
set -euo pipefail
APP=/opt/coreteam360
cd "$APP"
say() { echo -e "\n\033[1;36m==> $*\033[0m"; }
fail() { echo -e "\n\033[1;31mUPDATE STOPPED: $*\033[0m"; echo "To go back to the previous version:  rollback-vps.ps1 on the laptop"; exit 1; }

say "Fetching from GitHub"
git fetch --quiet origin
OLD=$(git rev-parse HEAD)
NEW=$(git rev-parse '@{u}')
if [ "$OLD" = "$NEW" ] && [ "${1:-}" != "--force" ]; then
    echo "Already on the newest version ($(git log -1 --format='%h %s')). Nothing to do."
    exit 0
fi
CHANGED=$(git diff --name-only "$OLD" "$NEW" || true)
echo "$OLD" > .deploy-previous
git log --oneline "$OLD..$NEW" | head -20

say "Safety backup before updating"
(cd backend && .venv/bin/python -m app.cli backup --db-only) || fail "backup failed"  # v2.71.1: updates never touch uploaded files

say "Getting the new files"
git reset --hard --quiet "$NEW"

if echo "$CHANGED" | grep -q '^backend/requirements.txt$'; then
    say "Installing new Python packages"
    backend/.venv/bin/pip install -q -r backend/requirements.txt || fail "pip install failed"
fi

say "Updating the database"
(cd backend && .venv/bin/python -m alembic upgrade head) || fail "database update failed - the site is still on the OLD website code"

say "Building the website (2-4 minutes; the site is offline meanwhile)"
sudo /usr/bin/systemctl stop coreteam-frontend
if echo "$CHANGED" | grep -q '^frontend/package.json$' || [ ! -d frontend/node_modules ]; then
    (cd frontend && npm install --no-audit --no-fund) || fail "npm install failed"
fi
(cd frontend && npm run build) || fail "website build failed"

say "Restarting"
sudo /usr/bin/systemctl restart coreteam-backend
sudo /usr/bin/systemctl start coreteam-frontend

# v2.103: the backend builds the Windows app CRM360.exe by itself in the background after it starts
# (deploy/vps/build-desktop-app.sh, log in logs/desktop-build.log).

WANT=$(python3 -c "import json;print(json.load(open('frontend/package.json'))['version'])")
VER=""
for _ in $(seq 1 30); do
    VER=$(curl -fsS http://127.0.0.1:8000/api/health 2>/dev/null | python3 -c "import sys,json;print(json.load(sys.stdin).get('version') or 'ok')" 2>/dev/null || true)
    [ -n "$VER" ] && break
    sleep 3
done
if [ "$VER" = "$WANT" ]; then
    echo -e "\n\033[1;32mDONE. The VPS is running v$VER.\033[0m"
elif [ -n "$VER" ]; then
    echo -e "\n\033[1;33mThe VPS answers with v$VER but v$WANT was expected.\033[0m"
else
    tail -n 40 logs/backend-error.log || true
    fail "the backend did not start (errors above)"
fi
