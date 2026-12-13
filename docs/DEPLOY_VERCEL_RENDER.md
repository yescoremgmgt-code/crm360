# Deploying to Vercel (frontend) + Render (backend & database)

```
Browser ──https──► Vercel (Next.js)  ──/api/* proxied──►  Render web service (FastAPI)
                   your-app.vercel.app                     coreteam360-api.onrender.com
                                                                   │
                                                           Render PostgreSQL
```

The browser only ever talks to the Vercel address. Vercel forwards `/api/*` to Render,
so login cookies stay first-party and no secret is exposed to the browser.

## Before you start: free-tier limits (checked November 2026)

| Service | Free limit | What it means for you |
|---|---|---|
| Render web service | Sleeps after 15 min without traffic; ~1 min to wake | First person each morning waits up to a minute |
| Render web service | Files written to disk are lost on every restart/sleep | Attachments (Phase 3) will be stored in the database instead |
| Render PostgreSQL | **Expires 30 days after creation**, deleted after a further 14 days; 1 GB; no backups | Fine for a test. Upgrade (paid) or export before day 30 |
| Vercel Hobby | **Non-commercial personal use only** | A company's internal tool counts as commercial use, so Vercel's terms require the Pro plan |

Check the current prices on render.com/pricing and vercel.com/pricing.

## Step 1 — Put the code on GitHub (private repository)

1. Create a free GitHub account and a new **private** repository called `coreteam360`
   (no README, no .gitignore — the project already has them).
2. In Command Prompt:
   ```cmd
   cd /d D:\yes\coreteam360-phase1\coreteam360
   git init
   git add .
   git commit -m "CoreTeam 360"
   git branch -M main
   git remote add origin https://github.com/YOUR-USERNAME/coreteam360.git
   git push -u origin main
   ```
   `.env` files are excluded by `.gitignore`, so no passwords are uploaded. Check on
   GitHub that `backend/.env` is **not** listed.

## Step 2 — Backend + database on Render

1. Sign up at render.com with your GitHub account.
2. **New → Blueprint** → choose the `coreteam360` repository → **Apply**.
   Render reads `render.yaml` and creates:
   - `coreteam360-db` (PostgreSQL, Singapore)
   - `coreteam360-api` (the backend, Singapore), with a random `SECRET_KEY`
3. Wait until the service shows **Live**. Open
   `https://coreteam360-api.onrender.com/api/health` (use your actual service URL)
   → it should show `{"status":"ok"}`. The tables are created automatically on start.

## Step 3 — Create the boss and team accounts on the cloud database

Render's free plan has no shell, so run the setup from your own PC against the cloud database.

1. Render → `coreteam360-db` → **Connect** → copy the **External Database URL**.
2. In Command Prompt:
   ```cmd
   cd /d D:\yes\coreteam360-phase1\coreteam360\backend
   set DATABASE_URL=PASTE_THE_EXTERNAL_DATABASE_URL_HERE
   python -m app.cli create-admin --username boss --full-name "Himanshu Chopra"
   python -m app.cli seed-team
   ```
   Note the six temporary passwords. Close this window afterwards so the cloud URL is
   not reused by accident (`set` only lasts for this window).

These are new accounts: your local test data stays on your PC.

## Step 4 — Frontend on Vercel

1. Sign up at vercel.com with GitHub → **Add New → Project** → import `coreteam360`.
2. **Root Directory:** `frontend` (click Edit and choose the folder).
3. **Environment Variables:** add
   `BACKEND_URL` = `https://coreteam360-api.onrender.com` (your Render URL, no trailing slash)
4. **Deploy.** Open the `*.vercel.app` address and log in as `boss`.

If you change `BACKEND_URL` later, redeploy (Deployments → … → Redeploy), because it is
read at build time.

## Updating later

Push new code to GitHub (`git add .`, `git commit -m "Phase 3"`, `git push`).
Render and Vercel redeploy automatically; database migrations run on Render start.

## Troubleshooting

| Problem | Fix |
|---|---|
| Login page loads but login spins / fails the first time in the morning | Render was asleep; wait a minute and retry |
| "Could not reach the server" | Check `BACKEND_URL` on Vercel and that the Render service is Live |
| Render deploy fails at `alembic upgrade head` | Open the Render logs and send the error |
| Logged out immediately after login | `COOKIE_SECURE` must be `true` and you must use the https Vercel address |
