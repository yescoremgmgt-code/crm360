# Daily lead report (v2.5)

Every day, Hitesh reports the leads and ad spend of the last **24 hours, from 10:00 am to 10:00 am** (v2.6.1). CoreTeam 360 works out the cost per lead (CPL), reminds him, alerts the Boss if it's missing, and keeps a full history with charts and Excel export.

## One-time setup (Boss)

1. Go to **Settings → Daily lead report → Who fills it** and tick **Hitesh**. You can tick a backup person too.
   - Same thing as: **Employee Management → Edit Hitesh → Daily reports → Fills the daily lead report**.
   - Hitesh gets a notification: "You now fill the daily lead report".
2. Optional: change the **window time** (default **10:00 am**) and **due time** (default **11:00 am**).

Hitesh then sees **Lead Report** in his menu and a card on his dashboard. You see **Lead Reports** in your menu and a card on your dashboard.

From v2.5.1, Hitesh's menu updates by itself within a few seconds when he returns to the app, with no logout needed. If it still doesn't show, he should close the app fully and open it again.

## The 24-hour window (v2.6.1)

- **What a report covers:** the 24 hours from **10:00 am to 10:00 am the next day**. The report called **5 Nov** covers **5 Nov 10:00 am → 6 Nov 10:00 am**.
- **On every screen** (dashboard, list, report page, notifications, Excel) the full window is shown, for example "05 Nov 10:00 am – 06 Nov 10:00 am".
- **When it can be filled:** only once its window has ended, so on 6 Nov after 10:00 am. It's due by **11:00 am** that day.
- **Settings:** the Boss can change both times in **Settings → Daily lead report** ("24-hour window starts at" and "Due by"). The due time can't be earlier than the window time.
- **Past records:** use the same rule. In the Excel template, **From date** is the day the window starts: for 5 Nov 10 am – 6 Nov 10 am, write 05-11-2026. The import preview shows each full window, so it's easy to check.

## Filling the report (Hitesh)

1. Open **Lead Report → Fill yesterday's report**. Other days can be picked with the date box.
2. For each source, add a row:

   | Business ▾ | Platform ▾ | Leads | Amount spent (₹) | Campaign / note |
   |---|---|---|---|---|
   | Yes Print | Meta | 42 | 3150 | File covers |
   | Yes To Pharma | Meta | 30 | 2400 | |
   | YCE Network | Google | 9 | 1800 | Dental search |
   | Yes Print | Website | 12 | 0 | |

   - **Platform** is a dropdown with only **Meta, Google and Website**.
   - **Business** is a dropdown with **Yes Print, YCE Network, Yes To Pharma and Other**.
   - **+ Add row** adds as many rows as needed, and the same platform can appear more than once (one row per campaign).
3. As he types, the page calculates the **cost per lead** for each row, for each platform, and for the total.
   - A row with spend but no leads shows **"No leads"** in red.
   - Leads with ₹0 spend (website or organic) show **"Free"**.
4. Optional: add remarks, for example "Pharma campaign paused at 2 pm", and after saving, an **Ads Manager screenshot**.
5. Click **Submit report**. The Boss gets "Lead report 16 Nov from Hitesh · Leads 93 · Spent ₹7,350 · CPL ₹79.03".

## Adding past records (v2.6)

Hitesh can add older lead records, for example the last few months, in one go.

1. **Lead Report → Add past records → Download Excel template.**
2. Fill one row per business and platform per day:
   - **Date** (16-11-2026), **Business**, **Platform**, **Leads**, **Amount spent**, and an optional campaign note.
   - Business and Platform are dropdowns in the file; Platform only allows **Meta, Google, Website**. "Facebook" and "Instagram" are read as Meta.
   - Delete the two example rows.
3. **Upload** the file (.xlsx or .csv, up to 5,000 rows).
4. CoreTeam 360 shows every day it found, with its leads, spend and cost per lead, and lists any rows it can't use, for example "Row 6: platform must be Meta, Google or Website".
   - **Nothing is saved yet.**
   - Days that already have a report are **skipped, never overwritten**.
5. Click **Import**. The Boss gets one notification, for example "Hitesh added past lead records: 45 days (1 Oct – 14 Nov) · Leads 3,200 · Spent ₹2,40,000".

A single old day can also be filled by opening that date on the report page.

**Past records:**
- Days before **"Daily reporting started on"** count as **Past records**. They're never late or missing.
- That date is set automatically when this version is installed. The Boss can change it in **Settings → Daily lead report**.
- Days before it with no data show **No record** and are not counted as missing.

## Rules

- **What a report covers:** one report per day, for that full day (midnight to midnight, India time). It's due the next day by the due time.
- **Status:**
  - **Submitted on time** · **Submitted late** · **Missing** · **Not due yet**.
  - A missing day can still be filled in later; it shows as *late*.
- **Reminders:**
  - Hitesh gets a reminder **30 minutes before** the due time.
  - At the due time, if nothing has come in, the **Boss gets "Lead report not submitted"** and Hitesh gets "overdue". This happens once per day.
- **Corrections:**
  - Hitesh can correct a report until midnight of the day it's due. After that it's **locked**.
  - **Only Hitesh (the reporter) enters or corrects figures.** The Boss can't fill or edit reports; this is enforced by the server.
  - If a locked report needs fixing, the Boss clicks **Let Hitesh correct it**, which unlocks it for Hitesh until midnight today. Hitesh is notified.
  - Every submission and correction is in the **Activity Logs**, with the old and new totals and rows.
- **Who can see it:** only the Boss and the people with the *Daily lead report* role. Other employees can't open it.
- **Calculations:** cost per lead is always calculated by CRM (spend ÷ leads), rounded to paise. It can't be typed.

## Boss view (view-only)

The Boss sees and downloads reports. He never fills them in.

**Lead Reports** in the menu:
- **Totals for the period** (7, 30, 90 days or your own dates): leads, amount spent, cost per lead, days submitted, late and missing.
- **Charts:** leads per day by platform (Meta, Google, Website), and the cost-per-lead trend.
- **Breakdowns** by platform and by business.
- **A day-by-day table** with status. Click a day to open its **full report**:
  - every row (business, platform, leads, spend, cost per lead, note);
  - totals per platform, remarks and screenshot;
  - who submitted it, and when.
  - **◀ ▶** arrows move to the previous or next day.
  - **Download** gets that day as Excel.
- **Export to Excel:** sheets for daily totals with per-platform columns, all rows, and a summary.

**Dashboard card:** yesterday's leads, spend and CPL, overall and per platform, or "Not submitted".

**Claude:** if the Claude connector is set up, ask "What was yesterday's cost per lead?" or "Leads by platform this week?". Claude can only read the reports.

## Update steps (v2.5)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.5\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

Then do the one-time setup above: tick **Daily lead report** for Hitesh.

## Correcting a report saved under the wrong date (v2.7.3)
The Boss opens that day's report and clicks **Change date**. He picks the correct date (the 10 am start day of the 24-hour window) and writes a reason.
- The whole report moves to that day: all rows, remarks and the screenshot. The numbers don't change.
- The new day must not already have a report. If it does, check that day first.
- The change is logged, and the reporter is notified.
- To correct the numbers themselves, use **Let Hitesh correct it**.
