# CoreTeam 360 — Security review (v1.0.0)

This is the final security checklist for CoreTeam 360. Each item says **what protects you**
and **how to check it**. Go through the "Before going live" list once. After that, repeat the
"Monthly" list.

## What is built in

| Area | Protection | Where |
|---|---|---|
| Passwords | Argon2id hashing. Temporary passwords must be changed at first login. No password is hard-coded or stored in plain text. | `app/core/security.py` |
| Sessions | Random 256-bit token in an **HttpOnly** cookie (`SameSite=Lax`). Only its SHA-256 hash is stored. 12 h maximum lifetime and a 2 h idle timeout. Revocable from **Settings → Signed-in devices**. Expired sessions are purged after 30 days. | `services/auth.py`, `services/reminders.py` |
| CSRF | HMAC token in a `SameSite=Strict` cookie, which must be echoed in the `X-CSRF-Token` header on every change. | `api/deps.py` |
| Login abuse | Rate limits per IP + username, per IP, and per username. Failed attempts are written to the activity log. | `routes/auth.py` |
| Access control | Every route checks the role on the server. Employees only see tasks assigned to them. Admin-only routes use `require_admin`. | `api/deps.py`, `services/tasks.py` |
| Audit trail | Activity logs and message edit history are **append-only**: database triggers block UPDATE and DELETE. | `migrations/sql/0001_initial.sql` |
| Uploads | Extension allow-list, a magic-byte check of the real file type and a 15 MB size limit. Files are stored outside the web root under random names and served only after a permission check, with `Content-Disposition: attachment`. | `services/attachments.py` |
| Live updates | WebSocket requires a valid session cookie and an allowed `Origin` (`WS_ALLOWED_ORIGINS`). It is dropped as soon as the session is revoked. | `routes/ws.py` |
| Browser headers | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, and a `Permissions-Policy` that blocks camera, microphone, geolocation and payment. In production there is also a **Content-Security-Policy** and HSTS. | `frontend/next.config.ts` |
| Secrets | `SECRET_KEY` and the DB password live only in `backend\.env`, which is never sent to the browser and is git-ignored. The frontend calls the API only through same-origin `/api/*`. | `core/config.py` |
| Network exposure | PostgreSQL (5432) and the API (8000) listen on `127.0.0.1` only. From outside, the only way in is the Cloudflare tunnel (HTTPS). | `scripts/start-coreteam.ps1` |
| Claude connection | Off by default. OAuth 2.1 with PKCE; only Claude's callback can register; only an active **admin** can approve; every MCP call re-checks the admin + switch; 1-hour access keys, rotating refresh keys, hashed at rest; scope limited to list/search/create tasks. | `services/claude_link.py`, `routes/mcp.py` |
| SQL injection | All queries go through SQLAlchemy with bound parameters. No string-built SQL. | backend |

## Before going live (one time)

- [ ] `backend\.env` has a long random `SECRET_KEY` (64+ characters) and `ENVIRONMENT=production`.
- [ ] `COOKIE_SECURE=true`, because the team uses the `https://` tunnel address.
      Note: with this on, logging in over plain `http://localhost` stops working. Use the https address.
- [ ] `WS_ALLOWED_ORIGINS` contains your https address. `setup-tunnel.ps1` adds it automatically.
- [ ] The PostgreSQL `coreteam` user has a strong password, and the `postgres` superuser password is written down somewhere safe.
- [ ] `pg_hba.conf` is back to `scram-sha-256` (not `trust`) after the password reset you did earlier.
      Check it: open `C:\Program Files\PostgreSQL\18\data\pg_hba.conf` and confirm that no line ends in `trust`.
- [ ] Windows Firewall does **not** have inbound rules for ports 5432 or 8000.
- [ ] Every employee has logged in and changed their temporary password. **Employees** shows the last login of each person.
- [ ] `install-autostart.ps1` has been run, and **Settings → System** shows a recent backup.
- [ ] A copy of `backend\.env` and one backup folder are stored off this PC (USB drive or password manager).
- [ ] Windows Update and antivirus are on, and the PC has a sign-in password with a screen lock.
- [ ] Run `npm audit` in `frontend` and `pip list --outdated` in `backend`. Update anything marked *high* or *critical*. `npm audit` reported 2 issues at install time; most are in build-only tools. Read the details before running `npm audit fix --force`, because that can upgrade Next.js by a major version.

## Monthly

- [ ] Check **Activity Log** for `Failed login attempt` bursts from unknown IPs.
- [ ] In **Settings → Signed-in devices**, sign out anything you don't recognise. Ask staff to do the same in **My Profile**.
- [ ] Deactivate accounts of people who have left. Never delete them; deactivating keeps their history.
- [ ] Do a test restore of a backup onto another PC, or at least confirm the backup files open with `pg_restore --list`.
- [ ] Update dependencies: `npm update` / `pip install -U -r requirements.txt`. Then run `npm run build` and the backend tests.

## Known limits (accepted for an internal 7-person tool)

- The CSP allows `'unsafe-inline'` scripts and styles, because Next.js and the no-flash dark-mode script need it. All user text is rendered by React (auto-escaped), and no user HTML is ever rendered.
- Rate limits and the WebSocket hub are in memory. They reset on restart and assume one backend process. This is correct for this single-PC setup.
- Uploaded files are not virus-scanned. Windows Defender scans the `storage` folder as usual.
- Backups are not encrypted. Keep the `backups` folder and any copies of it private.

## Reporting a problem

If something looks wrong (for example, a login you didn't make), do these steps in order:
1. In Settings, sign out other devices.
2. Change your password.
3. Reset the employee's password if it was their account.
4. Check the activity log for what was touched.
