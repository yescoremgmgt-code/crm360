# Hostinger VPS + GitHub (v2.61)

The CRM runs on a Hostinger VPS: KVM 2, Ubuntu 24.04, India.
- The code lives in a **private GitHub repository**.
- The laptop sends updates to GitHub, and the VPS pulls them.
- Backups run every night on the VPS, and the laptop copies the newest one.

**Paid:** only the VPS. Everything else is free.

The step-by-step guide is `CRM360-VPS-Move-Steps.pdf`.

## Pieces

| Where | File | What it does |
|---|---|---|
| VPS | `deploy/vps/setup-vps.sh` | One-time setup on a fresh Ubuntu VPS. It installs PostgreSQL (the laptop's main version), Python, Node 22 and cloudflared, then clones the repo with a read-only deploy key and restores the laptop backup. It also creates the services, the firewall (SSH only) and a daily backup at 21:30. |
| VPS | `deploy/vps/update.sh` | Pulls from GitHub, takes a safety backup, installs packages if needed, runs `alembic upgrade head`, builds the website, restarts and checks the version. |
| VPS | `deploy/vps/rollback.sh` | Returns the code to the version before the last update. The database is not changed back. |
| Laptop | `scripts/vps/update-vps.ps1 [-Zip x.zip]` | Unpacks the zip into the laptop folder, commits it, pushes it to GitHub, then runs `update.sh` on the VPS over SSH. |
| Laptop | `scripts/vps/rollback-vps.ps1` | Runs `rollback.sh` on the VPS. |
| Laptop | `scripts/vps/pull-backup.ps1 [-Install]` | Copies the newest VPS backup to `D:\CRM-Backups` and keeps 14. `-Install` adds a daily task at 22:00 and at sign-in. |

## On the VPS
- **App:** `/opt/coreteam360`, run by the user `crm`.
- **Services:**
  - `coreteam-backend` (uvicorn on 127.0.0.1:8000);
  - `coreteam-frontend` (next start on 127.0.0.1:3000);
  - `cloudflared` (the same tunnel as before; config in `/etc/cloudflared`).
- **Logs:** `/opt/coreteam360/logs`, rotated weekly.
- **Backups:** `/opt/coreteam360/backups`. The Settings page lists them, and "Back up now" works. On the command line, run `python -m app.cli backup`.
- **`backend/.env`:** only the `crm` user can read it. `ENVIRONMENT=production` and `COOKIE_SECURE=true` are set by the setup script.
- **Firewall (ufw):** only SSH is open. The website reaches the VPS only through the Cloudflare tunnel.

## Never in GitHub
`.gitignore` keeps these out:
- `backend/.env`
- `storage/`
- `backups/`
- `logs/`
- `node_modules/` and `.next/`
- `*.keystore`
- `scripts/vps/vps.json`
- `scripts/autostart-paths.json`
