# CoreTeam 360

**Company Management & Task Accountability System** — an internal CRM for the boss to assign,
monitor, review and evaluate the work of the core team. Free, open source and self-hosted:
it runs on one Windows PC with no paid service or subscription.

- Stack: Next.js 15 · React · TypeScript · Tailwind CSS · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL 16
- Architecture, database ER diagram and phase plan: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

## Build status

| Phase | Scope | Status |
|---|---|---|
| 1 | Database schema, secure login, sessions, roles, employee account management, admin & employee portals, team member pages | ✅ Done |
| 2 | Task creation & assignment, task list with filters, employee task views, real dashboard KPIs | ✅ Done |
| 3 | Milestones, result achieved, secure attachments, task calendar, activity log page | ✅ Done |
| 4 | Submit for review, approve / request revision / reject, review history, Pending Approvals | ✅ Done |
| 5 | Real-time task conversations: replies, read status, files, search, edit/delete audit trail | ✅ Done |
| 6 | Notification bell & history, due-soon / overdue reminders, announcements | ✅ Done |
| 7 | Command Center, Reports & Analytics with charts, date filters, CSV / Excel export | ✅ Done |
| 8 | Settings (sessions, departments, system status, one-click backup), dark mode, watchdog auto-restart, security headers & review | ✅ Done |

**Version 1.3.0** — all phases complete, plus voice typing in chats (1.1), self-added tasks for
employees (1.2), an installable phone app (1.3, see [`docs/ANDROID_APP.md`](docs/ANDROID_APP.md)) and
phone push notifications that ring even when the app is closed (1.4), a mic in every text box (1.5)
a Boss-only Claude connection to create tasks by talking to Claude (1.6, see
[`docs/CLAUDE_CONNECTION.md`](docs/CLAUDE_CONNECTION.md)), and the Yes Print
**Sales Order to Dispatch** workflow: order entry and management review (1.7) and the design stage
with the 30-minute call and the 2-rejection rule (1.8), and plate + production with vendor tracking (1.9),
packaging, bill matching, dispatch approval, dispatch and delivery (2.0), and the pipeline board, stage delay alerts and order reports (2.1), see [`docs/SALES_ORDERS.md`](docs/SALES_ORDERS.md). From 2.2, employees can assign tasks to each other with Boss-controlled permissions and two-step approval, see [`docs/TASK_ASSIGNMENT.md`](docs/TASK_ASSIGNMENT.md). From 2.3, anyone can add a task by speaking it (English, Hindi or Hinglish), and from 2.4 an optional free AI (Groq) writes a clear title and description, see [`docs/VOICE_TASKS.md`](docs/VOICE_TASKS.md). From 2.5, a daily lead report (leads, ad spend and cost per lead by platform and business), see [`docs/LEAD_REPORTS.md`](docs/LEAD_REPORTS.md). See [`docs/SECURITY.md`](docs/SECURITY.md) for the
security checklist and [`docs/ACCEPTANCE.md`](docs/ACCEPTANCE.md) for the sign-off test list.

No fake numbers are shown anywhere — every figure comes from the database.

### What works in Phase 1

- Boss logs in; employees log in separately with their own accounts.
- Admin first-run setup from the command line (no hardcoded passwords).
- One command creates the six core-team accounts with random temporary passwords;
  everyone must choose their own password at first login.
- Employee Management: create accounts, edit details, reset passwords (shown once),
  activate/deactivate (signs the person out immediately), view last login.
- Dashboard team cards and individual employee pages (`/admin/team/hitesh-sharma`) with
  profile and real activity history (logins, password changes, profile edits).
- Security: Argon2id password hashing, server-side sessions in HttpOnly cookies, CSRF tokens,
  login rate limiting, idle and absolute session expiry, server-side role checks on every
  endpoint, append-only audit log enforced by the database, safe error messages.
- Backup and restore scripts.

---

## Running it on Windows

All commands are for **Windows PowerShell**, run from the project folder (`coreteam360`).

### 1. Install the free prerequisites (once)

| Tool | Where | Notes |
|---|---|---|
| Python 3.10 or newer (3.12 recommended) | python.org/downloads | Tick **"Add python.exe to PATH"** |
| Node.js 22 LTS | nodejs.org | Includes npm |
| PostgreSQL 16 | postgresql.org/download/windows | Remember the `postgres` password you choose. Also add `C:\Program Files\PostgreSQL\16\bin` to PATH (needed for `psql` and backups) |
| Git | git-scm.com | Optional but recommended |

> Prefer Docker? `docker compose up -d` starts PostgreSQL instead (copy `.env.example` to `.env`
> first). Docker Desktop is free for personal use and small businesses; check its licence terms
> for your company size.

### 2. Create the database

