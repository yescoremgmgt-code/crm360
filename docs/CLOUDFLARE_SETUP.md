# Putting CoreTeam 360 online with a free domain + Cloudflare Tunnel

Everything here is free and needs no credit card. CoreTeam 360 keeps running on this PC;
Cloudflare gives it a secure https address that works from anywhere.

## Part 1 — Free domain (DigitalPlat FreeDomain)
1. Open https://dash.domain.digitalplat.org and register (email + verification).
2. Register a free domain, preferably ending in `.dpdns.org` (e.g. `ycecoreteam.dpdns.org`).
   Note: free domains must be renewed yearly from the same dashboard.

## Part 2 — Add the domain to Cloudflare (free plan)
1. Create an account at https://dash.cloudflare.com/sign-up (email only).
2. **Add a domain** → enter your domain → choose the **Free** plan → Continue.
3. Cloudflare shows two nameservers (like `xxx.ns.cloudflare.com`). Copy both.
4. In the DigitalPlat dashboard → your domain → **Nameservers** → paste both → save.
5. Wait until Cloudflare shows the domain as **Active** (usually 5–15 minutes, sometimes longer).

Do **not** open the "Zero Trust" section of Cloudflare — it asks for payment details and is
not needed.

## Part 3 — Prepare CoreTeam 360 for https
In `backend\.env`:
```
ENVIRONMENT=production
COOKIE_SECURE=true
TRUST_PROXY_HEADERS=false
```
Build the frontend once:
```cmd
cd /d <project>\frontend
npm run build
```

## Part 4 — Create the tunnel (once)
```cmd
winget install --id Cloudflare.cloudflared
```
Open a NEW Command Prompt, then:
```cmd
cd /d <project>
powershell -ExecutionPolicy Bypass -File scripts\setup-tunnel.ps1 -Hostname crm.ycecoreteam.dpdns.org
```
A browser opens: log in to Cloudflare, click your domain, click **Authorize**.

## Part 5 — Start, and start automatically
Start now:
```cmd
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```
Open https://crm.ycecoreteam.dpdns.org (first load may take ~30 s while DNS spreads).

Automatic start at Windows sign-in + daily 9 pm backup (Administrator Command Prompt, once):
```cmd
powershell -ExecutionPolicy Bypass -File <project>\scripts\install-autostart.ps1
```

Stop everything: `powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1`
Logs: the `logs` folder in the project.

## Keep the PC available
- Settings → System → Power → **Sleep: Never** (when plugged in).
- After a restart someone must sign in to Windows for CoreTeam 360 to start
  (or enable automatic sign-in).
- A small UPS for the PC and router covers short power cuts.

## After installing an update from Claude
```cmd
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
cd backend && python -m pip install -r requirements.txt && cd ..
cd frontend && npm install && npm run build && cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```
Database migrations run automatically? No — run `python -m alembic upgrade head` in `backend`
when an update says it includes a database change.

## Phase 5 and later: live chat updates
Run `setup-tunnel.ps1` once more (same command as Part 4) after installing Phase 5. It keeps
the same tunnel and address and only adds a rule that sends live-chat connections
(`/api/ws`) straight to the backend. Then restart with stop-coreteam / start-coreteam.
