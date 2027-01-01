"""Daily lead report (v2.5).

- One report per 24-hour window (v2.6.1): the report dated 5 Nov covers 5 Nov 10:00 am → 6 Nov 10:00 am
  (the start time is a Boss setting, default 10:00, India time). It can be submitted once the window has
  ended and is due by the due time (default 11:00) the next day. Filled by the "Daily lead report" role (Hitesh).
- Rows: business + platform (Meta / Google / Website) + leads + amount spent. The same platform may appear
  several times (one row per campaign). Cost per lead is always calculated here, never typed.
- Who can see: the Boss and the lead reporters only.
- Only the reporter (Hitesh) fills and corrects reports. The Boss only views and downloads them (v2.5.2).
- Editing: the reporter can correct a report until the end of its due day; then it is locked. The Boss can
  unlock a day for the reporter until the end of today. Every change is logged.
- Every minute: a reminder 30 minutes before the due time, and a "not submitted" alert to the Boss at the
  due time (once per day).
"""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import AppSetting, LeadAdSet, LeadReport, LeadReportFund, LeadReportRow, User
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify

BUSINESSES = {"yes_print": "Yes Print", "yce_network": "YCE Network", "yes_to_pharma": "Yes To Pharma", "other": "Other"}
PLATFORMS = {"meta": "Meta", "google": "Google", "website": "Website"}
SETTINGS_KEY = "lead_reports"
DEFAULT_DUE = "11:00"
DEFAULT_CUTOFF = "10:00"  # each report window runs from this time to the same time the next day
MAX_ROWS = 50
ROLE = "lead_reporter"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def today() -> date:
    return datetime.now(_tz()).date()


def is_boss(u: User) -> bool:
    return u.role == UserRole.ADMIN.value


def is_reporter(u: User) -> bool:
    return u.is_active and ROLE in (u.work_roles or [])


def is_ad_manager(u: User) -> bool:
    """v2.106: creates and edits ad sets (Hitesh)."""
    return u.is_active and "ad_sets_manager" in (u.work_roles or [])


def can_view(u: User) -> bool:
    return is_boss(u) or is_reporter(u) or is_ad_manager(u)


def _require_view(u: User) -> None:
    if not can_view(u):
        raise ForbiddenError("Lead reports are for the Boss and the person who fills them.")


def reporters(db: Session) -> list[User]:
    rows = db.scalars(
        select(User).where(User.role == UserRole.EMPLOYEE.value, User.is_active.is_(True), User.deleted_at.is_(None))
    ).all()
    return [u for u in rows if ROLE in (u.work_roles or [])]


# ----------------------------------------------------------------------------- settings

def get_config(db: Session) -> dict:
    row = db.get(AppSetting, SETTINGS_KEY)
    v = (row.value or {}) if row else {}
    due = v.get("due_time") or DEFAULT_DUE
    cutoff = v.get("cutoff_time") or DEFAULT_CUTOFF
    try:
        start = date.fromisoformat(v["tracking_start"]) if v.get("tracking_start") else None
    except ValueError:
        start = None
    return {"due_time": due, "cutoff_time": cutoff, "enabled": bool(v.get("enabled", True)),
            "reminded": v.get("reminded"), "missed_alerted": v.get("missed_alerted"),
            # Daily reporting started on this day. Earlier days are "past records" (never late or missing).
            "tracking_start": start or _latest_complete(cutoff), "tracking_start_saved": start is not None}


def _hm(v: str) -> tuple[int, int]:
    h, m = (int(x) for x in v.split(":"))
    return h, m


def _latest_complete(cutoff: str) -> date:
    """Start date of the newest 24-hour window that has already ended."""
    now = datetime.now(_tz())
    h, m = _hm(cutoff)
    return now.date() - timedelta(days=1 if (now.hour, now.minute) >= (h, m) else 2)


def latest_complete(db: Session) -> date:
    return _latest_complete(get_config(db)["cutoff_time"])


def period(db: Session, report_date: date) -> tuple[datetime, datetime]:
    """The 24-hour window a report covers, e.g. 5 Nov 10:00 → 6 Nov 10:00 (India time)."""
    h, m = _hm(get_config(db)["cutoff_time"])
    start = datetime.combine(report_date, time(h, m), _tz())
    return start, start + timedelta(days=1)


def _ampm(t: datetime) -> str:
    return t.strftime("%I:%M %p").lstrip("0").lower()


def period_label(db: Session, report_date: date) -> str:
    a, b = period(db, report_date)
    return f"{a:%d %b} {_ampm(a)} – {b:%d %b} {_ampm(b)}"


def _save_state(db: Session, **changes) -> None:
    row = db.get(AppSetting, SETTINGS_KEY)
    if row is None:
        row = AppSetting(key=SETTINGS_KEY, value={})
        db.add(row)
    row.value = {**(row.value or {}), **changes}
    row.updated_at = utcnow()


def set_config(db: Session, admin: User, *, due_time: str | None, enabled: bool | None, ip: str | None,
               tracking_start: date | None = None, cutoff_time: str | None = None) -> dict:
    if not is_boss(admin):
        raise ForbiddenError("Only the Boss can change lead report settings.")
    before = get_config(db)
    changes = {}
    if due_time is not None:
        try:
            h, m = (int(x) for x in due_time.split(":"))
            assert 0 <= h <= 23 and 0 <= m <= 59
        except (ValueError, AssertionError) as e:
            raise ServiceError("Due time must look like 11:00.", field="due_time") from e
        changes["due_time"] = f"{h:02d}:{m:02d}"
    if cutoff_time is not None:
        try:
            h, m = _hm(cutoff_time)
            assert 0 <= h <= 23 and 0 <= m <= 59
        except (ValueError, AssertionError) as e:
            raise ServiceError("The report window time must look like 10:00.", field="cutoff_time") from e
        changes["cutoff_time"] = f"{h:02d}:{m:02d}"
    new_due = _hm(changes.get("due_time", before["due_time"]))
    new_cut = _hm(changes.get("cutoff_time", before["cutoff_time"]))
    if new_due < new_cut:
        raise ServiceError("The due time must be the same as or after the time the window ends "
                           f"({new_cut[0]:02d}:{new_cut[1]:02d}).", field="due_time")
    if enabled is not None:
        changes["enabled"] = enabled
    if tracking_start is not None:
        if tracking_start > latest_complete(db) + timedelta(days=1):
            raise ServiceError("The start date can't be in the future.", field="tracking_start")
        changes["tracking_start"] = tracking_start.isoformat()
    _save_state(db, **changes)
    db.get(AppSetting, SETTINGS_KEY).updated_by_id = admin.id
    after = get_config(db)
    log_activity(db, actor_id=admin.id, action="lead_report.settings", entity_type="setting", entity_id=None,
                 details={"from": {k: str(before[k]) for k in ("cutoff_time", "due_time", "enabled", "tracking_start")},
                          "to": {k: str(after[k]) for k in ("cutoff_time", "due_time", "enabled", "tracking_start")}}, ip_address=ip)
    return after


