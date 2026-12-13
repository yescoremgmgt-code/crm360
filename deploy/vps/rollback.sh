#!/usr/bin/env bash
# Yes Print CRM 360 - go back to the version that ran before the last update.
#     bash /opt/coreteam360/deploy/vps/rollback.sh            (previous version)
#     bash /opt/coreteam360/deploy/vps/rollback.sh <commit>   (a specific version)
# The DATABASE is not changed back. That is fine for almost every update; if an update changed the
# database in a way the old code cannot read, restore the backup taken just before the update instead.
set -euo pipefail
APP=/opt/coreteam360
cd "$APP"
TARGET="${1:-$(cat .deploy-previous 2>/dev/null || true)}"
[ -n "$TARGET" ] || { echo "No previous version recorded."; exit 1; }
CUR=$(git rev-parse HEAD)
CHANGED=$(git diff --name-only "$TARGET" "$CUR" || true)
echo "Going back from $(git log -1 --format='%h %s') to $(git log -1 --format='%h %s' "$TARGET")"
git reset --hard --quiet "$TARGET"
echo "$CUR" > .deploy-undone
if echo "$CHANGED" | grep -q '^backend/requirements.txt$'; then backend/.venv/bin/pip install -q -r backend/requirements.txt; fi
sudo /usr/bin/systemctl stop coreteam-frontend
if echo "$CHANGED" | grep -q '^frontend/package.json$'; then (cd frontend && npm install --no-audit --no-fund); fi
(cd frontend && npm run build)
sudo /usr/bin/systemctl restart coreteam-backend
sudo /usr/bin/systemctl start coreteam-frontend
sleep 8
VER=$(curl -fsS http://127.0.0.1:8000/openapi.json 2>/dev/null | python3 -c "import sys,json;print(json.load(sys.stdin)['info']['version'])" 2>/dev/null || echo "?")
echo -e "\n\033[1;32mRolled back. The VPS is running v$VER.\033[0m"
echo "Note: the next update-vps brings the newest version again (fix the problem first)."
