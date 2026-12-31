"""v2.29: automatic, fair designer assignment (agreed with the Boss, 28 Nov 2026).

- Designers mark themselves present each day ("I'm present today"). The Boss and management can correct it.
- A submitted order (not an old imported one) skips Management Review. As soon as its advance payment is
  verified it goes to a present designer:
      the designer with the FEWEST orders given today (older or open jobs don't count; every order counts as 1);
      a tie is broken at random.
- No payment check yet  → the order waits as "Waiting for payment check".
- No designer present   → it waits as "Waiting for a designer" and goes to the first designer who marks present.
- Reassigning (change designer) stays with the Boss and management, as before.

v2.72 (Boss, 17 Dec 2026) — Order Pool with a 15-minute gap:
- New orders wait in the ORDER POOL ("Waiting for a designer") and are given out one at a time.
- A designer who was just given an order gets no new one for 15 minutes (GAP), so 5 orders with 1 designer
  present = 1 now, the next after 15 minutes, and so on; with 3 present = 3 at once, the other 2 after 15 minutes.
- Each order goes to the present designer (free of the gap) with the FEWEST OPEN design orders right now
  (assigned, still in Call/Designing, not inactive); a tie goes to the one who has waited longest for an order.
- The pool is checked every minute, and at once when a designer marks present.
"""
from __future__ import annotations

import random
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import DesignerAttendance, SalesOrder, User
from app.services import orders as base
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

IST = ZoneInfo("Asia/Kolkata")
WAITING = ("awaiting_payment", "awaiting_designer")
GAP = timedelta(minutes=15)  # v2.72: at most one new order per designer every 15 minutes
OPEN_STAGES = ("design", "designing")


def today() -> date:
    return datetime.now(IST).date()


def designers(db: Session) -> list[User]:
    return base.people_with_role(db, "designer")


def present_ids(db: Session, d: date | None = None) -> set[int]:
    d = d or today()
    return set(db.scalars(select(DesignerAttendance.user_id).where(DesignerAttendance.day == d,
                                                                   DesignerAttendance.present.is_(True))))


def jobs_today(db: Session, d: date | None = None) -> dict[int, int]:
    """Orders given to each designer today (first assignment or reassignment), counted once per order."""
    d = d or today()
    start = datetime(d.year, d.month, d.day, tzinfo=IST)
    end = start.replace(hour=23, minute=59, second=59, microsecond=999999)
    rows = db.execute(select(SalesOrder.designer_id, func.count(SalesOrder.id))
                      .where(SalesOrder.designer_id.is_not(None), SalesOrder.designer_assigned_at >= start,
                             SalesOrder.designer_assigned_at <= end, SalesOrder.parent_id.is_(None),  # v2.108: parts aren't new jobs
                             SalesOrder.inactive_at.is_(None))  # v2.51: inactive orders aren't workload
                      .group_by(SalesOrder.designer_id)).all()
    return {uid: n for uid, n in rows}


def last_given(db: Session, d: date | None = None) -> dict[int, datetime]:
    d = d or today()
    start = datetime(d.year, d.month, d.day, tzinfo=IST)
    rows = db.execute(select(SalesOrder.designer_id, func.max(SalesOrder.designer_assigned_at))
                      .where(SalesOrder.designer_id.is_not(None), SalesOrder.designer_assigned_at >= start, SalesOrder.parent_id.is_(None))
                      .group_by(SalesOrder.designer_id)).all()
    return {uid: t for uid, t in rows}


def open_orders(db: Session) -> dict[int, int]:
    """v2.72: each designer's open design orders right now (assigned, in Call or Designing, not inactive)."""
    rows = db.execute(select(SalesOrder.designer_id, func.count(SalesOrder.id))
                      .where(SalesOrder.designer_id.is_not(None), SalesOrder.stage.in_(OPEN_STAGES),
                             SalesOrder.inactive_at.is_(None))
                      .group_by(SalesOrder.designer_id)).all()
    return {uid: n for uid, n in rows}


