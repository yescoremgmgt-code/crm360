# Hosting CoreTeam 360 for team testing

The app runs on one Windows PC (the "server PC"). Keep that PC switched on and
stop it from sleeping: Settings → System → Power → Sleep → **Never** (when plugged in).

The backend always stays on `127.0.0.1:8000` (never exposed). Only the frontend
(port 3000) is shared; it forwards API calls to the backend internally.

## Always: run the production build

`npm run dev` is for development only. It is slow and shows debug screens. For testing with the team:

```cmd
cd /d D:\yes\coreteam360-phase1\coreteam360\frontend
npm run build
npm start
```

After every code update, run `npm run build` again before `npm start`.

## Option A — Office network only (same Wi-Fi/LAN)

1. Start the frontend so other computers can reach it:
   ```cmd
   npx next start -H 0.0.0.0 -p 3000
   ```
2. Allow port 3000 through the firewall (Administrator Command Prompt, once):
   ```cmd
   netsh advfirewall firewall add rule name="CoreTeam 360" dir=in action=allow protocol=TCP localport=3000 profile=private
   ```
   Make sure the office Wi-Fi is set to **Private** network in Windows.
3. Find the PC's address with `ipconfig` (IPv4 Address, e.g. 192.168.1.25).
   The team opens `http://192.168.1.25:3000`.

Keep `COOKIE_SECURE=false` in `backend\.env` for this option (it is plain http).
Traffic is not encrypted on the Wi-Fi, so use this only on a trusted office network.

## Option B — Over the internet with Cloudflare Tunnel (free, HTTPS)

Works from anywhere (phones on mobile data, staff at home). No router changes,
no open ports. Cloudflare provides the HTTPS certificate.

1. Install cloudflared (once):
   ```cmd
   winget install --id Cloudflare.cloudflared
   ```
   Close and reopen Command Prompt afterwards.
2. In `backend\.env` set:
   ```
   ENVIRONMENT=production
   COOKIE_SECURE=true
   ```
   and restart the backend.
3. Start the frontend (`npm start`), then in a third window:
   ```cmd
   cloudflared tunnel --url http://localhost:3000
   ```
   It prints an address like `https://random-words.trycloudflare.com`. Share that.

Notes on the free "quick tunnel":
- The address changes every time cloudflared restarts, and Cloudflare offers no uptime
  guarantee for quick tunnels. It is meant for testing.
- For a permanent address such as `crm.yourcompany.com`, use a named tunnel. It needs a free
  Cloudflare account and a domain whose DNS is managed by Cloudflare. Ask for the steps when
  you are ready.
- The login page is reachable by anyone who has the link. Logins are protected by strong
  password hashing and attempt limits, but keep the link within the team.
- With `COOKIE_SECURE=true`, logging in through plain `http://192.168.x.x:3000` will not
  work. Everyone, including you, should use the https address. `http://localhost:3000` on the
  server PC itself still works in Chrome and Edge.

## Windows to keep open while hosting

| Window | Command |
|---|---|
| 1 Backend | `cd backend` → `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` |
| 2 Frontend | `cd frontend` → `npm start` (after `npm run build`) |
| 3 Tunnel (Option B only) | `cloudflared tunnel --url http://localhost:3000` |

Making these start automatically with Windows comes in Phase 8.
