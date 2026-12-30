"""v2.106: ad sets and the daily lead quality report.

- Ad sets are created once by the "ad_sets_manager" work role (Hitesh): name, business, platform (Meta / Google),
  daily budget, detailed targeting, reel links, status (running / paused / stopped). Every change is logged.
- Each day's lead report has one row per ad set (spend + leads typed from Ads Manager, cost per lead calculated).
  The row keeps the ad set's daily budget of that day.
- Lead quality (work role "lead_quality", Satish Sir): for each lead report window, per ad set: leads analysed,
  quality (Excellent / Good / Average / Below average / Bad) and an observation. Due the next day at a time the
  Boss sets; reminder 30 minutes before, alert to the Boss when it is missing.
- The ad set report puts spend, leads, cost per lead and quality of each ad set side by side for any dates.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import AppSetting, LeadAdSet, LeadQualityReport, LeadQualityRow, LeadReport, LeadReportRow, User
from app.services import lead_reports as lr
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify

AD_PLATFORMS = {"meta": "Meta", "google": "Google"}
STATUSES = {"running": "Running", "paused": "Paused", "stopped": "Stopped"}
QUALITY = {"excellent": "Excellent", "good": "Good", "average": "Average", "below_average": "Below average", "bad": "Bad"}
SCORE = {"excellent": 5, "good": 4, "average": 3, "below_average": 2, "bad": 1}
MAX_LINKS = 10
Q_KEY = "lead_quality"
Q_DEFAULT_DUE = "17:00"
Q_ROLE = "lead_quality"


# ----------------------------------------------------------------------------- who

def is_quality(u: User) -> bool:
    return u.is_active and Q_ROLE in (u.work_roles or [])


def can_see_quality(u: User) -> bool:
    return lr.can_view(u) or is_quality(u)


def _require_manage(u: User) -> None:
    if not lr.is_ad_manager(u):
        raise ForbiddenError("Only the people chosen by the Boss can create or edit ad sets.")


def _require_quality_view(u: User) -> None:
    if not can_see_quality(u):
        raise ForbiddenError("Lead quality is for the Boss, the ad team and the person who rates the leads.")


def quality_people(db: Session) -> list[User]:
    from app.models.enums import UserRole

    rows = db.scalars(select(User).where(User.role == UserRole.EMPLOYEE.value, User.is_active.is_(True),
                                         User.deleted_at.is_(None))).all()
    return [u for u in rows if Q_ROLE in (u.work_roles or [])]


def managers(db: Session) -> list[User]:
    from app.models.enums import UserRole

    rows = db.scalars(select(User).where(User.role == UserRole.EMPLOYEE.value, User.is_active.is_(True),
                                         User.deleted_at.is_(None))).all()
    return [u for u in rows if "ad_sets_manager" in (u.work_roles or [])]


# ----------------------------------------------------------------------------- ad sets

def _clean_links(links) -> list[str]:
    out: list[str] = []
    for raw in links or []:
        v = str(raw or "").strip()
        if not v:
            continue
        if not (v.startswith("http://") or v.startswith("https://")):
            v = "https://" + v
        if len(v) > 500:
            raise ServiceError("A reel link is too long.", field="reel_links")
        if " " in v:
            raise ServiceError(f"This doesn't look like a link: {v}", field="reel_links")
        if v not in out:
            out.append(v)
    if len(out) > MAX_LINKS:
        raise ServiceError(f"At most {MAX_LINKS} reel links per ad set.", field="reel_links")
    return out


def ad_set_out(a: LeadAdSet, *, money: bool = True) -> dict:
    return {"id": a.id, "name": a.name, "business": a.business, "business_label": lr.BUSINESSES.get(a.business, a.business),
            "platform": a.platform, "platform_label": AD_PLATFORMS.get(a.platform, a.platform),
            "daily_budget": lr._money(a.daily_budget) if money else None, "targeting": a.targeting,
            "reel_links": list(a.reel_links or []), "whatsapp_number": a.whatsapp_number,
            "whatsapp_holder": a.whatsapp_holder, "status": a.status, "status_label": STATUSES.get(a.status, a.status),
            "created_at": a.created_at, "updated_at": a.updated_at}


_ORDER = {"running": 0, "paused": 1, "stopped": 2}


def list_ad_sets(db: Session, user: User) -> list[dict]:
    _require_quality_view(user)
    rows = db.scalars(select(LeadAdSet)).all()
    rows.sort(key=lambda a: (_ORDER.get(a.status, 9), list(lr.BUSINESSES).index(a.business) if a.business in lr.BUSINESSES else 9,
                             a.platform, a.name.lower()))
    return [ad_set_out(a, money=lr.can_view(user)) for a in rows]


def _validate(data: dict) -> dict:
    name = (data.get("name") or "").strip()
    if len(name) < 2:
        raise ServiceError("Give the ad set a name.", field="name")
    if len(name) > 120:
        raise ServiceError("The name is too long (max 120 letters).", field="name")
    if data.get("business") not in lr.BUSINESSES:
        raise ServiceError("Choose the business.", field="business")
    if data.get("platform") not in AD_PLATFORMS:
        raise ServiceError("Choose Meta or Google.", field="platform")
    try:
        budget = lr._money(data.get("daily_budget"))
    except Exception as e:  # noqa: BLE001
        raise ServiceError("Enter the daily budget.", field="daily_budget") from e
    if budget < 0 or budget > Decimal("10000000"):
        raise ServiceError("The daily budget looks wrong.", field="daily_budget")
    status = data.get("status") or "running"
    if status not in STATUSES:
        raise ServiceError("Choose running, paused or stopped.", field="status")
    targeting = (data.get("targeting") or "").strip()[:5000] or None
    raw = (data.get("whatsapp_number") or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    if not digits:
        raise ServiceError("Enter the WhatsApp number the leads come to.", field="whatsapp_number")
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 10 or any(ch not in "0123456789+ -" for ch in raw):
        raise ServiceError("The WhatsApp number must be a 10-digit mobile number.", field="whatsapp_number")
    holder = " ".join((data.get("whatsapp_holder") or "").split())
    if len(holder) < 2:
        raise ServiceError("Enter who holds the WhatsApp phone.", field="whatsapp_holder")
    if len(holder) > 120:
        raise ServiceError("The phone holder's name is too long.", field="whatsapp_holder")
    return {"whatsapp_number": digits, "whatsapp_holder": holder,"name": name, "business": data["business"], "platform": data["platform"], "daily_budget": budget,
            "targeting": targeting, "reel_links": _clean_links(data.get("reel_links")), "status": status}


def _snapshot(a: LeadAdSet) -> dict:
    return {"name": a.name, "business": a.business, "platform": a.platform, "daily_budget": str(lr._money(a.daily_budget)),
            "targeting": a.targeting, "reel_links": list(a.reel_links or []), "whatsapp_number": a.whatsapp_number,
            "whatsapp_holder": a.whatsapp_holder, "status": a.status}


def create_ad_set(db: Session, user: User, data: dict, *, ip: str | None) -> LeadAdSet:
    _require_manage(user)
    v = _validate(data)
    a = LeadAdSet(**v, created_by_id=user.id, created_at=lr.utcnow(), updated_by_id=user.id)
    db.add(a)
    db.flush()
    log_activity(db, actor_id=user.id, action="ad_set.created", entity_type="lead_ad_set", entity_id=a.id,
                 details={"to": _snapshot(a)}, ip_address=ip)
    return a


def update_ad_set(db: Session, user: User, ad_set_id: int, data: dict, *, ip: str | None) -> LeadAdSet:
    _require_manage(user)
    a = db.get(LeadAdSet, ad_set_id)
    if a is None:
        raise NotFoundError("Ad set not found.")
    v = _validate(data)
    before = _snapshot(a)
    for k, val in v.items():
        setattr(a, k, val)
    a.updated_by_id = user.id
    db.flush()
    after = _snapshot(a)
    if before == after:
        raise ServiceError("Nothing was changed.")
    log_activity(db, actor_id=user.id, action="ad_set.updated", entity_type="lead_ad_set", entity_id=a.id,
                 details={"from": before, "to": after}, ip_address=ip)
    return a


def ad_set_changes(db: Session, user: User, ad_set_id: int) -> list[dict]:
    """The ad set's history (budget and other changes), newest first."""
    lr._require_view(user)
    from app.models import ActivityLog

    logs = db.scalars(select(ActivityLog).where(ActivityLog.entity_type == "lead_ad_set", ActivityLog.entity_id == ad_set_id)
                      .order_by(ActivityLog.id.desc()).limit(100)).all()
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({g.actor_id for g in logs if g.actor_id})))}
    out = []
    for g in logs:
        d = g.details or {}
        a, b = d.get("from") or {}, d.get("to") or {}
        changed = [k for k in b if a.get(k) != b.get(k)] if a else []
        out.append({"at": g.created_at, "by": names.get(g.actor_id),
                    "action": "created" if g.action == "ad_set.created" else "changed",
                    "changes": [{"field": k, "from": a.get(k), "to": b.get(k)} for k in changed]})
    return out