def last_assigned(db: Session) -> dict[int, datetime]:
    """When each designer was last given an order (any day)."""
    rows = db.execute(select(SalesOrder.designer_id, func.max(SalesOrder.designer_assigned_at))
                      .where(SalesOrder.designer_id.is_not(None), SalesOrder.designer_assigned_at.is_not(None), SalesOrder.parent_id.is_(None))
                      .group_by(SalesOrder.designer_id)).all()
    return {uid: at for uid, at in rows}


def pick(db: Session) -> tuple[User | None, int, bool]:
    """v2.72: the present designer, free of the 15-minute gap, with the fewest open orders.
    Returns (designer, their open orders, anyone_present)."""
    here = present_ids(db)
    pool = [u for u in designers(db) if u.id in here]
    if not pool:
        return None, 0, False
    now = datetime.now(timezone.utc)
    last = last_assigned(db)
    free = [u for u in pool if last.get(u.id) is None or now - last[u.id] >= GAP]
    if not free:
        return None, 0, True
    load = open_orders(db)
    low = min(load.get(u.id, 0) for u in free)
    tied = [u for u in free if load.get(u.id, 0) == low]
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    tied.sort(key=lambda u: last.get(u.id) or oldest)  # waited longest first
    best = [u for u in tied if (last.get(u.id) or oldest) == (last.get(tied[0].id) or oldest)]
    return random.choice(best), low, True


def next_free_at(db: Session) -> datetime | None:
    """v2.72: when the next present designer comes out of the 15-minute gap (None = someone is free now / nobody present)."""
    here = present_ids(db)
    last = last_assigned(db)
    now = datetime.now(timezone.utc)
    times = [last[u] + GAP for u in here if u in last and now - last[u] < GAP]
    if not here or len(times) < len(here):
        return None
    return min(times)


def _advance_ok(db: Session, o: SalesOrder) -> bool:
    from app.services import order_payments as pay

    if o.pay_later:  # v2.37: credit order — assigned without payment
        return True
    # v2.58: the order goes to a designer once the advance proof is attached (it is still verified later)
    return pay.satisfied(pay.payments(db, o), o, "advance", verified_only=False)


def route(db: Session, actor, o: SalesOrder) -> bool:
    """Send a submitted order to a designer if it can go now; otherwise mark what it's waiting for.
    Returns True when a designer was assigned."""
    if o.is_old or o.stage != "management" or o.designer_id is not None:
        return False
    before = (o.stage, o.stage_status)
    if not _advance_ok(db, o):
        if o.stage_status != "awaiting_payment":
            o.stage_status = "awaiting_payment"
        return False
    designer, count, anyone = pick(db)
    if designer is None:
        if o.stage_status != "awaiting_designer":
            o.stage_status = "awaiting_designer"  # in the Order Pool
            if not anyone:
                base._notify(db, base.people_with_role(db, "management") + base.people_with_role(db, "designer_incharge"),
                             type="order.payment_ready",
                             title=f"{o.order_code} is waiting for a designer — no designer has marked present today",
                             body=o.customer_name, order=o, actor=actor)
        return False
    base.assign_designer(db, actor, o, designer, auto=True, frm=before,
                         why=f"Auto-assigned from the Order Pool: {designer.full_name} had {count} open "
                             f"order{'s' if count != 1 else ''} (fewest among designers present)")
    return True


def route_payment_waiting(db: Session) -> int:
    """v2.58: orders that were waiting only for the advance check go to a designer now that the proof is enough."""
    from app.services.order_design import _SYSTEM

    rows = db.scalars(select(SalesOrder).where(SalesOrder.stage == "management", SalesOrder.is_old.is_(False),
                                               SalesOrder.designer_id.is_(None),
                                               SalesOrder.stage_status == "awaiting_payment")
                      .order_by(SalesOrder.submitted_at)).all()
    n = 0
    for o in rows:
        if route(db, _SYSTEM, o):
            n += 1
            db.flush()
    return n