```powershell
psql -U postgres
```

Inside `psql` (pick your own strong password):

```sql
CREATE ROLE coreteam LOGIN PASSWORD 'YourStrongDbPassword';
CREATE DATABASE coreteam360 OWNER coreteam;
CREATE DATABASE coreteam360_test OWNER coreteam;   -- only used by automated tests
\q
```

### 3. Set up the backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
# If activation is blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned

pip install -r requirements-dev.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Open `backend\.env` in Notepad and set:

- `DATABASE_URL` → put your database password in place of `CHANGE_THIS_DB_PASSWORD`
- `SECRET_KEY` → paste the random string printed above

Create the tables, the admin account and the team:

```powershell
alembic upgrade head
python -m app.cli create-admin --username boss --full-name "Himanshu Chopra"
python -m app.cli seed-team
```

`create-admin` asks you to type the admin password (or reads the `ADMIN_PASSWORD`
environment variable). `seed-team` creates the six departments and accounts and prints each
person's **temporary password once** — note them down and hand them over privately.

| Name | Username | Designation |
|---|---|---|
| Hitesh Sharma | `hitesh.sharma` | Ads & Development |
| Satish | `satish` | Sales Manager |
| Lallan Kumar | `lallan.kumar` | General Manager |
| Ginika | `ginika` | Secretary |
| Aditi 1 | `aditi1` | Creative Lead |
| Aditi 2 | `aditi2` | HR & Clients |

Names, usernames and designations can be changed later in Employee Management.

Start the API (leave this window open):

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Check it: <http://127.0.0.1:8000/api/health> should show `{"status":"ok"}`.
Interactive API docs (development only): <http://127.0.0.1:8000/api/docs>.

### 4. Set up the frontend

Open a **second** PowerShell window:

```powershell
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000> and log in as `boss`.

For day-to-day use, run the faster production build instead of `npm run dev`:

```powershell
npm run build
npm start
```

### 5. Run the automated tests

Tests use the separate `coreteam360_test` database and **wipe it** on every run.

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
$env:TEST_DATABASE_URL = "postgresql+psycopg://coreteam:YourStrongDbPassword@localhost:5432/coreteam360_test"
pytest
```

---

## Backups

```powershell
# Back up database + uploaded files into backups\<date_time>\ (keeps the newest 14)
powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1

# Restore (stop the backend first; asks you to type YES)
powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 -Backup .\backups\2026-11-07_210000 -IncludeFiles
```

The boss can also click **Settings → Back up now**; the Settings page lists recent backups
and warns when the last one is more than a day old.

**Automatic start, restart and daily backup** (run once in an *Administrator* PowerShell):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
```

This starts CoreTeam 360 when you sign in, checks every 10 minutes and restarts any part that
stopped, and backs up at 9 pm. Undo with `-Remove`.

Also copy the `backups` folder to an external drive or another PC regularly — a backup on the
same disk does not survive a disk failure. Keep a copy of `backend\.env` somewhere safe
(a password manager or an encrypted USB drive); it is needed to run a restored system.
The `backups` and `storage` folders are never served by the web app.

---

## Letting the team use it

**On the office network (recommended first step).** On the PC running CoreTeam 360:

```powershell
cd frontend
npx next start -H 0.0.0.0 -p 3000
# allow the port through Windows Firewall (Administrator PowerShell, private networks only):
New-NetFirewallRule -DisplayName "CoreTeam 360" -Direction Inbound -Protocol TCP -LocalPort 3000 -Profile Private -Action Allow
```

Team members then open `http://<that-PC's-IP>:3000` (find the IP with `ipconfig`).
The API (port 8000) and the database stay reachable only from the PC itself.

Be aware that plain `http://` on office Wi-Fi does not encrypt traffic. Before the team relies on
it — and always before any access from outside the office — put HTTPS in front (a free reverse
proxy such as Caddy, or a free private-network tool such as Tailscale; check the current
free-tier limits) and set `COOKIE_SECURE=true` in `backend\.env`. The Cloudflare tunnel guide
([`docs/CLOUDFLARE_SETUP.md`](docs/CLOUDFLARE_SETUP.md)) gives you HTTPS for free. Free cloud hosting tiers are not a good fit for this app (they sleep, limit storage or
delete idle databases), so self-hosting on an office PC is the intended setup.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `Activate.ps1 cannot be loaded` | `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` |
| `password authentication failed` | Check the password in `DATABASE_URL` in `backend\.env` |
| Login page says it cannot reach the server | The backend window must be running `uvicorn` on port 8000 |
| "Too many login attempts" | Wait 5 minutes (limit: 5 failures per username and computer) |
| Employee forgot password | Admin → Employee Management → key icon (reset password) |