# ----------------------------------------------------------------------------- ad set report

def _score_label(score: float | None) -> str | None:
    if score is None:
        return None
    best = min(SCORE, key=lambda k: abs(SCORE[k] - score))
    return QUALITY[best]


def ad_set_report(db: Session, user: User, start: date, end: date) -> dict:
    """Per ad set for the dates: spend, leads, cost per lead, days run, budget, and lead quality."""
    lr._require_view(user)
    if end < start:
        raise ServiceError("The end date is before the start date.")
    if (end - start).days > 400:
        raise ServiceError("Choose a period of about a year or less.")
    rows = db.execute(select(LeadReportRow, LeadReport.report_date).join(LeadReport)
                      .where(LeadReportRow.ad_set_id.is_not(None), LeadReport.report_date >= start,
                             LeadReport.report_date <= end)).all()
    qrows = db.execute(select(LeadQualityRow, LeadQualityReport.report_date).join(LeadQualityReport)
                       .where(LeadQualityReport.report_date >= start, LeadQualityReport.report_date <= end)).all()
    days: dict[int, dict[date, dict]] = defaultdict(dict)
    for r, d in rows:
        x = days[r.ad_set_id].setdefault(d, {"spend": Decimal("0"), "leads": 0, "budget": None})
        x["spend"] += Decimal(r.spend)
        x["leads"] += r.leads
        x["budget"] = r.budget
    quality: dict[int, dict[date, LeadQualityRow]] = defaultdict(dict)
    for q, d in qrows:
        quality[q.ad_set_id][d] = q
    ids = set(days) | set(quality)
    sets = {a.id: a for a in db.scalars(select(LeadAdSet).where(LeadAdSet.id.in_(ids))).all()} if ids else {}
    out = []
    for sid in ids:
        a = sets.get(sid)
        if a is None:
            continue
        dd = days.get(sid, {})
        qq = quality.get(sid, {})
        spend = sum((x["spend"] for x in dd.values()), Decimal("0"))
        leads = sum(x["leads"] for x in dd.values())
        over = sum(1 for x in dd.values() if x["budget"] is not None and x["spend"] > Decimal(x["budget"]))
        counts = Counter(q.quality for q in qq.values())
        analysed = sum(q.analysed for q in qq.values())
        weight = sum(max(q.analysed, 1) for q in qq.values())
        score = round(sum(SCORE[q.quality] * max(q.analysed, 1) for q in qq.values()) / weight, 2) if weight else None
        latest = max(qq.items(), key=lambda kv: kv[0]) if qq else None
        series = []
        for d in sorted(set(dd) | set(qq)):
            x = dd.get(d)
            q = qq.get(d)
            series.append({"report_date": d, "spend": lr._money(x["spend"]) if x else None, "leads": x["leads"] if x else None,
                           "budget": lr._money(x["budget"]) if x and x["budget"] is not None else None,
                           "cpl": lr.cpl(x["spend"], x["leads"]) if x else None,
                           "quality": q.quality if q else None, "quality_label": QUALITY.get(q.quality) if q else None,
                           "analysed": q.analysed if q else None, "observation": q.observation if q else None})
        out.append({**ad_set_out(a), "spend": lr._money(spend), "leads": leads, "cpl": lr.cpl(spend, leads),
                    "days_run": len(dd), "days_over_budget": over, "analysed": analysed,
                    "quality_counts": {k: counts.get(k, 0) for k in QUALITY}, "quality_score": score,
                    "quality_label": _score_label(score), "rated_days": len(qq),
                    "latest_observation": ({"report_date": latest[0], "text": latest[1].observation}
                                           if latest and latest[1].observation else None),
                    "days": series})
    # cheapest leads first; ad sets with no leads last
    out.sort(key=lambda x: (x["cpl"] is None, x["cpl"] if x["cpl"] is not None else 0, -x["leads"]))
    tot_spend = sum((x["spend"] for x in out), Decimal("0"))
    tot_leads = sum(x["leads"] for x in out)
    return {"start": start, "end": end, "ad_sets": out,
            "totals": {"spend": lr._money(tot_spend), "leads": tot_leads, "cpl": lr.cpl(tot_spend, tot_leads)},
            "quality": QUALITY}