def dispatch_waiting(db: Session, actor) -> int:
    """Give every waiting order (oldest first) to present designers, fairly."""
    rows = db.scalars(select(SalesOrder).where(SalesOrder.stage == "management", SalesOrder.is_old.is_(False),
                                               SalesOrder.designer_id.is_(None),
                                               SalesOrder.stage_status.in_(WAITING + ("pending",)))
                      .order_by(SalesOrder.submitted_at)).all()
    n = 0
    for o in rows:
        if route(db, actor, o):
            n += 1
            db.flush()
    return n


# ----------------------------------------------------------------------------- attendance

def can_manage(user: User) -> bool:
    return base.is_admin(user) or base.manages_designers(user)  # v2.52: + Designer In-charge


def board(db: Session, user: User) -> dict:
    here = present_ids(db)
    counts = jobs_today(db)
    rows = db.scalars(select(DesignerAttendance).where(DesignerAttendance.day == today())).all()
    marked = {r.user_id: r for r in rows}
    people = designers(db)
    pool = db.scalars(select(SalesOrder).where(SalesOrder.stage == "management", SalesOrder.is_old.is_(False),
                                               SalesOrder.designer_id.is_(None),
                                               SalesOrder.stage_status == "awaiting_designer")
                      .order_by(SalesOrder.submitted_at)).all()
    waiting = len(pool)
    load = open_orders(db)
    last = last_assigned(db)
    now = datetime.now(timezone.utc)
    nxt = next_free_at(db)
    from app.services.desktop_alerts import APP_ON, app_seen

    seen = app_seen(db, [u.id for u in people])
    return {
        # v2.72: the Order Pool
        "pool": [{"id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
                  "submitted_at": o.submitted_at.isoformat() if o.submitted_at else None} for o in pool[:50]],
        "next_assignment_at": nxt.isoformat() if nxt and waiting else None,
        "gap_minutes": int(GAP.total_seconds() // 60),
        "day": today().isoformat(),
        "me_designer": any(u.id == user.id for u in people),
        "me_present": user.id in here,
        "can_manage": can_manage(user),
        "waiting_for_designer": waiting,
        "designers": [{"id": u.id, "name": u.full_name, "present": u.id in here, "jobs_today": counts.get(u.id, 0),
                       # v2.103: the Windows app — running if it checked in within 3 minutes
                       "app_seen_at": seen[u.id].isoformat() if u.id in seen else None,
                       "app_on": u.id in seen and now - seen[u.id] < APP_ON,
                       "open_orders": load.get(u.id, 0),
                       "free_at": ((last[u.id] + GAP).isoformat() if u.id in last and now - last[u.id] < GAP else None),
                       "marked_at": marked[u.id].marked_at.isoformat() if u.id in marked else None,
                       "first_marked_at": (marked[u.id].first_marked_at.isoformat()
                                           if u.id in marked and marked[u.id].first_marked_at else None)}
                      for u in sorted(people, key=lambda x: x.full_name.lower())],
    }


def mark(db: Session, user: User, *, present: bool, user_id: int | None = None, ip: str | None = None) -> dict:
    from app.services.activity import log_activity

    target_id = user_id or user.id
    if target_id != user.id and not can_manage(user):
        raise ForbiddenError("Only the Boss and management can mark another designer.")
    target = db.get(User, target_id)
    if target is None or not target.is_active or "designer" not in (target.work_roles or []):
        raise NotFoundError("Designer not found.")
    if target_id == user.id and not present and not can_manage(user):
        raise ServiceError("Ask Lallan Sir or Satish Sir to mark you absent.")
    row = db.get(DesignerAttendance, (target.id, today()))
    if row is None:
        row = DesignerAttendance(user_id=target.id, day=today(), present=present, marked_by_id=user.id,
                                 first_marked_at=datetime.now(timezone.utc) if present else None)
        db.add(row)
    else:
        row.present, row.marked_by_id = present, user.id
        row.marked_at = datetime.now(timezone.utc)
        if present and row.first_marked_at is None:
            row.first_marked_at = row.marked_at
    log_activity(db, actor_id=user.id, action="designer.present" if present else "designer.absent", entity_type="user",
                 entity_id=target.id, details={"day": today().isoformat(), "by_self": target.id == user.id},
                 ip_address=ip)
    db.flush()
    given = dispatch_waiting(db, user) if present else 0
    return {**board(db, user), "assigned_now": given}


# ----------------------------------------------------------------------------- v2.50: attendance record

IST = ZoneInfo("Asia/Kolkata")


def register(db: Session, user: User, start: date, end: date) -> dict:
    """Every designer's attendance between two days: present / absent / not marked, with the time of the first
    "present" mark, the last change and who marked it. For the Boss and management."""
    if not can_manage(user):
        raise ForbiddenError("Only the Boss and management can see the attendance record.")
    if end < start:
        raise ServiceError("The end date is before the start date.", field="end")
    if (end - start).days > 92:
        raise ServiceError("Choose up to 3 months at a time.", field="start")
    rows = db.scalars(select(DesignerAttendance).where(DesignerAttendance.day >= start, DesignerAttendance.day <= end)).all()
    ids = {r.user_id for r in rows} | {u.id for u in designers(db)}
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
    markers = {r.marked_by_id for r in rows if r.marked_by_id}
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(markers)))} if markers else {}

    def t(x: datetime | None) -> str | None:
        return x.astimezone(IST).strftime("%H:%M") if x else None

    by: dict[int, dict[str, dict]] = {}
    for r in rows:
        by.setdefault(r.user_id, {})[r.day.isoformat()] = {
            "present": r.present, "first": t(r.first_marked_at) if r.present else None, "last": t(r.marked_at),
            "by": names.get(r.marked_by_id) if r.marked_by_id and r.marked_by_id != r.user_id else None}
    days = [(start.fromordinal(start.toordinal() + i)) for i in range((end - start).days + 1)]
    out = []
    for uid, u in sorted(people.items(), key=lambda kv: kv[1].full_name.lower()):
        d = by.get(uid, {})
        out.append({"id": uid, "name": u.full_name, "active": bool(u.is_active), "days": d,
                    "present": sum(1 for x in d.values() if x["present"]),
                    "absent": sum(1 for x in d.values() if not x["present"])})
    return {"start": start.isoformat(), "end": end.isoformat(), "days": [x.isoformat() for x in days], "designers": out}


