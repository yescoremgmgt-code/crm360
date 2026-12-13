# Create tasks by talking to Claude (Boss only)

From v1.6, the Boss can tell Claude something like:

> "Give Hitesh a high-priority task to launch the Yes To Pharma leads campaign, 40 verified leads by Friday, with milestones for creatives and going live."

Claude creates the task in CoreTeam 360. It is assigned, and Hitesh's phone rings. Claude replies with the task code and a link.

## Who can use it

Only the **Boss account**. Six separate locks enforce this:

| Lock | What it does |
|---|---|
| Boss switch | It's **off** until the Boss switches it on in *Settings → Claude connection*. Switching it off cuts every connection immediately. |
| Boss approval | Connecting opens CoreTeam 360's own login. Only an **admin (Boss)** login can click *Allow*. An employee who tries sees "Only the Boss can connect Claude", and the attempt is recorded in the Activity Logs. |
| Claude only | Only Claude's official sign-in callback (claude.ai / claude.com) can connect. Any other app is refused. |
| Re-checked every time | Every action Claude takes checks again that the token belongs to an **active Boss account** and that the switch is on. |
| Short-lived keys | Claude's access key lasts 1 hour, and the renewal key is replaced each time it is used. Only scrambled (hashed) copies are stored. |
| Audit | Tasks are recorded as created by the Boss, with a "Created a task through Claude" entry in the Activity Logs. |

Claude can only see the team and departments, search tasks, create tasks, and look up sales orders (read-only, from v2.1). It **cannot** edit, delete, approve, change orders, read chats, or change passwords.

## Set up (one time, about 5 minutes)

1. **Update CoreTeam 360 to v1.6** (steps below) and make sure `https://yescore.dpdns.org` opens.
2. In CoreTeam 360, log in as Boss and go to **Settings → Claude connection**. Click **Switch on**. Copy the address shown, `https://yescore.dpdns.org/mcp`.
3. Go to **claude.ai** and sign in with the **Boss's own Claude account**. Open **Settings → Connectors → Add custom connector**.
   - Name: `CoreTeam 360`
   - URL: paste `https://yescore.dpdns.org/mcp`
   - If Claude asks how to sign in or register, choose **Sign in** and **Register automatically**. Leave Client ID and Secret empty.
4. Click **Connect**. A CoreTeam 360 page opens. Log in as **Boss** and click **Allow**.
5. In a new Claude chat, make sure **CoreTeam 360** is enabled under the **+ → Connectors** menu, then ask for a task.

The connector also works in the Claude mobile app once it has been added on the web.

Custom connectors work on Claude's Free plan (one custom connector), Pro and Max. On a Claude Team or Enterprise plan, an Owner adds it once, and then the Boss clicks Connect.

## Using it: example requests

- "Create a task for Satish: follow up with 15 old Yes Print file-cover clients, due 20 Nov, medium priority."
- "Aditi 1 and Hitesh: Diwali creative set for the 12 dental clients, due next Wednesday, high priority. Milestones: concepts, client approval, final files."
- "What's overdue for Lallan?" (Claude can search tasks)
- "Did I already give anyone the WhatsApp API task?"
- "Where is SO-0012?" or "Which sales orders are delayed?" (read-only order lookup, added in v2.1. Claude can't change orders.)

If a name matches two people ("Aditi") or nobody, or the date is unclear, Claude asks instead of guessing.

## Turn it off

**Settings → Claude connection → Switch off** stops it instantly. **Disconnect all** removes the current connection but keeps the switch on, so Claude can connect again with Boss approval.

## Update steps (v1.6)

In cmd:

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v1.6\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
powershell -ExecutionPolicy Bypass -File scripts\setup-tunnel.ps1 -Hostname yescore.dpdns.org
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

`setup-tunnel.ps1` adds `PUBLIC_BASE_URL=https://yescore.dpdns.org` to `backend\.env`. You can also add that line by hand instead of rerunning it.

**Check it works:** open `https://yescore.dpdns.org/.well-known/oauth-authorization-server`. You should see text that starts with `{"issuer":"https://yescore.dpdns.org"`.

## Troubleshooting

| What you see | Fix |
|---|---|
| Claude says it couldn't connect or reach the server | The office PC must be on with CoreTeam 360 running. Check that the address in the "Check it works" step opens. |
| "Claude connection is off" page | Switch it on in Settings, then click Connect in Claude again. |
| "Only the Boss can connect Claude" | You were logged in as an employee in that browser. Log out, log in as Boss, and click Connect again. |
| Address in Settings starts with `http://` | Add `PUBLIC_BASE_URL=https://yescore.dpdns.org` to `backend\.env` and restart. |
| Claude says the tool failed | Ask again. If it repeats, see `logs\backend-error.log`. |