# ----------------------------------------------------------------------------- lead quality: settings

def q_config(db: Session) -> dict:
    row = db.get(AppSetting, Q_KEY)
    v = (row.value or {}) if row else {}
    try:
        start = date.fromisoformat(v["tracking_start"]) if v.get("tracking_start") else None
    except ValueError:
        start = None
    return {"due_time": v.get("due_time") or Q_DEFAULT_DUE, "enabled": bool(v.get("enabled", True)),
            "reminded": v.get("reminded"), "missed_alerted": v.get("missed_alerted"),
            "tracking_start": start or lr.latest_complete(db), "tracking_start_saved": start is not None}


def _q_save_state(db: Session, **changes) -> None:
    row = db.get(AppSetting, Q_KEY)
    if row is None:
        row = AppSetting(key=Q_KEY, value={})
        db.add(row)
    row.value = {**(row.value or {}), **changes}
    row.updated_at = lr.utcnow()


def q_set_config(db: Session, admin: User, *, due_time: str | None, enabled: bool | None, ip: str | None) -> dict:
    if not lr.is_boss(admin):
        raise ForbiddenError("Only the Boss can change the lead quality settings.")
    before = q_config(db)
    changes: dict = {}
    if due_time is not None:
        try:
            h, m = lr._hm(due_time)
            assert 0 <= h <= 23 and 0 <= m <= 59
        except (ValueError, AssertionError) as e:
            raise ServiceError("The time must look like 17:00.", field="due_time") from e
        cut = lr._hm(lr.get_config(db)["cutoff_time"])
        if (h, m) < cut:
            raise ServiceError(f"The time must be after the lead report window ends ({cut[0]:02d}:{cut[1]:02d}).",
                               field="due_time")
        changes["due_time"] = f"{h:02d}:{m:02d}"
    if enabled is not None:
        changes["enabled"] = enabled
    _q_save_state(db, **changes)
    db.get(AppSetting, Q_KEY).updated_by_id = admin.id
    after = q_config(db)
    log_activity(db, actor_id=admin.id, action="lead_quality.settings", entity_type="setting", entity_id=None,
                 details={"from": {k: str(before[k]) for k in ("due_time", "enabled")},
                          "to": {k: str(after[k]) for k in ("due_time", "enabled")}}, ip_address=ip)
    return after


