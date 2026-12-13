# Sales Order to Dispatch — Yes Print

This module follows the "Sales Order to Dispatch" workflow blueprint (v1.0, 14 Nov 2026). It was built in five phases:

| Phase | Covers | Status |
|---|---|---|
| **O1** | Work roles, vendors, sales order entry, management review (modify / reject / approve with designer) | **Done (v1.7)** |
| **O2** | 30-minute customer call, design versions, customer approval, the 2-rejection lock with Lallan's permission, salesperson review | **Done (v1.8)** |
| **O3** | Plate, printing and paper, lamination, creasing and die cutting, pocklet and clipping | **Done (v1.9)** |
| **O4** | Packaging, bill matching, dispatch approval, dispatch and delivery | **Done (v2.0)** |
| **O5** | Pipeline board, stage targets and delay alerts, call compliance, vendor turnaround, exports, Claude order lookup | **Done (v2.1)** |
| v2.7 | GST bills, view-only design previews, plate for designers, Vendors and Designers boards | **Done (v2.7)** |

## Decisions used

| # | Question | Decision |
|---|---|---|
| 1 | Who approves | Satish or Lallan can approve or reject on his own. |
| 2 | Management modifies an order | The salesperson gets an FYI notification. No acknowledgement is needed. |
| 3 | 30-minute timer | It starts when the designer is assigned (at approval). |
| 4 | Design rejections | Two in total across all versions (Phase O2). |
| 5 | Customer design approval | The designer records it and attaches proof (Phase O2). |
| 6 | Packaging In-charge | Set per person with the "Packaging In-charge" work role. More than one person can have it, as a backup. |
| 7 | Production logins | One login per department head or supervisor. Labourers don't need accounts. |
| 8 | Bill matching | Since v2.7 the GST bill can be made in CoreTeam 360 (**Make bill**), which fills the bill number, date and quantity. A bill from other software can still be typed in (Phase O4). |
| 9 | Target times per stage | Boss sets hours per stage in **Settings → Sales order stage targets** (Phase O5). |

## Work roles

Each person can have several roles. Set them in **Employee Management → Edit → Work roles in Sales Orders**. The Boss can do everything, and his actions are logged under his name.

| Role | Can (Phase O1) |
|---|---|
| Salesperson | Create orders, save drafts, submit, correct returned orders, see own orders |
| Management approver | See all orders, **modify** (remark required, old and new values kept), **reject** (reason required), **approve** (designer required), cancel, manage vendors |
| Designer | See orders assigned to them; log calls; update design status; send versions; record the customer's answer; ask for permission after 2 rejections |
| Design escalation approver (Lallan) | See all orders; allow or refuse another version after 2 rejections |
| Plate (Lallan) | Update the plate (Pending → In process → Sent); mark any production step "not required" |
| Printing | Update printing: vendor, status, printed quantity, dates |
| Paper arrangement | Update paper: type, GSM, size, required and arranged quantity, supplier, received or shortage |
| Lamination | Update lamination: vendor, type, sent and received quantities and dates |
| Creasing & die cutting | Update creasing and die cutting, each with its own vendor, quantities and dates |
| Pocklet & clipping | Update pocklet and clipping: person or team, processed and rejected quantities, dates |
| Packaging in-charge | Pack, verify quantity, match the bill, then approve or reject dispatch readiness (Phase O4) |
| Dispatch | Sees only orders approved for dispatch. Enters transporter, LR, vehicle, packages and quantity, then marks dispatched, in transit and delivered (Phase O4) |

Production staff can open orders from the plate stage onwards, and see their work in **Sales Orders → My work queue**. They can't see orders that are still in sales, review or design.

Every rule is checked on the server, not only hidden in the screens. Someone without the role gets "not allowed" even if they type the address directly.

## What happens to an order (O1)

