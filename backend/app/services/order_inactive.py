"""v2.51: inactive orders in design (agreed with the Boss, 8 Dec 2026).

- Applies to orders in design / designing, paid or not.
- Automatic: no client response for 5 full working days in a row (Sunday doesn't count, no holiday list).
  A "response" is any of: a proof sent / files added to a proof, the customer approving or rejecting a design,
  a design status update, a file added, a payment added, "Client responded" pressed, the order reactivated, and the
  order arriving in design (designer assigned / stage entered).
- Manual: the Boss, Satish, Lalan (management), the Designer In-charge (v2.52) or the order's designer marks it
  inactive with a reason.
- Active again: the same four people, or automatically when a proof is uploaded or a payment is received.
- While inactive: no stage-delay alert, no delivery-overdue flag on the Designers board, not counted in the designer's
  workload for auto-assignment. When it becomes active again the stage clock resumes (the inactive time is skipped).
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SalesOrder, User
from app.models.orders import OrderEvent
from app.services import orders as base
from app.services.errors import ForbiddenError, ServiceError

IST = ZoneInfo("Asia/Kolkata")
STAGES = ("design", "designing")
WORKING_DAYS = 5
REASON_MIN = 3
AUTO_REASON = "No response from the client for 5 working days."
# events that count as the client responding (the count starts again)
RESPONSE_ACTIONS = (
    "order.version_sent", "order.version_files_added", "order.customer_approved", "order.customer_rejected",
    "order.design_status", "order.file_added", "order.payment_added", "order.payment_no_proof",
    "order.client_responded", "order.reactivated",
)
# events that make an inactive order active again by themselves
WAKE_ACTIONS = ("order.version_sent", "order.version_files_added", "order.payment_added", "order.payment_no_proof")
WAKE_WHY = {"order.version_sent": "a proof was uploaded", "order.version_files_added": "a proof was uploaded",
            "order.payment_added": "a payment was received", "order.payment_no_proof": "a payment was received"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today() -> date:
    return utcnow().astimezone(IST).date()


def can_mark(user: User, o: SalesOrder) -> bool:
    """The Boss, Satish, Lalan or this order's designer."""
    return base.manages_designers(user) or (o.designer_id is not None and o.designer_id == user.id)  # v2.52 in-charge


def can_respond(user: User, o: SalesOrder) -> bool:
    return can_mark(user, o) or o.salesperson_id == user.id


def working_days_between(last: date, upto: date) -> int:
    """Full working days after `last` and before `upto` (Sundays skipped)."""
    n, d = 0, last + timedelta(days=1)
    while d < upto:
        if d.weekday() != 6:
            n += 1
        d += timedelta(days=1)
    return n


def last_response(db: Session, o: SalesOrder) -> datetime | None:
    ev = db.scalar(select(func.max(OrderEvent.created_at)).where(OrderEvent.order_id == o.id,
                                                                 OrderEvent.action.in_(RESPONSE_ACTIONS)))
    times = [t for t in (ev, o.stage_entered_at, o.designer_assigned_at, o.submitted_at) if t is not None]
    return max(times) if times else (o.created_at or None)


def status(db: Session, o: SalesOrder, user: User) -> dict:
    """What the order page shows and which buttons the user gets."""
    in_design = o.stage in STAGES
    by = db.get(User, o.inactive_by_id) if o.inactive_at and o.inactive_by_id else None
    out = {"inactive": o.inactive_at is not None, "inactive_at": o.inactive_at, "reason": o.inactive_reason,
           "by": by.full_name if by else None, "auto": o.inactive_at is not None and o.inactive_by_id is None,
           "quiet_days": None, "can_mark": False, "can_activate": False, "can_respond": False}
    if in_design and o.inactive_at is None:
        last = last_response(db, o)
        if last:
            out["quiet_days"] = working_days_between(last.astimezone(IST).date(), today())
        out["can_mark"] = can_mark(user, o)
        out["can_respond"] = can_respond(user, o)
    if o.inactive_at is not None:
        out["can_activate"] = can_mark(user, o)
    return out


def _people(o: SalesOrder, actor_id: int | None) -> list[int]:
    return [i for i in {o.designer_id, o.salesperson_id} if i and i != actor_id]