def q_due_at(db: Session, report_date: date) -> datetime:
    h, m = lr._hm(q_config(db)["due_time"])
    return datetime.combine(report_date + timedelta(days=1), time(h, m), lr._tz())


def _q_status(db: Session, report_date: date, rep: LeadQualityReport | None, cfg: dict) -> str:
    if report_date < cfg["tracking_start"]:
        return "past" if rep is not None else "none"
    due = q_due_at(db, report_date)
    if rep is None:
        return "missing" if lr.utcnow() > due else "pending"
    return "late" if rep.submitted_at > due else "submitted"


# ----------------------------------------------------------------------------- lead quality: read / write

def _q_load(db: Session, report_date: date) -> LeadQualityReport | None:
    return db.scalar(select(LeadQualityReport).where(LeadQualityReport.report_date == report_date)
                     .options(selectinload(LeadQualityReport.rows).selectinload(LeadQualityRow.ad_set),
                              selectinload(LeadQualityReport.submitted_by), selectinload(LeadQualityReport.updated_by)))


def q_can_edit(db: Session, user: User, rep: LeadQualityReport | None, report_date: date) -> bool:
    if not is_quality(user) or report_date > lr.latest_complete(db):
        return False
    return rep is None or lr.utcnow() < lr._edit_closes(report_date)


