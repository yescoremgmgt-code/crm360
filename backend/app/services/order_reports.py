"""Sales orders Phase O5: pipeline board, stage target times and delay alerts, order reports and exports.

Stage times come from `order_stage_times`, which the database fills itself on every stage change.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import AppSetting, OrderDesignVersion, OrderProcess, OrderStageTime, SalesOrder, User
from app.services import orders as base
from app.services.errors import ForbiddenError, ServiceError

TARGETS_KEY = "order_stage_targets"
# Hours allowed in each stage before it counts as delayed (0 = no target). Boss can change these in Settings.
DEFAULT_TARGETS: dict[str, int] = {
    "management": 4,
    "design": 4,
    "designing": 72,
    "sales_review": 8,
    "plate": 24,
    "production": 120,
    "packaging": 24,
    "dispatch": 72,
}
BOARD_STAGES = ["sales", "management", "design", "designing", "sales_review", "plate", "production", "packaging", "dispatch"]
MAX_TARGET_HOURS = 2000


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def _today() -> date:
    return datetime.now(_tz()).date()


def can_see_reports(user: User) -> bool:
    return base.sees_all(user)


def _require(user: User) -> None:
    if not can_see_reports(user):
        raise ForbiddenError("Order reports are for the Boss and management.")


# ----------------------------------------------------------------------------- stage targets

# v2.32: the Boss's "pause order warnings" switch. Refreshed every time targets are read, which every warning check
# does first, so is_delayed() / hours_in_stage() always see the current switch.
_GATE = None


def warning_gate():
    from app.services.order_warnings import Gate

    return _GATE or Gate()


def get_targets(db: Session) -> dict[str, int]:
    global _GATE
    from app.services.order_warnings import gate

    _GATE = gate(db)
    row = db.get(AppSetting, TARGETS_KEY)
    saved = (row.value or {}).get("hours", {}) if row else {}
    return {k: int(saved.get(k, v)) for k, v in DEFAULT_TARGETS.items()}


def set_targets(db: Session, admin: User, hours: dict[str, int]) -> dict[str, int]:
    if not base.is_admin(admin):
        raise ForbiddenError("Only the Boss can change stage target times.")
    clean = get_targets(db)
    for k, v in hours.items():
        if k not in DEFAULT_TARGETS:
            raise ServiceError(f"Unknown stage: {k}.")
        if not isinstance(v, int) or v < 0 or v > MAX_TARGET_HOURS:
            raise ServiceError(f"Target for {base.STAGES[k]} must be 0–{MAX_TARGET_HOURS} hours (0 = no target).")
        clean[k] = v
    row = db.get(AppSetting, TARGETS_KEY)
    if row is None:
        row = AppSetting(key=TARGETS_KEY, value={})
        db.add(row)
    row.value = {"hours": clean}
    row.updated_at, row.updated_by_id = utcnow(), admin.id
    return clean


def hours_in_stage(o: SalesOrder, now: datetime | None = None) -> float:
    """Hours counted towards the stage target (from the last resume of order warnings, if later)."""
    start = warning_gate().stage_start(o.stage_entered_at or o.updated_at or o.created_at)
    return max(0.0, ((now or utcnow()) - start).total_seconds() / 3600)


def is_delayed(o: SalesOrder, targets: dict[str, int], now: datetime | None = None) -> bool:
    if o.is_old or getattr(o, "inactive_at", None) is not None:
        return False  # old (backlog) and inactive (v2.51) orders never count as delayed
    if o.stage_status == "with_main_order":
        return False  # v2.108: a packed part waits for its main order
    if warning_gate().paused:
        return False  # v2.32: the Boss paused order warnings
    t = targets.get(o.stage, 0)
    return t > 0 and hours_in_stage(o, now) > t


# ----------------------------------------------------------------------------- delay alerts (runs every minute)

def _stage_owners(db: Session, o: SalesOrder) -> list[int]:
    if o.stage in ("design", "designing"):
        return [o.designer_id] if o.designer_id else []
    if o.stage == "sales_review":
        return [o.salesperson_id]
    if o.stage == "production":
        from app.services.order_production import NOT_REQUIRED, PROCESSES, is_finished

        roles = {PROCESSES[p.process]["role"] for p in db.scalars(select(OrderProcess).where(OrderProcess.order_id == o.id))
                 if p.status != NOT_REQUIRED and not is_finished(p)}
        return [u.id for r in roles for u in base.people_with_role(db, r)]
    role = {"plate": "plate", "packaging": "packaging_incharge", "dispatch": "dispatch"}.get(o.stage)
    return [u.id for u in base.people_with_role(db, role)] if role else []


def watch_delays(db: Session) -> int:
    """Alert once per stage when an order goes past its target time."""
    from app.services.order_design import _SYSTEM

    targets = get_targets(db)
    live = [k for k, v in targets.items() if v > 0]
    if not live or warning_gate().paused:
        return 0
    now = utcnow()
    rows = db.scalars(
        select(SalesOrder).where(SalesOrder.stage.in_(live), SalesOrder.delay_alerted_at.is_(None), SalesOrder.is_old.is_(False),
                                 SalesOrder.stage_entered_at.is_not(None),
                                 SalesOrder.inactive_at.is_(None),  # v2.51: inactive orders aren't delayed
                                 SalesOrder.stage_status != "with_main_order")  # v2.108: a packed part just waits
    ).all()
    sent = 0
    for o in rows:
        if not is_delayed(o, targets, now):
            continue
        o.delay_alerted_at = now
        hrs = int(hours_in_stage(o, now))
        label = base.STAGES.get(o.stage, o.stage)
        base._event(db, o, _SYSTEM, "order.stage_delayed",
                    details={"stage": o.stage, "hours": hrs, "target_hours": targets[o.stage]})
        people = _stage_owners(db, o) + [u.id for u in base.people_with_role(db, "management")]
        base._notify(db, people, type="order.stage_delayed",
                     title=f"Delayed in {label} — {o.order_code}",
                     body=f"{o.customer_name}: {hrs} h in {label} (target {targets[o.stage]} h).", order=o, actor=_SYSTEM)
        sent += 1
    return sent


# ----------------------------------------------------------------------------- pipeline board

def _card(o: SalesOrder, targets: dict[str, int], now: datetime, today: date) -> dict:
    return {
        "id": o.id, "order_code": o.order_code, "stage": o.stage, "stage_status": o.stage_status,
        "status_label": base.status_label(o.stage, o.stage_status), "priority": o.priority,
        "customer_name": o.customer_name, "customer_company": o.customer_company, "city": o.city,
        "product": o.product, "quantity": o.quantity, "unit": o.unit, "delivery_date": o.delivery_date,
        "salesperson": o.salesperson.full_name if o.salesperson else None,
        "designer": o.designer.full_name if o.designer else None,
        "stage_entered_at": o.stage_entered_at, "hours_in_stage": round(hours_in_stage(o, now), 1),
        "target_hours": targets.get(o.stage, 0) or None, "delayed": is_delayed(o, targets, now),
        "inactive": o.inactive_at is not None,  # v2.51
        "delivery_overdue": bool(not o.is_old and o.inactive_at is None and warning_gate().due_counts(o.delivery_date, today)),
        "is_old": o.is_old,
    }


def pipeline(db: Session, user: User) -> dict:
    _require(user)
    targets, now, today = get_targets(db), utcnow(), _today()
    rows = db.scalars(
        base._visible(select(SalesOrder), user)
        .where(SalesOrder.stage.in_(BOARD_STAGES))
        .where(~((SalesOrder.stage == "sales") & (SalesOrder.stage_status == "draft")))
        .options(selectinload(SalesOrder.salesperson), selectinload(SalesOrder.designer))
        .order_by(SalesOrder.stage_entered_at)
    ).all()
    rows = [o for o in rows if o.stage in BOARD_STAGES and not (o.stage == "sales" and o.stage_status == "draft")]
    cols = {k: [] for k in BOARD_STAGES}
    for o in rows:
        cols[o.stage].append(_card(o, targets, now, today))
    week_ago = now - timedelta(days=7)
    completed_week = db.scalar(
        select(func.count()).select_from(
            base._visible(select(SalesOrder.id).where(SalesOrder.completed_at >= week_ago, SalesOrder.parent_id.is_(None)), user).subquery())
    ) or 0
    return {
        "columns": [{"stage": k, "label": base.STAGES[k], "target_hours": targets.get(k) or None,
                     "orders": sorted(v, key=lambda c: (not c["delayed"], -c["hours_in_stage"]))} for k, v in cols.items()],
        "open": len(rows),
        "delayed": sum(1 for o in rows if is_delayed(o, targets, now)),
        "delivery_overdue": sum(1 for o in rows if not o.is_old and o.inactive_at is None and warning_gate().due_counts(o.delivery_date, today)),
        "warnings_paused": warning_gate().paused,
        "completed_last_7_days": completed_week,
        "targets": targets,
        "generated_at": now,
    }


# ----------------------------------------------------------------------------- reports

def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    if end < start:
        raise ServiceError("The end date is before the start date.")
    if (end - start).days > 366:
        raise ServiceError("Choose a period of one year or less.")
    tz = _tz()
    return (datetime.combine(start, time.min, tz).astimezone(timezone.utc),
            datetime.combine(end + timedelta(days=1), time.min, tz).astimezone(timezone.utc))


def _in(v: datetime | None, lo: datetime, hi: datetime) -> bool:
    return v is not None and lo <= v < hi


def _avg(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 1) if xs else None


def _pct(a: int, b: int) -> float | None:
    return round(100 * a / b, 1) if b else None


def report(db: Session, user: User, start: date, end: date) -> dict:
    _require(user)
    lo, hi = _bounds(start, end)
    targets, now = get_targets(db), utcnow()
    orders = db.scalars(
        base._visible(select(SalesOrder), user).where(SalesOrder.is_old.is_(False), SalesOrder.parent_id.is_(None))  # v2.108: no parts; old orders: not in performance reports
        .options(selectinload(SalesOrder.salesperson), selectinload(SalesOrder.designer))
    ).all()
    by_id = {o.id: o for o in orders}

    # --- summary
    submitted = [o for o in orders if _in(o.submitted_at, lo, hi)]
    completed = [o for o in orders if _in(o.completed_at, lo, hi)]
    g = warning_gate()
    with_date = [o for o in completed if o.delivery_date and o.delivered_on]
    # v2.32: days while order warnings were paused don't count against the delivery date
    on_time = [o for o in with_date if o.delivered_on <= date.fromordinal(
        o.delivery_date.toordinal() + g.paused_days(o.delivery_date, o.delivered_on))]
    open_now = [o for o in orders if o.stage not in ("completed", "cancelled") and not (o.stage == "sales" and o.stage_status == "draft")]
    summary = {
        "submitted": len(submitted),
        "completed": len(completed),
        "cancelled": sum(1 for o in orders if _in(o.cancelled_at, lo, hi)),
        "open_now": len(open_now),
        "delayed_now": sum(1 for o in open_now if is_delayed(o, targets, now)),
        "avg_lead_days": _avg([((o.completed_at - o.submitted_at).total_seconds() / 3600
                                - g.paused_hours(o.submitted_at, o.completed_at)) / 24 for o in completed if o.submitted_at]),
        "on_time_delivery_percent": _pct(len(on_time), len(with_date)),
        "delivered_late": len(with_date) - len(on_time),
    }

    # --- time in each stage (stays that ended in the period)
    stays = db.scalars(
        select(OrderStageTime).where(OrderStageTime.left_at >= lo, OrderStageTime.left_at < hi,
                                     OrderStageTime.order_id.in_(list(by_id) or [0]))
    ).all()
    per_stage: dict[str, list[float]] = defaultdict(list)
    for s in stays:
        per_stage[s.stage].append(max(0.0, (s.left_at - s.entered_at).total_seconds() / 3600
                                      - g.paused_hours(s.entered_at, s.left_at)))
    stage_times = []
    for k in BOARD_STAGES:
        hrs = per_stage.get(k, [])
        t = targets.get(k, 0)
        stage_times.append({
            "stage": k, "label": base.STAGES[k], "passed": len(hrs), "avg_hours": _avg(hrs),
            "max_hours": round(max(hrs), 1) if hrs else None, "target_hours": t or None,
            "within_target_percent": _pct(sum(1 for h in hrs if h <= t), len(hrs)) if t else None,
            "in_stage_now": sum(1 for o in open_now if o.stage == k),
            "delayed_now": sum(1 for o in open_now if o.stage == k and is_delayed(o, targets, now)),
        })

    # --- 30-minute call compliance, per designer (orders assigned in the period)
    calls: dict[str, dict] = {}
    for o in orders:
        if not _in(o.designer_assigned_at, lo, hi) or not o.call_due_at:
            continue
        name = o.designer.full_name if o.designer else "—"
        c = calls.setdefault(name, {"designer": name, "assigned": 0, "on_time": 0, "late": 0, "missed": 0,
                                    "waiting": 0, "_mins": []})
        c["assigned"] += 1
        if o.first_call_at:
            ok = o.first_call_at <= o.call_due_at
            c["on_time" if ok else "late"] += 1
            c["_mins"].append(max(0.0, (o.first_call_at - o.designer_assigned_at).total_seconds() / 60))
        elif o.call_missed_at:
            c["missed"] += 1
        else:
            c["waiting"] += 1
    call_rows = []
    for c in sorted(calls.values(), key=lambda x: x["designer"]):
        mins = c.pop("_mins")
        c["avg_minutes_to_call"] = _avg(mins)
        c["on_time_percent"] = _pct(c["on_time"], c["assigned"] - c["waiting"])
        call_rows.append(c)

    # --- design, per designer (versions sent in the period)
    versions = db.scalars(
        select(OrderDesignVersion).where(OrderDesignVersion.sent_at >= lo, OrderDesignVersion.sent_at < hi,
                                         OrderDesignVersion.order_id.in_(list(by_id) or [0]))
        .options(selectinload(OrderDesignVersion.sent_by))
    ).all()
    design: dict[str, dict] = {}
    for v in versions:
        name = v.sent_by.full_name if v.sent_by else "—"
        d = design.setdefault(name, {"designer": name, "versions_sent": 0, "approved": 0, "rejected": 0,
                                     "pending": 0, "extra_permissions_used": 0, "_orders": set()})
        d["versions_sent"] += 1
        d[v.result if v.result in ("approved", "rejected") else "pending"] += 1
        d["extra_permissions_used"] += int(bool(v.used_permission))
        d["_orders"].add(v.order_id)
    design_rows = []
    for d in sorted(design.values(), key=lambda x: x["designer"]):
        n = len(d.pop("_orders"))
        d["orders"] = n
        d["versions_per_order"] = round(d["versions_sent"] / n, 1) if n else None
        d["first_time_approval_percent"] = None
        design_rows.append(d)
    firsts = defaultdict(lambda: [0, 0])  # designer -> [approved at v1, orders with v1]
    for v in versions:
        if v.version_no == 1 and v.result in ("approved", "rejected"):
            f = firsts[v.sent_by.full_name if v.sent_by else "—"]
            f[1] += 1
            f[0] += v.result == "approved"
    for d in design_rows:
        a, n = firsts.get(d["designer"], (0, 0))
        d["first_time_approval_percent"] = _pct(a, n)

    # --- vendor turnaround (jobs sent or started in the period)
    procs = db.scalars(
        select(OrderProcess).where(OrderProcess.vendor_name.is_not(None), OrderProcess.order_id.in_(list(by_id) or [0]))
    ).all()
    from app.services.order_production import PROCESSES, is_finished

    vend: dict[tuple[str, str], dict] = {}
    for p in procs:
        begun = p.sent_on or p.started_on
        if begun is None or not (start <= begun <= end):
            continue
        key = (p.vendor_name, p.process)
        r = vend.setdefault(key, {"vendor": p.vendor_name, "process": PROCESSES[p.process]["label"], "jobs": 0,
                                  "finished": 0, "open": 0, "qty_sent": 0, "qty_rejected": 0, "_days": [],
                                  "oldest_open_days": None})
        r["jobs"] += 1
        r["qty_sent"] += p.quantity_sent or 0
        r["qty_rejected"] += p.quantity_rejected or 0
        back = p.received_on or p.completed_on
        if is_finished(p) and back:
            r["finished"] += 1
            r["_days"].append((back - begun).days)
        else:
            r["open"] += 1
            age = (_today() - begun).days
            r["oldest_open_days"] = max(age, r["oldest_open_days"] or 0)
    vendor_rows = []
    for r in sorted(vend.values(), key=lambda x: (x["process"], x["vendor"])):
        r["avg_days"] = _avg([float(d) for d in r.pop("_days")])
        vendor_rows.append(r)

    # --- salespeople (orders submitted in the period)
    sales: dict[str, dict] = {}
    for o in submitted:
        name = o.salesperson.full_name if o.salesperson else "—"
        s = sales.setdefault(name, {"salesperson": name, "submitted": 0, "returned_by_management": 0,
                                    "completed": 0, "cancelled": 0, "open": 0})
        s["submitted"] += 1
        s["returned_by_management"] += 1 if o.management_rejections else 0
        if o.stage == "completed":
            s["completed"] += 1
        elif o.stage == "cancelled":
            s["cancelled"] += 1
        else:
            s["open"] += 1

    today = _today()
    delayed = [_card(o, targets, now, today) for o in open_now if is_delayed(o, targets, now)]
    delayed.sort(key=lambda c: -(c["hours_in_stage"] - (c["target_hours"] or 0)))
    return {
        "start": start, "end": end, "generated_at": now, "targets": targets, "summary": summary,
        "stage_times": stage_times, "calls": call_rows, "design": design_rows, "vendors": vendor_rows,
        "salespeople": sorted(sales.values(), key=lambda x: x["salesperson"]), "delayed": delayed,
    }


# ----------------------------------------------------------------------------- exports

SECTIONS = {
    "stage_times": ("Time in each stage", [
        ("Stage", "label"), ("Orders passed", "passed"), ("Avg hours", "avg_hours"), ("Max hours", "max_hours"),
        ("Target hours", "target_hours"), ("Within target %", "within_target_percent"),
        ("In stage now", "in_stage_now"), ("Delayed now", "delayed_now")]),
    "calls": ("30-minute call compliance", [
        ("Designer", "designer"), ("Orders assigned", "assigned"), ("Called on time", "on_time"), ("Called late", "late"),
        ("Missed (no call)", "missed"), ("Still within time", "waiting"), ("On-time %", "on_time_percent"),
        ("Avg minutes to first call", "avg_minutes_to_call")]),
    "design": ("Design versions", [
        ("Designer", "designer"), ("Orders", "orders"), ("Versions sent", "versions_sent"), ("Approved", "approved"),
        ("Rejected", "rejected"), ("Waiting for customer", "pending"), ("Versions per order", "versions_per_order"),
        ("First-time approval %", "first_time_approval_percent"), ("Extra versions (permission)", "extra_permissions_used")]),
    "vendors": ("Vendor turnaround", [
        ("Vendor", "vendor"), ("Process", "process"), ("Jobs", "jobs"), ("Finished", "finished"), ("Open", "open"),
        ("Avg days", "avg_days"), ("Oldest open (days)", "oldest_open_days"), ("Qty sent", "qty_sent"),
        ("Qty rejected", "qty_rejected")]),
    "salespeople": ("Salespeople", [
        ("Salesperson", "salesperson"), ("Submitted", "submitted"), ("Returned by management", "returned_by_management"),
        ("Completed", "completed"), ("Open", "open"), ("Cancelled", "cancelled")]),
    "delayed": ("Delayed now", [
        ("Order", "order_code"), ("Customer", "customer_name"), ("Product", "product"), ("Stage", "stage"),
        ("Status", "status_label"), ("Hours in stage", "hours_in_stage"), ("Target hours", "target_hours"),
        ("Delivery date", "delivery_date"), ("Salesperson", "salesperson"), ("Designer", "designer")]),
}
SUMMARY_LABELS = [
    ("Orders submitted", "submitted"), ("Orders completed", "completed"), ("Orders cancelled", "cancelled"),
    ("Open now", "open_now"), ("Delayed now", "delayed_now"), ("Avg lead time, submit → delivered (days)", "avg_lead_days"),
    ("On-time delivery %", "on_time_delivery_percent"), ("Delivered after the delivery date", "delivered_late"),
]


def _cell(v):
    from app.services.exports import _cell as c

    return c(v)


def _rows(r: dict, key: str) -> tuple[list[str], list[list]]:
    _, cols = SECTIONS[key]
    rows = r[key]
    if key == "delayed":
        rows = [{**x, "stage": base.STAGES.get(x["stage"], x["stage"])} for x in rows]
    return [h for h, _ in cols], [[x.get(k) for _, k in cols] for x in rows]


def to_csv(r: dict, key: str) -> bytes:
    headers, rows = _rows(r, key)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    for row in rows:
        w.writerow([_cell(v) for v in row])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def to_xlsx(r: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["Yes Print CRM 360 — Sales order report"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Period: {r['start']} to {r['end']}"])
    ws.append([f"Generated: {_cell(r['generated_at'])} (UTC)"])
    ws.append([])
    for label, k in SUMMARY_LABELS:
        ws.append([label, _cell(r["summary"][k])])
    ws.append([])
    ws.append(["Stage targets (hours)"])
    ws.cell(ws.max_row, 1).font = Font(bold=True)
    for k, v in r["targets"].items():
        ws.append([base.STAGES[k], v or "No target"])
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 14

    fill = PatternFill("solid", fgColor="12203B")
    for key, (title, _) in SECTIONS.items():
        headers, rows = _rows(r, key)
        sh = wb.create_sheet(title[:31])
        sh.append(headers)
        for c in sh[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = fill
            c.alignment = Alignment(vertical="center", wrap_text=True)
        for row in rows:
            sh.append([_cell(v) for v in row])
        sh.freeze_panes = "A2"
        for i, h in enumerate(headers, start=1):
            longest = max([len(str(h))] + [len(str(_cell(row[i - 1]))) for row in rows[:200]])
            sh.column_dimensions[get_column_letter(i)].width = min(50, max(10, longest + 2))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