def mark_inactive(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None = None) -> SalesOrder:
    if not can_mark(user, o):
        raise ForbiddenError("Only the Boss, Satish Sir, Lalan Sir or the order's designer can mark it inactive.")
    if o.stage not in STAGES:
        raise ServiceError("Only orders in design can be marked inactive.")
    if o.inactive_at is not None:
        raise ServiceError("This order is already inactive.")
    reason = (reason or "").strip()
    if len(reason) < REASON_MIN:
        raise ServiceError("Write the reason.", field="reason")
    o.inactive_at, o.inactive_by_id, o.inactive_reason = utcnow(), user.id, reason
    base._event(db, o, user, "order.inactive", remarks=reason, ip=ip)
    base._notify(db, _people(o, user.id), type="order.inactive", title=f"Order inactive: {o.order_code}",
                 body=f"{o.customer_name} — {reason} (by {user.full_name})", order=o, actor=user)
    return o


def _wake(db: Session, actor: User, o: SalesOrder, why: str, *, ip: str | None = None, remarks: str | None = None) -> None:
    now = utcnow()
    paused = now - o.inactive_at if o.inactive_at else timedelta(0)
    if o.stage_entered_at is not None and paused > timedelta(0):
        o.stage_entered_at = min(now, o.stage_entered_at + paused)  # the stage clock skips the inactive time
    o.inactive_at = o.inactive_by_id = o.inactive_reason = None
    base._event(db, o, actor, "order.reactivated", remarks=remarks, ip=ip, details={"why": why})
    base._notify(db, _people(o, actor.id), type="order.reactivated", title=f"Order active again: {o.order_code}",
                 body=f"{o.customer_name} — {why}.", order=o, actor=actor)


def mark_active(db: Session, user: User, o: SalesOrder, remarks: str | None = None, *,
                ip: str | None = None) -> SalesOrder:
    if not can_mark(user, o):
        raise ForbiddenError("Only the Boss, Satish Sir, Lalan Sir or the order's designer can make it active again.")
    if o.inactive_at is None:
        raise ServiceError("This order is already active.")
    _wake(db, user, o, f"made active by {user.full_name}", ip=ip, remarks=(remarks or "").strip() or None)
    return o


def client_responded(db: Session, user: User, o: SalesOrder, remarks: str | None = None, *,
                     ip: str | None = None) -> SalesOrder:
    if not can_respond(user, o):
        raise ForbiddenError("Only the order's designer, salesperson or management can record this.")
    if o.stage not in STAGES:
        raise ServiceError("This is only for orders in design.")
    if o.inactive_at is not None:
        raise ServiceError("This order is inactive — make it active again instead.")
    base._event(db, o, user, "order.client_responded", remarks=(remarks or "").strip() or None, ip=ip)
    return o


def on_event(db: Session, o: SalesOrder, actor: User, action: str) -> None:
    """Called for every order event: a proof upload or a payment makes an inactive order active again."""
    if action in WAKE_ACTIONS and getattr(o, "inactive_at", None) is not None:
        _wake(db, actor, o, f"{WAKE_WHY[action]}")


def clear_if_left_design(o: SalesOrder) -> None:
    """Inactive only means something in design; leaving design (forward, backward, cancelled) clears it."""
    if o.inactive_at is not None and o.stage not in STAGES:
        o.inactive_at = o.inactive_by_id = o.inactive_reason = None


_last_run: datetime | None = None


def watch(db: Session, *, force: bool = False) -> int:
    """Every 30 minutes: orders in design with 5 working days without a response become inactive."""
    global _last_run
    now = utcnow()
    if not force and _last_run is not None and now - _last_run < timedelta(minutes=30):
        return 0
    _last_run = now
    from app.services.order_design import _SYSTEM

    for o in db.scalars(select(SalesOrder).where(SalesOrder.inactive_at.is_not(None),
                                                 SalesOrder.stage.not_in(STAGES))).all():
        clear_if_left_design(o)  # moved out of design without an order event
    t = today()
    if t.weekday() == 6:  # nothing changes on a Sunday
        return 0
    rows = db.scalars(select(SalesOrder).where(SalesOrder.stage.in_(STAGES), SalesOrder.inactive_at.is_(None),
                                               SalesOrder.cancelled_at.is_(None))).all()
    n = 0
    for o in rows:
        last = last_response(db, o)
        if last is None or working_days_between(last.astimezone(IST).date(), t) < WORKING_DAYS:
            continue
        o.inactive_at, o.inactive_by_id, o.inactive_reason = now, None, AUTO_REASON
        base._event(db, o, _SYSTEM, "order.inactive", remarks=AUTO_REASON, details={"auto": True})
        base._notify(db, _people(o, None), type="order.inactive", title=f"Order inactive: {o.order_code}",
                     body=f"{o.customer_name} — {AUTO_REASON}", order=o, actor=_SYSTEM)
        n += 1
    return n