def due_at(db: Session, report_date: date) -> datetime:
    """A report is due the day its window ends, at the due time (India time)."""
    h, m = (int(x) for x in get_config(db)["due_time"].split(":"))
    return datetime.combine(report_date + timedelta(days=1), time(h, m), _tz())


def _edit_closes(report_date: date) -> datetime:
    """The reporter may correct until the end of the due day."""
    return datetime.combine(report_date + timedelta(days=2), time.min, _tz())


# ----------------------------------------------------------------------------- numbers

def _money(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def cpl(spend: Decimal, leads: int) -> Decimal | None:
    """Cost per lead. None when there are no leads (spend with no result is flagged in the screens)."""
    return _money(spend / leads) if leads else None


def totals(rows) -> dict:
    leads = sum(r.leads for r in rows)
    spend = sum((Decimal(r.spend) for r in rows), Decimal("0"))
    return {"leads": leads, "spend": _money(spend), "cpl": cpl(spend, leads)}


def _group(rows, key: str, labels: dict) -> list[dict]:
    acc: dict[str, list] = defaultdict(list)
    for r in rows:
        acc[getattr(r, key)].append(r)
    return [{"key": k, "label": labels[k], **totals(acc[k])} for k in labels if k in acc]


def status(db: Session, report_date: date, rep: LeadReport | None, cfg: dict | None = None) -> str:
    """submitted / late / missing / pending (not due yet); before daily tracking started: past / none."""
    if report_date < (cfg or get_config(db))["tracking_start"]:
        return "past" if rep is not None else "none"
    due = due_at(db, report_date)
    if rep is None:
        return "missing" if utcnow() > due else "pending"
    return "late" if rep.submitted_at > due else "submitted"


def _status_label(s: str) -> str:
    return {"submitted": "Submitted on time", "late": "Submitted late", "missing": "Missing", "pending": "Not due yet",
            "past": "Past record", "none": "No record"}[s]


# ----------------------------------------------------------------------------- ad funds (v2.56)
# For Meta and Google the spend comes from the ad account funds: used = previous available + added − available now.
# Older reports (no funds entered) keep the spend that was typed in.
FUND_PLATFORMS = ("meta", "google")
NO_LEADS_NOTE = "Funds used — no leads"


def _prev_fund(db: Session, business: str, platform: str, before: date) -> LeadReportFund | None:
    return db.scalar(select(LeadReportFund).join(LeadReport)
                     .where(LeadReportFund.business == business, LeadReportFund.platform == platform,
                            LeadReport.report_date < before)
                     .order_by(LeadReport.report_date.desc()).limit(1))


def fund_pairs(db: Session, before: date) -> list[dict]:
    """Every Business + Platform that has funds recorded, with its last available funds before `before`."""
    seen = db.execute(select(LeadReportFund.business, LeadReportFund.platform).distinct()).all()
    out = []
    for b, p in seen:
        prev = _prev_fund(db, b, p, before)
        out.append({"business": b, "platform": p, "business_label": BUSINESSES.get(b, b),
                    "platform_label": PLATFORMS.get(p, p),
                    "previous": _money(prev.available) if prev else None,
                    "previous_date": prev.report.report_date if prev else None})
    out.sort(key=lambda x: (list(BUSINESSES).index(x["business"]) if x["business"] in BUSINESSES else 99,
                            list(PLATFORMS).index(x["platform"]) if x["platform"] in PLATFORMS else 99))
    return out


def _share(rep: LeadReport, f: LeadReportFund) -> None:
    """Put the funds used of a Business + Platform into that report's rows as spend, shared by leads."""
    rows = [r for r in rep.rows if r.business == f.business and r.platform == f.platform]
    if any(r.ad_set_id for r in rows):
        return  # v2.106: ad set rows carry the spend typed from Ads Manager; funds used stays in the funds table
    used = _money(f.used or 0)
    if not rows:
        if used == 0:
            return
        r = LeadReportRow(position=len(rep.rows), business=f.business, platform=f.platform, leads=0, spend=used,
                          note=NO_LEADS_NOTE)
        rep.rows.append(r)
        return
    total = sum(r.leads for r in rows)
    left = used
    for n, r in enumerate(rows):
        if n == len(rows) - 1:
            r.spend = left
        else:
            part = _money(used * r.leads / total) if total else (used if n == 0 else Decimal("0"))
            r.spend = part
            left -= part


def recalc_pair(db: Session, business: str, platform: str, *, strict_date: date | None = None) -> None:
    """Work out funds used for every report of one Business + Platform in date order (a correction on an earlier
    day changes the next day's figure too) and refresh those reports' spend."""
    entries = db.scalars(select(LeadReportFund).join(LeadReport)
                         .where(LeadReportFund.business == business, LeadReportFund.platform == platform)
                         .order_by(LeadReport.report_date)).all()
    prev = None
    for f in entries:
        start = f.opening if prev is None else prev.available
        if start is None:  # the first entry needs an opening balance
            f.used = None
        else:
            f.used = _money(Decimal(start) + Decimal(f.added or 0) - Decimal(f.available))
            if f.used < 0:
                d = f.report.report_date
                label = f"{BUSINESSES.get(business, business)} – {PLATFORMS.get(platform, platform)}"
                raise ServiceError(
                    f"{label} on {d:%d %b}: the funds used would be negative (₹{f.used}). "
                    "Check the available funds, or the funds added since the last report.", field="funds")
        _share(f.report, f)
        prev = f
    db.flush()


def funds_history(db: Session, user: User, business: str, platform: str, start: date, end: date) -> dict:
    _require_view(user)
    rows = db.scalars(select(LeadReportFund).join(LeadReport)
                      .where(LeadReportFund.business == business, LeadReportFund.platform == platform,
                             LeadReport.report_date >= start, LeadReport.report_date <= end)
                      .options(selectinload(LeadReportFund.report).selectinload(LeadReport.rows))
                      .order_by(LeadReport.report_date)).all()
    out, prev_date = [], None
    first_prev = _prev_fund(db, business, platform, start)
    prev_avail = first_prev.available if first_prev else None
    prev_date = first_prev.report.report_date if first_prev else None
    for f in rows:
        d = f.report.report_date
        leads = sum(r.leads for r in f.report.rows if r.business == business and r.platform == platform)
        out.append({"report_date": d, "opening": f.opening, "previous": f.opening if prev_avail is None else prev_avail,
                    "added": _money(f.added or 0), "available": _money(f.available), "used": f.used, "leads": leads,
                    "cpl": cpl(Decimal(f.used), leads) if f.used is not None else None,
                    "days": (d - prev_date).days if prev_date else 1})
        prev_avail, prev_date = f.available, d
    used = sum((x["used"] or Decimal("0") for x in out), Decimal("0"))
    leads = sum(x["leads"] for x in out)
    last = _prev_fund(db, business, platform, end + timedelta(days=1))
    return {"business": business, "platform": platform, "business_label": BUSINESSES.get(business, business),
            "platform_label": PLATFORMS.get(platform, platform), "start": start, "end": end, "days": out,
            "totals": {"added": sum((x["added"] for x in out), Decimal("0")), "used": _money(used), "leads": leads,
                       "cpl": cpl(used, leads)},
            "balance": _money(last.available) if last else None,
            "balance_date": last.report.report_date if last else None}


def funds_xlsx(db: Session, user: User, start: date, end: date) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    _require_view(user)
    wb = Workbook()
    wb.remove(wb.active)
    pairs = db.execute(select(LeadReportFund.business, LeadReportFund.platform).distinct()).all()
    if not pairs:
        wb.create_sheet("Funds").append(["No funds recorded yet."])
    for b, p in sorted(pairs):
        h = funds_history(db, user, b, p, start, end)
        ws = wb.create_sheet(f"{h['business_label']} {h['platform_label']}"[:31])
        hdr = ["Report day", "Days covered", "Previous funds", "Funds added", "Available now", "Funds used", "Leads",
               "Cost per lead"]
        ws.append(hdr)
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A8A")
        for x in h["days"]:
            ws.append([x["report_date"], x["days"], float(x["previous"]) if x["previous"] is not None else None,
                       float(x["added"]), float(x["available"]), float(x["used"]) if x["used"] is not None else None,
                       x["leads"], float(x["cpl"]) if x["cpl"] is not None else None])
            ws.cell(ws.max_row, 1).number_format = "DD-MM-YYYY"
            for col in (3, 4, 5, 6, 8):
                ws.cell(ws.max_row, col).number_format = "#,##0.00"
        t = h["totals"]
        ws.append(["Total", None, None, float(t["added"]), float(h["balance"]) if h["balance"] is not None else None,
                   float(t["used"]), t["leads"], float(t["cpl"]) if t["cpl"] is not None else None])
        for c in ws[ws.max_row]:
            c.font = Font(bold=True)
        for col, w in zip("ABCDEFGH", (12, 12, 15, 13, 14, 13, 8, 13)):
            ws.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ----------------------------------------------------------------------------- read

def _load(db: Session, report_date: date) -> LeadReport | None:
    return db.scalar(
        select(LeadReport).where(LeadReport.report_date == report_date)
        .options(selectinload(LeadReport.rows).selectinload(LeadReportRow.ad_set), selectinload(LeadReport.submitted_by),
                 selectinload(LeadReport.updated_by))
    )


def can_edit(db: Session, user: User, rep: LeadReport | None, report_date: date) -> bool:
    """Only lead reporters fill or correct reports. The Boss views them (and can unlock a day for correction)."""
    if report_date > latest_complete(db) or not is_reporter(user):
        return False
    if rep is None:
        return True  # a missing day can always be filled in (it shows as late)
    now = utcnow()
    return now < _edit_closes(report_date) or (rep.unlocked_until is not None and now < rep.unlocked_until)


def detail(db: Session, user: User, report_date: date) -> dict:
    _require_view(user)
    rep = _load(db, report_date)
    st = status(db, report_date, rep)
    out = {
        "report_date": report_date, "status": st, "status_label": _status_label(st),
        "period_start": period(db, report_date)[0], "period_end": period(db, report_date)[1],
        "period_label": period_label(db, report_date),
        "due_at": due_at(db, report_date), "can_edit": can_edit(db, user, rep, report_date),
        # For the Boss: can Hitesh still correct this day himself? (If not, the Boss may unlock it.)
        "reporter_can_correct": rep is not None and (utcnow() < _edit_closes(report_date)
                                                     or (rep.unlocked_until is not None and utcnow() < rep.unlocked_until)),
        "exists": rep is not None, "rows": [], "totals": {"leads": 0, "spend": Decimal("0.00"), "cpl": None},
        "by_platform": [], "by_business": [], "remarks": None, "submitted_by": None, "submitted_at": None,
        "updated_by": None, "updated_at": None, "unlocked_until": None, "screenshot": None,
        # v2.56: ad funds — what was entered on this report, and every Business + Platform's last funds before it
        "funds": [], "fund_pairs": fund_pairs(db, report_date),
    }
    if rep:
        out.update({
            "rows": [{"id": r.id, "business": r.business, "business_label": BUSINESSES[r.business],
                      "platform": r.platform, "platform_label": PLATFORMS[r.platform], "leads": r.leads,
                      "spend": _money(r.spend), "cpl": cpl(Decimal(r.spend), r.leads), "note": r.note,
                      "ad_set_id": r.ad_set_id, "budget": _money(r.budget) if r.budget is not None else None,
                      "ad_set_name": r.ad_set.name if r.ad_set else None,
                      "reel_links": list(r.ad_set.reel_links or []) if r.ad_set else []} for r in rep.rows],
            "totals": totals(rep.rows),
            "by_platform": _group(rep.rows, "platform", PLATFORMS),
            "by_business": _group(rep.rows, "business", BUSINESSES),
            "remarks": rep.remarks,
            "submitted_by": {"id": rep.submitted_by.id, "full_name": rep.submitted_by.full_name},
            "submitted_at": rep.submitted_at,
            "updated_by": {"id": rep.updated_by.id, "full_name": rep.updated_by.full_name} if rep.updated_by else None,
            "updated_at": rep.updated_at,
            "unlocked_until": rep.unlocked_until,
            "screenshot": {"name": rep.screenshot_name, "size": rep.screenshot_size} if rep.screenshot_stored else None,
            "funds": [_fund_out(db, rep, f) for f in rep.funds],
        })
    return out


def _fund_out(db: Session, rep: LeadReport, f: LeadReportFund) -> dict:
    prev = _prev_fund(db, f.business, f.platform, rep.report_date)
    leads = sum(r.leads for r in rep.rows if r.business == f.business and r.platform == f.platform)
    return {"business": f.business, "platform": f.platform, "business_label": BUSINESSES.get(f.business, f.business),
            "platform_label": PLATFORMS.get(f.platform, f.platform),
            "opening": f.opening, "previous": _money(prev.available) if prev else f.opening,
            "previous_date": prev.report.report_date if prev else None,
            "days": (rep.report_date - prev.report.report_date).days if prev else 1,
            "added": _money(f.added or 0), "available": _money(f.available), "used": f.used, "leads": leads,
            "cpl": cpl(Decimal(f.used), leads) if f.used is not None else None}


def history(db: Session, user: User, start: date, end: date) -> dict:
    """One line per day in the range (newest first), including missing days, plus 30-day style series."""
    _require_view(user)
    if end < start:
        raise ServiceError("The end date is before the start date.")
    if (end - start).days > 400:
        raise ServiceError("Choose a period of about a year or less.")
    reps = {r.report_date: r for r in db.scalars(
        select(LeadReport).where(LeadReport.report_date >= start, LeadReport.report_date <= end)
        .options(selectinload(LeadReport.rows), selectinload(LeadReport.submitted_by), selectinload(LeadReport.updated_by))
    )}
    days = []
    d = end
    all_rows = []
    cfg = get_config(db)
    while d >= start:
        r = reps.get(d)
        st = status(db, d, r, cfg)
        t = totals(r.rows) if r else {"leads": None, "spend": None, "cpl": None}
        plat = {p["key"]: p for p in _group(r.rows, "platform", PLATFORMS)} if r else {}
        days.append({
            "report_date": d, "status": st, "status_label": _status_label(st), **t,
            "period_label": period_label(db, d),
            "platforms": {k: {"leads": plat[k]["leads"], "spend": plat[k]["spend"], "cpl": plat[k]["cpl"]} for k in plat},
            "submitted_by": r.submitted_by.full_name if r else None, "submitted_at": r.submitted_at if r else None,
            # v2.112.1: submission time vs the due time, and the last correction
            "due_at": due_at(db, d),
            "late_minutes": (max(0, int((r.submitted_at - due_at(db, d)).total_seconds() // 60)) if r else None),
            "updated_by": r.updated_by.full_name if r and r.updated_by and r.updated_at != r.submitted_at else None,
            "updated_at": r.updated_at if r and r.updated_at != r.submitted_at else None,
            "zero_lead_spend": bool(r and any(x.leads == 0 and Decimal(x.spend) > 0 for x in r.rows)),
        })
        if r:
            all_rows.extend(r.rows)
        d -= timedelta(days=1)
    counted = [x for x in days if x["status"] not in ("pending", "none")]
    return {
        "start": start, "end": end, "days": days,
        "totals": totals(all_rows),
        "by_platform": _group(all_rows, "platform", PLATFORMS),
        "by_business": _group(all_rows, "business", BUSINESSES),
        "submitted_days": sum(1 for x in counted if x["status"] in ("submitted", "late", "past")),
        "past_days": sum(1 for x in counted if x["status"] == "past"),
        "tracking_start": cfg["tracking_start"], "cutoff_time": cfg["cutoff_time"], "latest_complete": latest_complete(db),
        "late_days": sum(1 for x in counted if x["status"] == "late"),
        "missing_days": sum(1 for x in counted if x["status"] == "missing"),
    }


def overview(db: Session, user: User) -> dict:
    """For the dashboard card: yesterday's report and its status."""
    _require_view(user)
    y = latest_complete(db)
    d = detail(db, user, y)
    cfg = get_config(db)
    return {"report_date": y, "period_label": d["period_label"], "status": d["status"], "status_label": d["status_label"], "due_at": d["due_at"],
            "totals": d["totals"], "by_platform": d["by_platform"], "due_time": cfg["due_time"],
            "reporters": [u.full_name for u in reporters(db)], "can_edit": d["can_edit"]}


# ----------------------------------------------------------------------------- write

def _describe_rows(rows) -> list[str]:
    return [f"{BUSINESSES[r['business']]} · {PLATFORMS[r['platform']]}"
            + (f" · {r['ad_set_name']}" if r.get("ad_set_name") else "")
            + f": {r['leads']} leads, ₹{r['spend']}"
            + (f" ({r['note']})" if r.get("note") else "") for r in rows]


def save(db: Session, user: User, report_date: date, rows: list[dict], remarks: str | None, *, ip: str | None,
         funds: list[dict] | None = None) -> LeadReport:
    _require_view(user)
    if report_date > latest_complete(db):
        _, end = period(db, report_date)
        raise ServiceError(f"This report's window hasn't ended yet. It ends {end:%d %b} at {_ampm(end)}.", field="report_date")
    if report_date < today() - timedelta(days=400):
        raise ServiceError("That date is too old.", field="report_date")
    rep = _load(db, report_date)
    if not is_reporter(user):
        raise ForbiddenError("Only the person who fills the daily lead report can enter or correct it.")
    if not can_edit(db, user, rep, report_date):
        raise ForbiddenError("This report is locked. Ask the Boss to unlock it if something needs correcting.")
    if not rows:
        raise ServiceError("Add at least one row.", field="rows")
    if len(rows) > MAX_ROWS:
        raise ServiceError(f"At most {MAX_ROWS} rows.", field="rows")
    clean = []
    seen_sets: set[int] = set()
    for i, r in enumerate(rows, start=1):
        aset = None
        if r.get("ad_set_id"):  # v2.106: business / platform / budget come from the ad set
            aset = db.get(LeadAdSet, int(r["ad_set_id"]))
            if aset is None:
                raise ServiceError(f"Row {i}: that ad set no longer exists.", field="rows")
            if aset.id in seen_sets:
                raise ServiceError(f"{aset.name} is entered twice.", field="rows")
            seen_sets.add(aset.id)
            r = {**r, "business": aset.business, "platform": aset.platform}
        if r.get("business") not in BUSINESSES:
            raise ServiceError(f"Row {i}: choose the business.", field="rows")
        if r.get("platform") not in PLATFORMS:
            raise ServiceError(f"Row {i}: choose Meta, Google or Website.", field="rows")
        leads, spend = r.get("leads"), r.get("spend")
        if not isinstance(leads, int) or leads < 0:
            raise ServiceError(f"Row {i}: leads must be 0 or more.", field="rows")
        try:
            spend = _money(spend)
        except Exception as e:  # noqa: BLE001
            raise ServiceError(f"Row {i}: enter the amount spent.", field="rows") from e
        if spend < 0 or spend > Decimal("100000000"):
            raise ServiceError(f"Row {i}: the amount spent looks wrong.", field="rows")
        note = (r.get("note") or "").strip()[:200] or None
        if note == NO_LEADS_NOTE:
            continue  # made by the CRM from the funds; it is made again below
        row = {"business": r["business"], "platform": r["platform"], "leads": leads, "spend": spend, "note": note}
        if aset is not None:
            old = next((x for x in (rep.rows if rep else []) if x.ad_set_id == aset.id), None)
            # the budget of that day: kept from the first save, so a later budget change doesn't rewrite old days
            row.update(ad_set_id=aset.id, budget=_money(old.budget) if old is not None and old.budget is not None
                       else _money(aset.daily_budget), ad_set_name=aset.name)
        clean.append(row)
    remarks = (remarks or "").strip()[:2000] or None
    # v2.56: ad funds per Business + Platform (Meta / Google)
    fclean: dict[tuple[str, str], dict] = {}
    for f in funds or []:
        key = (f.get("business"), f.get("platform"))
        if key[0] not in BUSINESSES or key[1] not in FUND_PLATFORMS:
            raise ServiceError("Funds can be entered for Meta and Google only.", field="funds")
        if key in fclean:
            raise ServiceError(f"{BUSINESSES[key[0]]} – {PLATFORMS[key[1]]} is entered twice in Funds.", field="funds")
        label = f"{BUSINESSES[key[0]]} – {PLATFORMS[key[1]]}"
        try:
            avail = _money(f.get("available"))
            added = _money(f.get("added") or 0)
            opening = _money(f["opening"]) if f.get("opening") not in (None, "") else None
        except Exception as e:  # noqa: BLE001
            raise ServiceError(f"{label}: enter the available funds as a number.", field="funds") from e
        if min(avail, added, opening if opening is not None else Decimal("0")) < 0:
            raise ServiceError(f"{label}: amounts can't be negative.", field="funds")
        if opening is None and _prev_fund(db, key[0], key[1], report_date) is None:
            raise ServiceError(f"{label}: this is the first funds entry — enter the opening balance "
                               "(the funds in the ad account at the start of this report).", field="funds")
        fclean[key] = {"available": avail, "added": added, "opening": opening}
    paid_pairs = {(r["business"], r["platform"]) for r in clean if r["platform"] in FUND_PLATFORMS}
    if fclean:
        missing = sorted(paid_pairs - set(fclean))
        if missing:
            b, p = missing[0]
            raise ServiceError(f"Enter the available funds for {BUSINESSES[b]} – {PLATFORMS[p]} (it has leads in this "
                               "report).", field="funds")
    if not clean and not fclean:
        raise ServiceError("Add at least one row.", field="rows")

    now = utcnow()
    first = rep is None
    if first:
        rep = LeadReport(report_date=report_date, submitted_by_id=user.id, submitted_at=now, updated_by_id=user.id)
        db.add(rep)
        old_desc, old_tot, old_remarks = [], None, None
    else:
        old_desc = _describe_rows([{"business": x.business, "platform": x.platform, "leads": x.leads,
                                    "spend": _money(x.spend), "note": x.note,
                                    "ad_set_name": x.ad_set.name if x.ad_set_id and x.ad_set else None} for x in rep.rows])
        old_tot, old_remarks = totals(rep.rows), rep.remarks
        rep.rows.clear()
        rep.updated_by_id = user.id
    for pos, r in enumerate(clean):
        rep.rows.append(LeadReportRow(position=pos, **{k: v for k, v in r.items() if k != "ad_set_name"}))
    rep.remarks = remarks
    # v2.56: funds — replace this report's entries, then work out funds used (and spend) for each pair from here on
    old_funds = {(f.business, f.platform): (f.available, f.added, f.opening) for f in rep.funds}
    affected = set(old_funds) | set(fclean)
    if fclean or old_funds:
        rep.funds.clear()
        db.flush()
        for (b, p), v in fclean.items():
            rep.funds.append(LeadReportFund(business=b, platform=p, **v))
        db.flush()
        for b, p in sorted(affected):
            recalc_pair(db, b, p)
    funds_changed = old_funds != {k: (v["available"], v["added"], v["opening"]) for k, v in fclean.items()}
    db.flush()
    new_tot = totals(rep.rows)
    new_desc = _describe_rows(clean)
    if not first and old_desc == new_desc and old_remarks == remarks and not funds_changed:
        raise ServiceError("Nothing was changed.")

    fmt = lambda t: None if t is None else {"leads": t["leads"], "spend": str(t["spend"]), "cpl": str(t["cpl"]) if t["cpl"] is not None else None}  # noqa: E731
    log_activity(db, actor_id=user.id, action="lead_report.submitted" if first else "lead_report.updated",
                 entity_type="lead_report", entity_id=rep.id,
                 details={"report_date": report_date.isoformat(), "from": fmt(old_tot), "to": fmt(new_tot),
                          "funds": {f"{b}/{p}": {"available": str(v["available"]), "added": str(v["added"]),
                                                 **({"opening": str(v["opening"])} if v["opening"] is not None else {})}
                                    for (b, p), v in fclean.items()},
                          "rows_before": old_desc, "rows_after": new_desc,
                          "late": first and report_date >= get_config(db)["tracking_start"] and now > due_at(db, report_date)},
                 ip_address=ip)
    if report_date < get_config(db)["tracking_start"]:
        return rep  # a past record: logged, but no notification for each old day
    cpl_txt = f"₹{new_tot['cpl']}" if new_tot["cpl"] is not None else "—"
    summary = f"Leads {new_tot['leads']} · Spent ₹{new_tot['spend']} · CPL {cpl_txt}"
    day = period_label(db, report_date)
    link_for_admin = f"/admin/lead-reports/{report_date.isoformat()}"
    notify(db, active_admin_ids(db), type="lead_report.submitted",
           title=(f"Lead report {day} from {user.full_name}" if first else f"{user.full_name} corrected the lead report for {day}"),
           body=summary, actor_id=user.id, for_admin=True, link=link_for_admin, tag=f"lead-report-{report_date}")
    return rep


def unlock(db: Session, admin: User, report_date: date, *, ip: str | None) -> LeadReport:
    if not is_boss(admin):
        raise ForbiddenError("Only the Boss can unlock a report.")
    rep = _load(db, report_date)
    if rep is None:
        raise NotFoundError("There is no report for that day yet.")
    rep.unlocked_until = datetime.combine(today() + timedelta(days=1), time.min, _tz())
    rep.unlocked_by_id = admin.id
    log_activity(db, actor_id=admin.id, action="lead_report.unlocked", entity_type="lead_report", entity_id=rep.id,
                 details={"report_date": report_date.isoformat(), "until": rep.unlocked_until.isoformat()}, ip_address=ip)
    notify(db, [u.id for u in reporters(db)], type="lead_report.unlocked",
           title=f"Lead report for {report_date:%d %b} unlocked for correction",
           body="You can correct it until midnight today.", actor_id=admin.id,
           link=f"/employee/lead-reports/{report_date.isoformat()}")
    return rep


def move_date(db: Session, admin: User, report_date: date, new_date: date, reason: str, *, ip: str | None) -> LeadReport:
    """Boss only: a report saved under the wrong day (e.g. a past-record typo) is moved to the right day.
    The numbers stay as they are; only the date changes. The new day must not have a report already."""
    if not is_boss(admin):
        raise ForbiddenError("Only the Boss can change a report's date.")
    rep = _load(db, report_date)
    if rep is None:
        raise NotFoundError("There is no report for that day.")
    if new_date == report_date:
        raise ServiceError("Choose a different date.", field="new_date")
    if new_date > latest_complete(db):
        raise ServiceError("That day's 24-hour window hasn't ended yet.", field="new_date")
    if new_date < today() - timedelta(days=400):
        raise ServiceError("That date is too old.", field="new_date")
    if _load(db, new_date) is not None:
        raise ServiceError(f"{new_date:%d %b %Y} already has a report. Open that day to check it first.", field="new_date")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ServiceError("Write why the date is being changed.", field="reason")
    rep.report_date = new_date
    rep.updated_by_id = admin.id
    db.flush()
    for b, p in {(f.business, f.platform) for f in rep.funds}:  # v2.56: the order of the funds changed
        recalc_pair(db, b, p)
    log_activity(db, actor_id=admin.id, action="lead_report.date_changed", entity_type="lead_report", entity_id=rep.id,
                 details={"from": report_date.isoformat(), "to": new_date.isoformat(), "reason": reason}, ip_address=ip)
    notify(db, [u.id for u in reporters(db)], type="lead_report.date_changed",
           title=f"Lead report moved from {report_date:%d %b} to {new_date:%d %b}",
           body=reason, actor_id=admin.id, link=f"/employee/lead-reports/{new_date.isoformat()}")
    return rep


def screenshot_dir():
    return get_settings().storage_dir / "lead_reports"


async def attach_screenshot(db: Session, user: User, report_date: date, upload, *, ip: str | None) -> LeadReport:
    from app.services.attachments import store_validated_upload

    rep = _load(db, report_date)
    if rep is None:
        raise ServiceError("Save the report first, then add the screenshot.")
    if not can_edit(db, user, rep, report_date):
        raise ForbiddenError("This report is locked.")
    original, stored, size, _sha, ctype = await store_validated_upload(upload, screenshot_dir())
    old = rep.screenshot_stored
    rep.screenshot_name, rep.screenshot_stored, rep.screenshot_size, rep.screenshot_type = original, stored, size, ctype
    rep.updated_by_id = user.id
    log_activity(db, actor_id=user.id, action="lead_report.screenshot", entity_type="lead_report", entity_id=rep.id,
                 details={"report_date": report_date.isoformat(), "file": original, "replaced": bool(old)}, ip_address=ip)
    return rep


# ----------------------------------------------------------------------------- reminders (every minute)

def watch(db: Session) -> dict:
    cfg = get_config(db)
    out = {"reminded": False, "missed": False}
    if not cfg["tracking_start_saved"]:  # first run after installing: daily tracking starts with yesterday's report
        _save_state(db, tracking_start=cfg["tracking_start"].isoformat())
    if not cfg["enabled"]:
        return out
    y = latest_complete(db)
    if db.scalar(select(LeadReport.id).where(LeadReport.report_date == y)):
        return out
    due = due_at(db, y)
    now = utcnow()
    key = y.isoformat()
    people = [u.id for u in reporters(db)]
    if due - timedelta(minutes=30) <= now < due and cfg.get("reminded") != key and people:
        notify(db, people, type="lead_report.reminder", title=f"Lead report ({period_label(db, y)}) is due at {cfg['due_time']}",
               body="Leads and amount spent per platform (Meta, Google, Website).", link=f"/employee/lead-reports/{key}")
        _save_state(db, reminded=key)
        out["reminded"] = True
    if now >= due and cfg.get("missed_alerted") != key and now - due < timedelta(hours=12):
        who = ", ".join(u.full_name for u in reporters(db)) or "nobody has the Daily lead report role"
        notify(db, active_admin_ids(db), type="lead_report.missing",
               title=f"Lead report ({period_label(db, y)}) not submitted", body=f"Due {cfg['due_time']} · {who}",
               for_admin=True, link=f"/admin/lead-reports/{key}")
        if people:
            notify(db, people, type="lead_report.missing", title=f"Lead report ({period_label(db, y)}) is overdue",
                   body="Please submit it now. The Boss has been informed.", link=f"/employee/lead-reports/{key}")
        _save_state(db, missed_alerted=key)
        out["missed"] = True
    return out


# ----------------------------------------------------------------------------- export

def to_xlsx(db: Session, user: User, start: date, end: date) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    h = history(db, user, start, end)
    reps = db.scalars(
        select(LeadReport).where(LeadReport.report_date >= start, LeadReport.report_date <= end)
        .options(selectinload(LeadReport.rows).selectinload(LeadReportRow.ad_set), selectinload(LeadReport.submitted_by))
        .order_by(LeadReport.report_date.desc())
    ).all()
    wb = Workbook()
    fill = PatternFill("solid", fgColor="12203B")

    def sheet(ws, headers, rows, widths):
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = fill
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    num = lambda v: float(v) if v is not None else None  # noqa: E731
    ws = wb.active
    ws.title = "Daily totals"
    sheet(ws, ["From date", "Period", "Status", "Leads", "Spent (₹)", "Cost per lead (₹)",
               "Meta leads", "Meta spent", "Meta CPL", "Google leads", "Google spent", "Google CPL",
               "Website leads", "Website spent", "Website CPL", "Submitted by", "Submitted at"],
          [[d["report_date"].isoformat(), d["period_label"], d["status_label"], d["leads"], num(d["spend"]), num(d["cpl"]),
            *[v for k in PLATFORMS for v in (d["platforms"].get(k, {}).get("leads"), num(d["platforms"].get(k, {}).get("spend")),
                                              num(d["platforms"].get(k, {}).get("cpl")))],
            d["submitted_by"], d["submitted_at"].astimezone(_tz()).strftime("%d %b %Y %H:%M") if d["submitted_at"] else None]
           for d in h["days"]],
          [12, 30, 18, 8, 12, 14, 10, 11, 10, 11, 12, 11, 12, 13, 12, 18, 18])
    rows_ws = wb.create_sheet("All rows")
    sheet(rows_ws, ["From date", "Period", "Business", "Platform", "Ad set", "Daily budget (₹)", "Leads", "Spent (₹)",
                    "Cost per lead (₹)", "Campaign / note", "Report remarks"],
          [[r.report_date.isoformat(), period_label(db, r.report_date), BUSINESSES[x.business], PLATFORMS[x.platform],
            x.ad_set.name if x.ad_set else None, num(x.budget), x.leads, num(x.spend),
            num(cpl(Decimal(x.spend), x.leads)), x.note, r.remarks] for r in reps for x in r.rows],
          [12, 30, 16, 10, 28, 14, 8, 12, 14, 30, 40])
    sum_ws = wb.create_sheet("Summary")
    sum_ws.append([f"Lead report {start:%d %b %Y} – {end:%d %b %Y} (each day = {get_config(db)['cutoff_time']} to {get_config(db)['cutoff_time']} next day)"])
    sum_ws["A1"].font = Font(bold=True, size=13)
    t = h["totals"]
    sum_ws.append([])
    for label, v in (("Leads", t["leads"]), ("Spent (₹)", num(t["spend"])), ("Cost per lead (₹)", num(t["cpl"])),
                     ("Days submitted", h["submitted_days"]), ("Days late", h["late_days"]), ("Days missing", h["missing_days"])):
        sum_ws.append([label, v])
    sum_ws.append([])
    sum_ws.append(["By platform", "Leads", "Spent (₹)", "CPL (₹)"])
    for p in h["by_platform"]:
        sum_ws.append([p["label"], p["leads"], num(p["spend"]), num(p["cpl"])])
    sum_ws.append([])
    sum_ws.append(["By business", "Leads", "Spent (₹)", "CPL (₹)"])
    for b in h["by_business"]:
        sum_ws.append([b["label"], b["leads"], num(b["spend"]), num(b["cpl"])])
    sum_ws.column_dimensions["A"].width = 22
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


# ----------------------------------------------------------------------------- past records: Excel / CSV import

IMPORT_MAX_ROWS = 5000
IMPORT_MAX_DAYS_BACK = 400
_PLATFORM_WORDS = {"meta": "meta", "facebook": "meta", "fb": "meta", "instagram": "meta", "insta": "meta", "ig": "meta",
                   "google": "google", "google ads": "google", "adwords": "google", "youtube": "google",
                   "website": "website", "web": "website", "site": "website", "organic": "website", "seo": "website"}
_BUSINESS_WORDS = {"yes print": "yes_print", "yesprint": "yes_print", "print": "yes_print",
                   "yce network": "yce_network", "ycenetwork": "yce_network", "yce": "yce_network", "network": "yce_network",
                   "yes to pharma": "yes_to_pharma", "yestopharma": "yes_to_pharma", "yes 2 pharma": "yes_to_pharma",
                   "pharma": "yes_to_pharma", "other": "other", "others": "other"}


def _norm(v) -> str:
    return " ".join(str(v or "").strip().lower().replace("_", " ").split())


def _parse_date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = str(v or "").strip()
    if not t:
        return None
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%m-%y", "%d/%m/%y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    return None


def _read_table(content: bytes, filename: str) -> list[list]:
    name = filename.lower()
    if name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook

        try:
            wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001
            raise ServiceError("This Excel file could not be read. Save it as .xlsx and try again.") from e
        ws = wb.worksheets[0]
        return [list(r) for r in ws.iter_rows(values_only=True)]
    if name.endswith(".csv"):
        import csv

        text = content.decode("utf-8-sig", errors="replace")
        return [r for r in csv.reader(io.StringIO(text))]
    raise ServiceError("Upload the filled template as .xlsx (Excel) or .csv.")


def import_preview(db: Session, user: User, content: bytes, filename: str) -> dict:
    """Check a filled template without saving anything. Returns days found, errors, and which days already exist."""
    if not is_reporter(user):
        raise ForbiddenError("Only the person who fills the daily lead report can add past records.")
    table = [r for r in _read_table(content, filename) if any(c not in (None, "") for c in r)]
    if not table:
        raise ServiceError("The file is empty.")
    import re as _re

    head = [_re.sub(r"\s*\(.*?\)\s*$", "", _norm(c)) for c in table[0]]  # "From date (10:00)" → "from date"

    def col(*names):
        for n in names:
            if n in head:
                return head.index(n)
        return None
    ci = {"date": col("from date", "from", "date", "day", "period start", "start date"), "business": col("business", "venture", "company"),
          "platform": col("platform", "source"), "leads": col("leads", "lead", "no of leads", "number of leads"),
          "spend": col("amount spent", "amount spent (₹)", "spent", "spend", "cost", "amount"),
          "note": col("campaign / note", "campaign", "note", "notes", "remarks")}
    missing = [k for k in ("date", "platform", "leads", "spend") if ci[k] is None]
    if missing:
        raise ServiceError("The first row must have the column names from the template: Date, Business, Platform, "
                           "Leads, Amount spent, Campaign / note. Missing: " + ", ".join(missing) + ".")
    if len(table) - 1 > IMPORT_MAX_ROWS:
        raise ServiceError(f"At most {IMPORT_MAX_ROWS} rows per file. Split it into smaller files.")

    def cell(r, k):
        i = ci[k]
        return r[i] if i is not None and i < len(r) else None

    errors: list[str] = []
    days: dict[date, list[dict]] = defaultdict(list)
    t = latest_complete(db)
    for n, r in enumerate(table[1:], start=2):
        d = _parse_date(cell(r, "date"))
        if d is None:
            errors.append(f"Row {n}: the date isn't readable (use 16-11-2026).")
            continue
        if d > t:
            errors.append(f"Row {n}: the window starting {d:%d %b %Y} hasn't ended yet.")
            continue
        if d < t - timedelta(days=IMPORT_MAX_DAYS_BACK):
            errors.append(f"Row {n}: {d:%d %b %Y} is more than {IMPORT_MAX_DAYS_BACK} days ago.")
            continue
        plat = _PLATFORM_WORDS.get(_norm(cell(r, "platform")))
        if plat is None:
            errors.append(f"Row {n}: platform must be Meta, Google or Website (found “{cell(r, 'platform') or ''}”).")
            continue
        bus_raw = _norm(cell(r, "business")) if ci["business"] is not None else ""
        bus = _BUSINESS_WORDS.get(bus_raw) if bus_raw else "other"
        if bus is None:
            errors.append(f"Row {n}: business must be Yes Print, YCE Network, Yes To Pharma or Other (found “{cell(r, 'business')}”).")
            continue
        try:
            leads_v = cell(r, "leads")
            leads = int(float(str(leads_v).replace(",", ""))) if leads_v not in (None, "") else 0
            spend_v = cell(r, "spend")
            spend = _money(str(spend_v).replace(",", "").replace("₹", "").strip()) if spend_v not in (None, "") else Decimal("0.00")
        except (ValueError, ArithmeticError):
            errors.append(f"Row {n}: leads and amount spent must be numbers.")
            continue
        if leads < 0 or spend < 0:
            errors.append(f"Row {n}: numbers can't be negative.")
            continue
        days[d].append({"business": bus, "platform": plat, "leads": leads, "spend": spend,
                        "note": (str(cell(r, "note")).strip()[:200] if cell(r, "note") not in (None, "") else None)})

    existing = set(db.scalars(select(LeadReport.report_date).where(LeadReport.report_date.in_(list(days) or [t]))))
    out_days = []
    for d in sorted(days, reverse=True):
        rows = days[d]
        if len(rows) > MAX_ROWS:
            errors.append(f"{d:%d %b %Y}: more than {MAX_ROWS} rows for one day.")
            continue
        tt = totals([type("R", (), r) for r in rows])
        out_days.append({"report_date": d, "period_label": period_label(db, d), "rows": len(rows), **tt, "exists": d in existing,
                         "data": [{**r, "spend": float(r["spend"])} for r in rows]})
    new = [x for x in out_days if not x["exists"]]
    return {
        "days": out_days, "errors": errors[:200], "error_count": len(errors),
        "new_days": len(new), "skipped_days": len(out_days) - len(new),
        "totals": totals([type("R", (), r) for x in new for r in days[x["report_date"]]]),
    }


def import_commit(db: Session, user: User, days: list[dict], *, ip: str | None) -> dict:
    """Save past days that have no report yet. Days that already exist are skipped, never overwritten."""
    if not is_reporter(user):
        raise ForbiddenError("Only the person who fills the daily lead report can add past records.")
    if not days:
        raise ServiceError("Nothing to import.")
    if len(days) > IMPORT_MAX_DAYS_BACK + 1:
        raise ServiceError("Too many days in one import.")
    t = latest_complete(db)
    existing = set(db.scalars(select(LeadReport.report_date).where(
        LeadReport.report_date.in_([d["report_date"] for d in days]))))
    now = utcnow()
    saved, skipped, all_rows = [], [], []
    for d in days:
        day = d["report_date"]
        if day > t or day < t - timedelta(days=IMPORT_MAX_DAYS_BACK):
            raise ServiceError(f"{day:%d %b %Y} is outside the allowed range.")
        if day in existing:
            skipped.append(day)
            continue
        rows = d["rows"]
        if not rows or len(rows) > MAX_ROWS:
            raise ServiceError(f"{day:%d %b %Y}: needs 1 to {MAX_ROWS} rows.")
        rep = LeadReport(report_date=day, submitted_by_id=user.id, submitted_at=now, updated_by_id=user.id,
                         remarks="Added as a past record (import)")
        for pos, r in enumerate(rows):
            if r["business"] not in BUSINESSES or r["platform"] not in PLATFORMS or r["leads"] < 0 or r["spend"] < 0:
                raise ServiceError(f"{day:%d %b %Y}: a row has a wrong value.")
            row = LeadReportRow(position=pos, business=r["business"], platform=r["platform"], leads=int(r["leads"]),
                                spend=_money(r["spend"]), note=(r.get("note") or None))
            rep.rows.append(row)
            all_rows.append(row)
        db.add(rep)
        saved.append(day)
    db.flush()
    tot = totals(all_rows)
    if saved:
        span = (f"{period_label(db, min(saved))} … {period_label(db, max(saved))}" if len(saved) > 1
                else period_label(db, saved[0]))
        log_activity(db, actor_id=user.id, action="lead_report.imported", entity_type="lead_report", entity_id=None,
                     details={"days": len(saved), "from": min(saved).isoformat(), "to": max(saved).isoformat(),
                              "skipped_existing": [x.isoformat() for x in skipped], "leads": tot["leads"],
                              "spend": str(tot["spend"])}, ip_address=ip)
        cpl_txt = f"₹{tot['cpl']}" if tot["cpl"] is not None else "—"
        notify(db, active_admin_ids(db), type="lead_report.imported",
               title=f"{user.full_name} added past lead records: {len(saved)} day{'s' if len(saved) != 1 else ''} ({span})",
               body=f"Leads {tot['leads']} · Spent ₹{tot['spend']} · CPL {cpl_txt}", actor_id=user.id, for_admin=True,
               link="/admin/lead-reports")
    return {"saved_days": len(saved), "skipped_days": len(skipped), "totals": tot}


def template_xlsx(db: Session) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Lead records"
    cut = get_config(db)["cutoff_time"]
    headers = [f"From date ({cut})", "Business", "Platform", "Leads", "Amount spent", "Campaign / note"]
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="12203B")
    y = latest_complete(db)
    ws.append([y.strftime("%d-%m-%Y"), "Yes Print", "Meta", 42, 3150, "File covers (example: delete this row)"])
    ws.append([y.strftime("%d-%m-%Y"), "Yes To Pharma", "Google", 9, 1800, "(example: delete this row)"])
    for col, w in zip("ABCDEF", (14, 18, 12, 10, 16, 40)):
        ws.column_dimensions[col].width = w
    biz = DataValidation(type="list", formula1='"Yes Print,YCE Network,Yes To Pharma,Other"', allow_blank=False)
    plat = DataValidation(type="list", formula1='"Meta,Google,Website"', allow_blank=False)
    for dv, rng in ((biz, "B2:B5001"), (plat, "C2:C5001")):
        dv.error, dv.errorTitle = "Choose from the list", "Not allowed"
        ws.add_data_validation(dv)
        dv.add(rng)
    ws.freeze_panes = "A2"
    help_ws = wb.create_sheet("How to fill")
    for line in (
        "One row per business + platform per day. The same platform can appear more than once on a day (one row per campaign).",
        f"Each row's date is the START of its 24-hour window: for {cut} on 5 Nov to {cut} on 6 Nov, write 05-11-2026.",
        "Date format: day-month-year, e.g. 05-11-2026. Only windows that have ended, up to 400 days back.",
        "Business: Yes Print, YCE Network, Yes To Pharma or Other (pick from the list).",
        "Platform: Meta, Google or Website (pick from the list).",
        "Leads and Amount spent: numbers only (0 is fine). Cost per lead is calculated by Yes Print CRM 360.",
        "Days that already have a report in Yes Print CRM 360 are skipped, never overwritten.",
    ):
        help_ws.append([line])
    help_ws.column_dimensions["A"].width = 120
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