1. **Salesperson** goes to **Sales Orders → New sales order** and fills in the customer, product and specifications, design needs and delivery details. Typing a phone number used before shows that customer's previous orders, with **Use details** to fill in the address and GSTIN.
2. They click **Submit for approval**. This gives the order the status *Pending Management Approval*, and **Satish and Lallan are notified**. *Save as draft* keeps it private until it's ready.
3. **Management** opens the order from **Sales Orders → Needs review**:
   - **Modify:** change any field and write the reason. The timeline shows each old value crossed out next to the new value, with who changed it and when, and the salesperson is informed.
   - **Reject:** a reason is required. The order goes back to the salesperson as *Returned to Sales – Correction Required*. They correct it and click **Resubmit**.
   - **Approve & assign designer:** approval cannot finish without a designer. The status becomes *Approved – Designer Assigned*, the designer's phone rings ("Call the customer within 30 minutes"), and the salesperson is told who the designer is.
4. **Cancel** (management or Boss): a reason is required, and the salesperson and designer are told.

Each order has a unique ID (**SO-0001**), a **12-step progress tracker**, a **documents** section (customer matter, proofs, bills, vendor challans, dispatch papers) and a **timeline** that can't be edited or deleted, even directly in the database.

## Design stage (O2): blueprint stages 3–5

**Stage 3: Customer call within 30 minutes.** The 30 minutes start when management approves the order and assigns the designer.
- The designer's order page shows a live countdown: "Call within 24:10". It turns amber in the last 10 minutes and red once overdue.
- The designer logs every call with one of three results: **Called – Connected**, **Called – Not Connected**, or **Customer Callback Required** (with the call-back time). A remark is required. "Called at" can be set if the call was made a few minutes earlier.
- CoreTeam 360 checks every minute:
  - **10 minutes before the deadline**, the designer's phone gets a reminder.
  - **At the deadline with no call logged**, the designer and management (Satish, Lallan) get "Call deadline missed". The order and its timeline record it. This happens once per order.
- A call logged after the deadline is marked "after the 30-minute deadline" in the timeline.
- Management can **change the designer**, for example if someone is on leave. If no call was made yet, the new designer gets a fresh 30 minutes.

**Stage 4: Designing and customer approval.** The designer can only start after logging a call.
1. **Mark matter received** and **Mark template selected**.
2. **Send a version.** Upload the design file and choose how it was shared (WhatsApp, email, in person). Only one version can wait for the customer at a time.
3. **Record the customer's answer.** If **approved**, the version is **locked as the production reference**. If **rejected**, what the customer wants changed is required. In both cases a proof such as a WhatsApp screenshot can be attached.
4. **Rejection limit.** The customer can reject **2 versions**. After the 2nd rejection, sending is **blocked**. The designer clicks **Ask Lallan Sir for permission** and writes a reason. Lallan gets a notification, and his **Needs my permission** tab shows the order. He chooses **Allow one more version** or **Refuse**, and a reason is required to refuse. Each permission allows **one** more version, so if that version is rejected too, the order is blocked again.
5. The **rejection counter never resets**. Uploading new files doesn't change it. Every version, rejection comment and permission decision is kept. Sent design files can't be deleted.

**Stage 5: Salesperson review.**
- When the customer approves, the salesperson is notified, and the order appears in their **To review** tab.
- They check the approved version against the order. **Approve for plate** moves the order to plate processing and notifies Lallan Sir.
- If the design doesn't match the order (for example a wrong quantity printed on it), **Design doesn't match** sends it back to the designer with a reason. This does not count as a customer rejection.

## Production stage (O3): blueprint stages 6–10

**Plate (Lallan Sir).** After the salesperson approves, the order waits at **Plate**.
- Lallan marks **Plate in Process**, then **Plate Sent**. A plate vendor is optional, and the date and time are recorded automatically.
- Plate Sent opens production: CoreTeam 360 creates the production steps and notifies the printing and paper teams.
- The plate status can't go backwards.

**Production steps.** Each step has its own card on the order page, and only that department can update it:

| Step | Status options (from the blueprint) | Recorded |
|---|---|---|
| Printing | Pending → Vendor Assigned → Printing In Progress → Printing Completed | vendor and contact, printed quantity, start and completed dates |
| Paper arrangement | Paper Pending → Paper Arranged → Paper Received, or Paper Shortage / Issue at any point | paper type, GSM, size, required and arranged quantity, supplier, received quantity |
| Lamination | Pending → Vendor Assigned → Sent → In Progress → Completed → Received Back | vendor, lamination type, sent and received quantities and dates |
| Creasing | Pending → Vendor Assigned → Sent for Creasing → Creasing Completed | vendor, quantities, dates |
| Die cutting | Pending → Vendor Assigned → Sent for Die Cutting → Die Cutting Completed → Material Received | its own vendor, quantities, dates |
| Pocklet & clipping | Pending → In Progress → Completed | person or team, processed and rejected/damaged quantity, dates |