def q_detail(db: Session, user: User, report_date: date) -> dict:
    _require_quality_view(user)
    cfg = q_config(db)
    rep = _q_load(db, report_date)
    lead = lr._load(db, report_date)
    show_money = lr.can_view(user)
    lines: dict[int, dict] = {}
    if lead is not None:
        for r in lead.rows:
            if r.ad_set_id and r.ad_set:
                x = lines.setdefault(r.ad_set_id, {**ad_set_out(r.ad_set, money=show_money), "leads": 0,
                                                   "spend": Decimal("0") if show_money else None})
                x["leads"] += r.leads
                if show_money:
                    x["spend"] += Decimal(r.spend)
    else:
        for a in db.scalars(select(LeadAdSet).where(LeadAdSet.status == "running")).all():
            lines[a.id] = {**ad_set_out(a, money=show_money), "leads": None, "spend": None}
    for q in rep.rows if rep else []:
        lines.setdefault(q.ad_set_id, {**ad_set_out(q.ad_set, money=show_money), "leads": None, "spend": None})
    saved = {q.ad_set_id: q for q in rep.rows} if rep else {}
    out_lines = []
    for sid, x in lines.items():
        q = saved.get(sid)
        if show_money and x.get("spend") is not None:
            x["spend"] = lr._money(x["spend"])
        out_lines.append({**x, "analysed": q.analysed if q else None, "quality": q.quality if q else None,
                          "quality_label": QUALITY.get(q.quality) if q else None,
                          "observation": q.observation if q else None})
    out_lines.sort(key=lambda x: (list(lr.BUSINESSES).index(x["business"]) if x["business"] in lr.BUSINESSES else 9,
                                  x["platform"], x["name"].lower()))
    st = _q_status(db, report_date, rep, cfg)
    return {"report_date": report_date, "period_label": lr.period_label(db, report_date), "status": st,
            "status_label": lr._status_label(st), "due_at": q_due_at(db, report_date), "due_time": cfg["due_time"],
            "can_edit": q_can_edit(db, user, rep, report_date), "exists": rep is not None,
            "lead_report_in": lead is not None, "lines": out_lines, "quality_options": QUALITY,
            "submitted_by": rep.submitted_by.full_name if rep else None, "submitted_at": rep.submitted_at if rep else None,
            "updated_by": rep.updated_by.full_name if rep and rep.updated_by else None,
            "updated_at": rep.updated_at if rep else None,
            "people": [u.full_name for u in quality_people(db)], "show_money": show_money}


def q_save(db: Session, user: User, report_date: date, rows: list[dict], *, ip: str | None) -> LeadQualityReport:
    _require_quality_view(user)
    if not is_quality(user):
        raise ForbiddenError("Only the person who rates the leads can fill this report.")
    if report_date > lr.latest_complete(db):
        _, end = lr.period(db, report_date)
        raise ServiceError(f"These 24 hours haven't ended yet. They end {end:%d %b} at {lr._ampm(end)}.")
    rep = _q_load(db, report_date)
    if not q_can_edit(db, user, rep, report_date):
        raise ForbiddenError("This day is locked now.")
    clean: dict[int, dict] = {}
    for r in rows:
        sid = int(r.get("ad_set_id") or 0)
        a = db.get(LeadAdSet, sid)
        if a is None:
            raise ServiceError("That ad set no longer exists.")
        if sid in clean:
            raise ServiceError(f"{a.name} is entered twice.")
        quality = r.get("quality")
        if not quality:
            continue  # not rated: left out
        if quality not in QUALITY:
            raise ServiceError(f"{a.name}: choose the quality.")
        analysed = r.get("analysed")
        if not isinstance(analysed, int) or analysed < 0 or analysed > 100000:
            raise ServiceError(f"{a.name}: enter how many leads you analysed (0 or more).")
        clean[sid] = {"analysed": analysed, "quality": quality,
                      "observation": (r.get("observation") or "").strip()[:3000] or None, "name": a.name}
    if not clean:
        raise ServiceError("Rate at least one ad set.")
    now = lr.utcnow()
    first = rep is None
    desc = lambda d: {v["name"]: f"{v['analysed']} analysed · {QUALITY[v['quality']]}" + (f" · {v['observation']}" if v["observation"] else "")  # noqa: E731
                      for v in d.values()}
    if first:
        rep = LeadQualityReport(report_date=report_date, submitted_by_id=user.id, submitted_at=now, updated_by_id=user.id)
        db.add(rep)
        before = {}
    else:
        before = desc({q.ad_set_id: {"analysed": q.analysed, "quality": q.quality, "observation": q.observation,
                                     "name": q.ad_set.name} for q in rep.rows})
        if before == desc(clean):
            raise ServiceError("Nothing was changed.")
        rep.rows.clear()
        db.flush()
        rep.updated_by_id = user.id
    for sid, v in clean.items():
        rep.rows.append(LeadQualityRow(ad_set_id=sid, analysed=v["analysed"], quality=v["quality"], observation=v["observation"]))
    db.flush()
    log_activity(db, actor_id=user.id, action="lead_quality.submitted" if first else "lead_quality.updated",
                 entity_type="lead_quality_report", entity_id=rep.id,
                 details={"report_date": report_date.isoformat(), "before": before, "after": desc(clean)}, ip_address=ip)
    counts = Counter(v["quality"] for v in clean.values())
    summary = " · ".join(f"{QUALITY[k]} {counts[k]}" for k in QUALITY if counts.get(k))
    day = lr.period_label(db, report_date)
    if report_date >= q_config(db)["tracking_start"]:
        notify(db, active_admin_ids(db), type="lead_quality.submitted",
               title=(f"Lead quality {day} from {user.full_name}" if first else f"{user.full_name} corrected lead quality for {day}"),
               body=f"{len(clean)} ad sets · {summary}", actor_id=user.id, for_admin=True,
               link=f"/admin/lead-quality/{report_date.isoformat()}", tag=f"lead-quality-{report_date}")
        team = [u.id for u in managers(db) if u.id != user.id]
        if team:
            notify(db, team, type="lead_quality.submitted", title=f"Lead quality for {day} is in",
                   body=summary, actor_id=user.id, link=f"/employee/lead-quality/{report_date.isoformat()}")
    return rep