def register_excel(db: Session, user: User, start: date, end: date) -> tuple[bytes, str]:
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    d = register(db, user, start, end)
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    head = ["Designer", "Present", "Absent"] + [date.fromisoformat(x).strftime("%d %b") for x in d["days"]]
    ws.append(head)
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A8A")
        c.alignment = Alignment(horizontal="center")
    for p in d["designers"]:
        cells = []
        for day in d["days"]:
            x = p["days"].get(day)
            cells.append("" if x is None else (x["first"] or "Present") if x["present"] else "Absent")
        ws.append([p["name"], p["present"], p["absent"]] + cells)
    ws.column_dimensions["A"].width = 22
    ws.freeze_panes = "D2"
    ws2 = wb.create_sheet("Details")
    ws2.append(["Date", "Designer", "Status", "First marked present", "Last change", "Marked by"])
    for c in ws2[1]:
        c.font = Font(bold=True)
    for day in d["days"]:
        for p in d["designers"]:
            x = p["days"].get(day)
            if x:
                ws2.append([day, p["name"], "Present" if x["present"] else "Absent", x["first"] or "", x["last"] or "",
                            x["by"] or "Self"])
    for col, w in zip("ABCDEF", (12, 22, 10, 20, 12, 18)):
        ws2.column_dimensions[col].width = w
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"Designer attendance {start.isoformat()} to {end.isoformat()}.xlsx"
