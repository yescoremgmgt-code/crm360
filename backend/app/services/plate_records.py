"""v2.112 (Boss, 1 Jan 2027): number of plates — for the internal record.

The designer enters ONE total number of plates for the whole plate e-mail (the e-mail itself doesn't mention it).
The Boss / Lallan Sir enter it too when they mark a plate sent by hand. The Plates report shows the totals per plate
vendor for any period, so the vendor's bill can be checked. The Boss or Lallan Sir can correct a number.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PlateSend, SalesOrder, User, Vendor
from app.services import orders as base
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

MAX_PLATES = 1000


def can_view(user: User) -> bool:
    """The Boss and Lallan Sir (plate role, not a designer)."""
    from app.services.order_production import DESIGN_ROLES

    lallan = base.has_role(user, "plate") and not any(r in (user.work_roles or []) for r in DESIGN_ROLES)
    return base.is_admin(user) or lallan


def clean_plates(n) -> int:
    try:
        v = int(n)
    except (TypeError, ValueError) as e:
        raise ServiceError("Enter the number of plates.", field="plates") from e
    if v < 1 or v > MAX_PLATES:
        raise ServiceError(f"The number of plates must be between 1 and {MAX_PLATES}.", field="plates")
    return v


def record(db: Session, user: User, *, vendor: Vendor | None, vendor_name: str, plates: int,
           orders: list[SalesOrder], manual: bool, gmail_id: str | None = None, note: str | None = None) -> PlateSend:
    r = PlateSend(sent_by_id=user.id if getattr(user, "id", 0) else None, vendor_id=vendor.id if vendor else None,
                  vendor_name=vendor_name, plates=plates, order_ids=[o.id for o in orders],
                  order_codes=", ".join(o.order_code for o in orders), manual=manual, gmail_id=gmail_id,
                  note=(note or None))
    db.add(r)
    db.flush()
    return r


def mark_failed(db: Session, gmail_id: str | None, order_id: int) -> None:
    """'E-mail failed – send again': that e-mail's plates don't count (they are entered again with the new send)."""
    q = select(PlateSend).where(PlateSend.failed.is_(False), PlateSend.order_ids.any(order_id))
    if gmail_id:
        q = q.where(PlateSend.gmail_id == gmail_id)
    for r in db.scalars(q):
        r.failed = True


def _tz():
    from app.services.lead_reports import _tz as tz

    return tz()


def report(db: Session, user: User, start: date, end: date) -> dict:
    if not can_view(user):
        raise ForbiddenError("The Plates report is for the Boss and Lallan Sir.")
    if end < start or (end - start).days > 400:
        raise ServiceError("Choose a period of about a year or less.")
    lo = datetime.combine(start, time(0), _tz())
    hi = datetime.combine(end + timedelta(days=1), time(0), _tz())
    rows = list(db.scalars(select(PlateSend).where(PlateSend.sent_at >= lo, PlateSend.sent_at < hi)
                           .order_by(PlateSend.sent_at.desc())))
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({r.sent_by_id for r in rows if r.sent_by_id})))}
    custs = {o.id: o.customer_name for o in db.scalars(select(SalesOrder).where(
        SalesOrder.id.in_({i for r in rows for i in (r.order_ids or [])})))} if rows else {}
    per: dict[str, dict] = defaultdict(lambda: {"plates": 0, "sends": 0, "jobs": 0})
    for r in rows:
        if r.failed:
            continue
        v = per[r.vendor_name]
        v["plates"] += r.plates
        v["sends"] += 1
        v["jobs"] += len(r.order_ids or [])
    vendors = sorted(({"vendor": k, **v} for k, v in per.items()), key=lambda x: -x["plates"])
    return {
        "start": start, "end": end,
        "total_plates": sum(v["plates"] for v in vendors), "total_sends": sum(v["sends"] for v in vendors),
        "vendors": vendors,
        "sends": [{"id": r.id, "sent_at": r.sent_at, "vendor": r.vendor_name, "plates": r.plates,
                   "orders": r.order_codes, "order_ids": list(r.order_ids or []),
                   "customers": ", ".join(dict.fromkeys(custs.get(i, "") for i in (r.order_ids or []) if custs.get(i))),
                   "by": names.get(r.sent_by_id), "manual": r.manual, "failed": r.failed, "note": r.note}
                  for r in rows],
    }


def edit(db: Session, user: User, send_id: int, plates, *, ip: str | None) -> PlateSend:
    if not can_view(user):
        raise ForbiddenError("Only the Boss or Lallan Sir can correct the number of plates.")
    r = db.get(PlateSend, send_id)
    if r is None:
        raise NotFoundError("Not found.")
    n = clean_plates(plates)
    if n == r.plates:
        raise ServiceError("Nothing was changed.")
    old = r.plates
    r.plates = n
    log_activity(db, actor_id=user.id, action="plates.corrected", entity_type="plate_send", entity_id=r.id,
                 details={"from": old, "to": n, "orders": r.order_codes}, ip_address=ip)
    for oid in r.order_ids or []:
        o = db.get(SalesOrder, oid)
        if o is not None:
            base._event(db, o, user, "order.plates_corrected", ip=ip,
                        changes=[{"field": "plates", "label": "No. of plates", "old": str(old), "new": str(n)}],
                        details={"e-mail": r.order_codes})
    return r


def for_order(db: Session, o: SalesOrder) -> int | None:
    """The plates of the latest (not failed) send that included this order."""
    r = db.scalar(select(PlateSend).where(PlateSend.order_ids.any(o.id), PlateSend.failed.is_(False))
                  .order_by(PlateSend.id.desc()).limit(1))
    return r.plates if r else None