Rules, all checked on the server:
- **Order of work.** Printing and paper run side by side. Lamination starts after printing is complete, creasing after lamination, die cutting after creasing, and pocklet & clipping after die cutting. A department can assign its vendor early, but can't mark work started until the earlier step is finished.
- **Required details per status.** "Vendor Assigned" and "Sent" need a vendor. "Sent" needs the quantity sent, "Received" the quantity received, and "Completed" the quantity done. A paper shortage needs a remark. The rejected quantity can't be more than the processed quantity.
- **Vendors must offer the service.** A vendor can only be chosen for a step their vendor entry lists, for example lamination.
- **Statuses only move forward.** The one exception is paper, which can switch between Arranged/Received and Shortage. Corrections go in the remarks.
- **Dates fill in by themselves** when a status is reached (for example "Sent" sets today's sent date), unless someone enters a date.
- **Steps the order doesn't need are skipped automatically.** Lamination is skipped when the order says no lamination. Pocklet & clipping is skipped when no pocket, clip or spine option is ticked. The department, or Lallan, can also mark a step **Not required** with a reason, as long as work hasn't started, and can reopen it if it turns out to be needed. Printing can never be skipped.
- **Next department notified.** When a step finishes, the next department gets "Lamination can start: SO-0012", and so on.
- **Production finished.** When every step is finished or not required, the order moves to **Packaging**, and the Packaging In-charge is notified.
- **Everything on record.** Every change appears in the order timeline with the old and new values (vendor, quantities, dates, status), who made it and when. Vendor challans can be attached under Documents → Vendor challan.

## Packaging and dispatch (O4): blueprint stages 11–12

**Packaging (Packaging In-charge).** When production finishes, the order arrives at **Packaging** and shows up in the in-charge's **My work queue**.

| Status | What it needs |
|---|---|
| Pending → Packaging In Progress | nothing |
| Quantity Verification | the packed quantity. Shortage, excess and damaged can be entered too. |
| Bill Matching | the bill number, bill date and billed quantity, taken from your billing software |
| Packaging Completed | specifications checked, packaging condition OK, number of packages, and **packed quantity = billed quantity** |

- The card shows the ordered quantity and the quantity that came out of the last production step, for comparison.
- If the bill doesn't match, completion is blocked with a message such as "Packed quantity (1000) does not match the billed quantity (980)".
- Statuses only move forward. Corrections go in the remarks.

**Dispatch approval gate.** After packaging is completed, the order shows **Packaging Completed – Pending Dispatch Approval**. Other packaging in-charges are notified.
- **Approve for dispatch** works only when every check is done. Anything missing is listed on the card.
- **Reject – needs correction** requires a reason. The order goes back to packaging marked **Rejected – Correction Required**, and the rejection count goes up. It stays marked until packaging is completed again.
- The database itself refuses any dispatch entry on an order that isn't approved.

**Dispatch (dispatch team).** The dispatch team sees an order only after it's approved. They can't see orders in sales, design, production or packaging.

| Status | What it needs |
|---|---|
| Ready for Dispatch | set automatically on approval. The delivery address, packages and quantity are pre-filled from the order and packing. |
| Dispatched | transporter or courier (typed in, or picked from vendors with the transport service), LR / tracking number, packages, quantity (no more than packed) and delivery address. Vehicle number is optional. The date defaults to today. |
| In Transit | nothing more |
| Delivered | who received the material. The delivery date defaults to today and can't be before the dispatch date. |

- **Delivered** marks the order **Order Completed**.
- The salesperson and management are notified on **Dispatched** (with transporter and LR number) and on **Delivered**.
- Every packaging, approval, rejection and dispatch change is in the timeline with old → new values, who made it and when. Bills, challans and dispatch documents can be attached under Documents.

## Pipeline, delays and reports (O5)

**Order pipeline** (menu: *Order Pipeline*, for the Boss, Satish and Lallan) shows every open order as a card in its stage column: Sales, Management Review, Design call, Designing, Sales Review, Plate, Production, Packaging, Dispatch.
- Each card shows how long the order has been in that stage, a bar against the stage target, and the delivery date. Delivery dates in the past are shown in amber.
- Delayed orders are outlined in red and sorted to the top. **Show only delayed orders** filters the board. It refreshes every minute.
- Drafts are not shown. Other staff can't open the board or the reports.

**Stage targets.** The Boss sets the hours allowed per stage in **Settings → Sales order stage targets** (0 = no target). Defaults:

| Stage | Default |
|---|---|
| Management Review | 4 h |
| Design Assignment & Call | 4 h |
| Designing | 72 h |
| Sales Review | 8 h |
| Plate | 24 h |
| Production | 120 h (5 days) |
| Packaging | 24 h |
| Dispatch (until delivered) | 72 h |

**Delay alerts.** CoreTeam 360 checks every minute. When an order passes its stage target, management and the people handling that stage get **one** alert: "Delayed in Plate — SO-0012". The people handling a stage are the designer, the salesperson, the plate, packaging or dispatch role, or the production departments with open steps. The alert is also logged in the order timeline. A new stage starts a new clock.

Stage times are recorded by the database itself whenever an order changes stage, so they are correct whichever screen or Claude moved it. Existing orders get their history rebuilt from the timeline during the update.

**Sales order reports** (button on the pipeline, or `/admin/orders/reports`). Pick 7 days, 30 days, this month, 90 days or your own dates:
- **Summary:** orders submitted, completed and cancelled; open and delayed now; average lead time from submit to delivered; on-time delivery % (delivered on or before the delivery date).
- **Time in each stage:** average and longest time, % within target, how many are in the stage now and how many are delayed.
- **30-minute call compliance per designer:** called on time, late or missed, and the average minutes to the first call.
- **Design versions per designer:** versions sent, approved, rejected, versions per order, first-time approval %, extra versions allowed by Lallan.
- **Vendor turnaround:** per vendor and process, jobs, finished and open jobs, average days from sent/started to received/completed, the oldest open job, quantity sent and rejected.
- **Salespeople:** orders submitted, returned by management, completed, open and cancelled.
- **Delayed now:** a list with links to each order.

**Export to Excel** downloads every section as its own sheet. Each section also has a **CSV** button.

**Claude.** The Boss-only Claude connector has a new read-only tool, **find_orders**. Ask Claude things like "Where is SO-0012?", "Which orders are stuck?" or "Orders for Dr Mehta". It can't change orders.

## Vendors

Go to **Vendors** in the menu (Boss and management). Add printing, paper, lamination, creasing, die-cutting and transport partners with their contact details. Phase O3 uses this list when assigning work.

## Update steps (v1.7)

In cmd:

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v1.7\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
python -m app.cli seed-order-roles --examples
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

`seed-order-roles` gives **Satish** the Management + Salesperson roles and **Lallan** the Management + Design escalation + Plate roles.

With `--examples` it also creates **example logins** for testing, and prints their temporary passwords once:

| Login | Name | Roles |
|---|---|---|
| `ex.sales` | Rahul Sales (example) | Salesperson |
| `ex.designer1` / `ex.designer2` | Neha / Karan Designer (example) | Designer |
| `ex.printing` | Printing Head (example) | Printing, Paper |
| `ex.finishing` | Finishing Head (example) | Lamination, Creasing & die cutting, Pocklet & clipping |
| `ex.packaging` / `ex.packaging2` | Packaging In-charge / Backup (example) | Packaging In-charge |
| `ex.dispatch` | Dispatch Desk (example) | Dispatch |

When the real people are set up, deactivate the example accounts in Employee Management. To skip the examples, leave out `--examples`.

## Quick test

1. Log in as `ex.sales` and create an order for a file cover with a pocket, 1000 pcs, with a delivery date. Submit it.
2. Log in as `satish`. The bell shows "New sales order SO-0001". Open it and **Reject** it with a reason.
3. As `ex.sales`, open **Returned to me**, edit the order and **Resubmit**.
4. As `lallan.kumar`, **Modify** the quantity with a remark, then **Approve** with designer Neha.
5. As `ex.designer1`, the order shows under **Assigned to me**, with the call deadline.
6. Check the timeline: every step is listed, and the quantity change shows old and new values.

## Update steps (v1.8: Phase O2)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v1.8\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

### Quick test of O2
1. Approve an order with designer Neha (`ex.designer1`). Log in as Neha and watch the countdown. Log a call: Connected, with a remark.
2. Mark matter received. Send version 1 (any PDF or image). Record **Customer rejected** with feedback. Do the same for version 2. The order is now **blocked**.
3. Click **Ask Lallan Sir for permission**. Log in as `lallan.kumar`, open **Needs my permission**, and click **Allow one more version**.
4. As Neha, send version 3 and record **Customer approved**, attaching a screenshot. Version 3 shows **Locked for production**.
5. As the salesperson, open **To review** and click **Approve for plate**. Lallan gets "Ready for plate".
6. To test the missed-call alert, approve a new order and wait 30 minutes without logging a call. Neha gets a reminder 10 minutes before the deadline, and Satish and Lallan get "Call deadline missed" at the deadline.

## Update steps (v1.9: Phase O3)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v1.9\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

### Quick test of O3
1. In **Vendors**, add one printing vendor, one lamination vendor, and one vendor with both creasing and die cutting.
2. Take an order through O2 up to **Approve for plate** (or use one that is already there). As `lallan.kumar`, mark the plate **in process**, then **sent**.
3. As `ex.printing`, open **My work queue**. Update printing: choose the vendor, then In Progress, then Completed with the printed quantity. Update paper to Received with the quantity.
4. As `ex.finishing`, update lamination (Sent, then Received Back), creasing, die cutting, and pocklet & clipping.
5. When the last step is done, the order shows **Packaging** and `ex.packaging` gets "Ready for packaging".

## Update steps (v2.0: Phase O4)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.0\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

### Quick test of O4
1. Take an order through O3 until it shows **Packaging** (or use one that is already there).
2. As `ex.packaging`, open **My work queue** and the order. Move to Packaging In Progress, then Quantity Verification with the packed quantity.
3. Enter the bill number, date and a **different** billed quantity, then move to Bill Matching. "Mark packaging completed" stays blocked. Correct the billed quantity, tick both checks, enter the packages and complete it.
4. Click **Reject – needs correction** with a reason. The order goes back to packaging. Complete it again, then **Approve for dispatch**.
5. As `ex.dispatch`, the order now appears in **My work queue**. Enter the transporter and LR number, mark it Dispatched, In Transit, then Delivered with "Received by". The order shows **Order Completed**, and the salesperson gets the Dispatched and Delivered notifications.

## Update steps (v2.1: Phase O5)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.1\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

In Claude, open the CoreTeam 360 connector and reconnect it (or start a new chat) so Claude sees the new find_orders tool.

### Quick test of O5
1. As the Boss, open **Settings → Sales order stage targets** and set Management Review to 1 hour. Save.
2. Submit an order as `ex.sales` and leave it for just over an hour. Satish and Lallan get "Delayed in Management Review", and the card turns red on **Order Pipeline**.
3. Open **Order reports** and check the summary and tables. Click **Export to Excel** and open the file.
4. In Claude, ask "Which sales orders are delayed?"
5. Set the target back to 4 hours.

## v2.7: bills, design previews, plate for designers, vendor and designer boards

**Bills.** See [BILLS.md](BILLS.md). Orders past management approval show **Make bill** (order page) and appear in **Orders without a bill** on the salesperson's dashboard. Saving a bill fills Packaging → bill number, date and billed quantity.

**Design preview, view only.**
- **Salesperson:** while an order waits for their review, the customer-approved design shows on their dashboard under **Designs to review**, with **Approve for plate** and **Doesn't match** buttons. It also shows in the order's "Your review" card.
- **Lallan Sir (management / plate):** after the salesperson approves, the design shows under **Approved designs — ready for plate** on his dashboard, and in the order's Plate card.
- The picture is drawn with the viewer's name, the order code and the date across it. It can't be right-clicked, dragged or long-pressed to save. A screenshot is still possible, but it shows who took it.
- Downloading a design file is only for the Boss, the order's designer and the plate / production teams. For everyone else the file shows "View only".
- PDF designs can't be previewed (the app blocks page framing for security). The box asks for a JPG/PNG version instead.

**Plate for designers.** A designer's dashboard shows **My designs at plate & production**: the plate status, vendor, dates and remarks for their own orders. It is view-only.

**Expected back on.** Every vendor step in Production (plate excluded) has an **Expected back on** date.

**Vendors Board** (Boss and management):
- Shows every active vendor with their open jobs below their name: plate jobs at the plate step, and production steps with a vendor that aren't finished.
- Each job is due on its "Expected back on" date, or the order's delivery date if that's empty. Overdue jobs are red; jobs due today are amber.
- Point at a job to see its design in a lightbox, or tap the eye on a phone. Click the job to open the full order.

**Designers Board** (Boss and management):
- Shows every designer with their open design jobs below their name: assigned, call due / called, versions sent, rejections, who it's waiting on, and the delivery date.
- Hover and click work the same way as on the Vendors Board.

## Update steps (v2.7, database change)

```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.7\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

Then, as the Boss: **Settings → Billing businesses → Yes Print → Set up** (company name, address, state Punjab, GSTIN, prefix, bank details).

## v2.8: old orders and order amounts

**Old orders** are orders from before the CRM, entered now. They follow the normal steps: management review, Satish or Lallan Sir assigns a designer, then design, plate, production, packaging and dispatch. They differ in these ways:
- **Alerts:** no 30-minute call timer, no missed-call alert and no stage delay alerts. They are never shown as "delayed" or "delivery overdue".
- **Notifications:** no "new sales order" notification for each one. Work notices still go to the person who must act, for example a designer when an old order is assigned to them.
- **Reports:** they are left out of performance reports (stage times, call compliance, on-time delivery).
- **Missing details:** the phone and delivery date can be empty, and past dates are allowed. Orders with no phone show **Phone needed**.
- **Labels:** each one shows an **Old** tag with its original number and date. The **Old + new / New only / Old only** filter is next to the stage filter.

**Import from Sale Order PDFs** (Boss and management): **Sales Orders → Import old orders → Choose PDFs (or a zip)**.
- Every PDF is read: customer, Order By (the salesperson), order no., date, due date, items, lamination and pocket, total and advance.
- A preview shows each order. Rows marked red can't be imported (for example, no item found, or the order no. was already imported). Rows marked amber need a salesperson chosen, when "Order By" doesn't match a salesperson.
- **Import** creates each order in its salesperson's account at **Management Review**, with the PDF attached. You and management get one summary notification, and each salesperson gets "N of your old orders were added".
- **Several items on one PDF:** the first item is the product and quantity, and all items are listed in Product details.
- **Pocket:** if the PDF says "with pocket" but not which side, the order gets a right pocket. The preview says so.
- **Big batches:** PDFs are sent in batches of 40 behind the scenes, so hundreds can be imported at once.

**One old order by hand:** in **New sales order**, tick **This is an older order being entered now** and enter the old number and date.

**Amounts (all orders):** Rate per unit, Order amount and Advance received, with the balance worked out. The advance can't be more than the order amount.

### Update steps (v2.8)
```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.8\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
pip install -r requirements.txt
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

## v2.9: payment proofs (three checkpoints)

Every order has a **Payments** section. The salesperson adds each payment with:
- a **proof**: a photo or screenshot of the UPI or bank transfer, the cheque, or the cash receipt;
- the **amount**, **mode** (UPI / bank / cash / cheque / card), **date**, and the transaction or cheque number.

The section shows the order amount, received, verified and balance.

| Checkpoint | The salesperson must attach it before… | It must be **verified** before… |
|---|---|---|
| 1. Advance | **Submit for approval** (on the New sales order form, or the order's Payments section) | management can **approve** the order |
| 2. 2nd payment | **Approve for plate**, after design | **plate work** starts (In process / Sent) |
| 3. Final payment | after **packaging is completed**, when the salesperson is notified "Final payment needed" | **dispatch** is approved. The order must also be fully paid (balance ₹0) |

**Rules:**
- **Verifying:** only the **Boss** and anyone with the **Accounts** role can check a proof. They see a **Payments to check** box on their dashboard and can **Verify**, or **Reject** with a reason. A rejected proof doesn't count, and the salesperson has to attach a correct one.
- **Who is told:**
  - each new proof notifies the Boss and Accounts;
  - a verify or reject notifies the salesperson;
  - when a verification unlocks the next step, the next team is told (management, plate, or the packaging in-charge).
- **Paid in full:** once verified payments cover the whole order amount, the remaining checkpoints pass by themselves.
- **No skipping:** there is no way to skip a payment. Amounts above the balance are refused. If the price changed, management corrects the order amount first.
- **Fixed once saved:** payment proofs can't be edited or deleted, and the database blocks it too. A wrong one is rejected with a reason.
- **Order amount:** new orders need an Order amount before they can be submitted.
- **Old orders:** the advance on the imported PDF counts as a verified payment 1. Old orders imported without an advance need an advance proof before approval.
- **Salesperson's dashboard:** a **Payment proofs needed** box lists their orders waiting for a proof, including ones with a rejected proof.

**Accounts role:** tick **Accounts (verifies payment proofs)** in Employee Management, for example for Lallan Sir and the accounts person. People with this role see all orders (read-only) and the Payments to check box.

### Update steps (v2.9)
```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.9\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
pip install -r requirements.txt
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```

## v2.10: bank reconciliation

Every day, the bank statement is uploaded in **Bank Reconciliation** (menu) by the Boss, Hitesh, or anyone with the **Accounts** or **Uploads bank statements** role. Use the Excel (.xls / .xlsx) or CSV file downloaded from net banking. It was tested with the AU Small Finance Bank download.

**Reading the statement:** only **money received** (credit) lines are read: date, amount, the reference number (UPI Ref No. / UTR / cheque no.) and the narration. Uploading the same statement again is harmless, because lines already read are skipped. The account number is taken from the statement.

**Matching:** a salesperson's payment proof matches a bank line when **the reference number is on that line, the amount is the same, and the dates are within 3 days** (10 days for cheques). One bank line can match only one payment.

| Result | What happens |
|---|---|
| **Matched** | The payment is **verified automatically**, with no Verify click, and shows **Bank confirmed ✓**. The order moves on as with any verified payment, and the salesperson is notified. |
| **Not found in bank** | When a statement covers the payment date and the payment isn't in it, the payment stays unverified and shows **Not found in bank**. **The Boss, Satish, Lallan Sir and the salesperson are notified**, once per payment. UPI and bank payments are checked from the next day's statement; cheques after 3 working days. |
| **No reference number** | The payment can't be checked against the bank, so it is flagged the same way. |
| **Same reference twice** | Refused when the proof is added: one payment can't be used on two orders. |

**The rest of the system:**
- **Reference number required:** UPI, bank, card and cheque proofs need the UTR / UPI Ref No. or cheque number. For PhonePe, use the **UTR**, not the "T…" transaction ID.
- **Cash** isn't in the bank, so the Boss or Accounts verify cash proofs by hand, as before.
- **Late proofs:** a proof added after its statement was already uploaded is matched straight away.
- **Money received with no proof:** credits from the last 30 days that no salesperson has claimed are listed on the page.
- **Reminder:** at 8 pm, if no statement was uploaded that day, the uploaders get a reminder.
- **Privacy:** statements are visible only to the Boss, Accounts and statement uploaders. Salespeople only see Bank confirmed / Not found on their own payments.

### Update steps (v2.10)
```
cd /d D:\yes\coreteam360-phase1\coreteam360
powershell -ExecutionPolicy Bypass -File scripts\stop-coreteam.ps1
powershell -ExecutionPolicy Bypass -File scripts\backup.ps1
xcopy /E /Y "%USERPROFILE%\Downloads\coreteam360-v2.10\coreteam360\*" "D:\yes\coreteam360-phase1\coreteam360\"
cd backend
pip install -r requirements.txt
python -m alembic upgrade head
cd ..\frontend
npm run build
cd ..
powershell -ExecutionPolicy Bypass -File scripts\start-coreteam.ps1
```
Then, in **Employee Management → Edit Hitesh**, tick **Uploads bank statements**.