def q_history(db: Session, user: User, start: date, end: date) -> dict:
    _require_quality_view(user)
    if end < start or (end - start).days > 400:
        raise ServiceError("Choose a period of about a year or less.")
    cfg = q_config(db)
    reps = {r.report_date: r for r in db.scalars(
        select(LeadQualityReport).where(LeadQualityReport.report_date >= start, LeadQualityReport.report_date <= end)
        .options(selectinload(LeadQualityReport.rows), selectinload(LeadQualityReport.submitted_by)))}
    days = []
    d = end
    while d >= start:
        r = reps.get(d)
        st = _q_status(db, d, r, cfg)
        counts = Counter(q.quality for q in r.rows) if r else Counter()
        days.append({"report_date": d, "period_label": lr.period_label(db, d), "status": st,
                     "status_label": lr._status_label(st), "ad_sets": len(r.rows) if r else 0,
                     "analysed": sum(q.analysed for q in r.rows) if r else 0,
                     "counts": {k: counts.get(k, 0) for k in QUALITY},
                     "submitted_by": r.submitted_by.full_name if r else None, "submitted_at": r.submitted_at if r else None})
        d -= timedelta(days=1)
    return {"start": start, "end": end, "days": days, "due_time": cfg["due_time"], "quality": QUALITY,
            "latest_complete": lr.latest_complete(db), "people": [u.full_name for u in quality_people(db)],
            "can_fill": is_quality(user)}


# ----------------------------------------------------------------------------- reminders (every minute)

def watch(db: Session) -> dict:
    cfg = q_config(db)
    out = {"reminded": False, "missed": False}
    if not cfg["tracking_start_saved"]:
        _q_save_state(db, tracking_start=cfg["tracking_start"].isoformat())
    if not cfg["enabled"]:
        return out
    if not db.scalar(select(LeadAdSet.id).limit(1)):
        return out  # nothing to rate until ad sets exist
    y = lr.latest_complete(db)
    if db.scalar(select(LeadQualityReport.id).where(LeadQualityReport.report_date == y)):
        return out
    due = q_due_at(db, y)
    now = lr.utcnow()
    key = y.isoformat()
    people = [u.id for u in quality_people(db)]
    day = lr.period_label(db, y)
    if due - timedelta(minutes=30) <= now < due and cfg.get("reminded") != key and people:
        notify(db, people, type="lead_quality.reminder", title=f"Lead quality ({day}) is due at {cfg['due_time']}",
               body="Rate the leads of each ad set: leads analysed, quality and your observation.",
               link=f"/employee/lead-quality/{key}")
        _q_save_state(db, reminded=key)
        out["reminded"] = True
    if now >= due and cfg.get("missed_alerted") != key and now - due < timedelta(hours=12):
        who = ", ".join(u.full_name for u in quality_people(db)) or "nobody has the lead quality role"
        notify(db, active_admin_ids(db), type="lead_quality.missing", title=f"Lead quality ({day}) not submitted",
               body=f"Due {cfg['due_time']} · {who}", for_admin=True, link=f"/admin/lead-quality/{key}")
        if people:
            notify(db, people, type="lead_quality.missing", title=f"Lead quality ({day}) is overdue",
                   body="Please submit it now. The Boss has been informed.", link=f"/employee/lead-quality/{key}")
        _q_save_state(db, missed_alerted=key)
        out["missed"] = True
    return out
