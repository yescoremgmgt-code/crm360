"""v2.72 (Boss, 17 Dec 2026): Windows desktop alerts.

A small Windows program (deploy/windows/CRM360-Alerts.ps1) shows an always-on-top box in the bottom-right
corner of the screen:
  - Designers: every order waiting for its first call, with a live countdown (office hours only, 30 minutes).
    It stays until the call is logged (any result: Connected / Not connected / Call back).
  - Lallan Sir (Management) and the Boss: every order whose call deadline was MISSED, until the designer logs
    the call. Viewing it does not clear it.
Each PC is linked once with a code made in the CRM (My Profile -> Desktop alerts). Only a hash of the code is
stored; a link can be removed at any time.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import DesktopDevice, SalesOrder, User
from app.services import orders as base
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

IST = ZoneInfo("Asia/Kolkata")
MAX_DEVICES = 5


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------------------- linking PCs

def devices(db: Session, user: User) -> list[dict]:
    rows = db.scalars(select(DesktopDevice).where(DesktopDevice.user_id == user.id, DesktopDevice.revoked_at.is_(None))
                      .order_by(DesktopDevice.created_at.desc()))
    return [{"id": d.id, "name": d.name, "created_at": d.created_at.isoformat(),
             "last_seen_at": d.last_seen_at.isoformat() if d.last_seen_at else None} for d in rows]


def link(db: Session, user: User, name: str, *, ip: str | None) -> dict:
    name = (name or "").strip()[:80] or "My PC"
    active = db.scalars(select(DesktopDevice).where(DesktopDevice.user_id == user.id,
                                                    DesktopDevice.revoked_at.is_(None))).all()
    if len(active) >= MAX_DEVICES:
        raise ServiceError(f"You already have {MAX_DEVICES} PCs linked. Remove one first.")
    token = "ct360d_" + secrets.token_urlsafe(32)
    d = DesktopDevice(user_id=user.id, name=name, token_hash=_hash(token))
    db.add(d)
    db.flush()
    log_activity(db, actor_id=user.id, action="desktop.linked", entity_type="user", entity_id=user.id,
                 details={"pc": name}, ip_address=ip)
    return {"id": d.id, "name": name, "code": token}


def unlink(db: Session, user: User, device_id: int, *, ip: str | None) -> None:
    d = db.get(DesktopDevice, device_id)
    if d is None or d.user_id != user.id or d.revoked_at is not None:
        raise NotFoundError("PC not found.")
    d.revoked_at = _now()
    log_activity(db, actor_id=user.id, action="desktop.unlinked", entity_type="user", entity_id=user.id,
                 details={"pc": d.name}, ip_address=ip)


def auth(db: Session, token: str | None) -> User:
    if not token or not token.startswith("ct360d_"):
        raise ForbiddenError("This PC isn't linked. Link it again from the CRM (My Profile -> Desktop alerts).")
    d = db.scalar(select(DesktopDevice).where(DesktopDevice.token_hash == _hash(token), DesktopDevice.revoked_at.is_(None)))
    if d is None or d.user is None or not d.user.is_active or d.user.deleted_at is not None:
        raise ForbiddenError("This PC's link was removed. Link it again from the CRM (My Profile -> Desktop alerts).")
    now = _now()
    if d.last_seen_at is None or now - d.last_seen_at > timedelta(minutes=2):
        d.last_seen_at = now
    return d.user


# ----------------------------------------------------------------------------- alerts

def office_open(at: datetime | None = None) -> bool:
    t = (at or _now()).astimezone(IST)
    return 10 * 60 <= t.hour * 60 + t.minute < 19 * 60


def office_seconds(a: datetime, b: datetime) -> int:
    """Office-hours seconds from a to b (negative when b is before a)."""
    if b < a:
        return -office_seconds(b, a)
    total = 0
    t = a.astimezone(IST)
    end = b.astimezone(IST)
    for _ in range(30):
        if t >= end:
            break
        open_ = t.replace(hour=10, minute=0, second=0, microsecond=0)
        close = t.replace(hour=19, minute=0, second=0, microsecond=0)
        if t < open_:
            t = open_
        if t >= close:
            t = (t + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
            continue
        stop = min(close, end)
        if stop > t:
            total += int((stop - t).total_seconds())
        t = (t + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    return total


def _waiting_call():
    return select(SalesOrder).where(SalesOrder.stage == "design", SalesOrder.first_call_at.is_(None),
                                    SalesOrder.call_due_at.is_not(None), SalesOrder.inactive_at.is_(None),
                                    SalesOrder.designer_id.is_not(None))


def alerts(db: Session, user: User) -> dict:
    now = _now()
    out_calls, out_esc = [], []
    for o in db.scalars(_waiting_call().where(SalesOrder.designer_id == user.id).order_by(SalesOrder.call_due_at)):
        left = office_seconds(now, o.call_due_at) if o.call_due_at > now else -int((now - o.call_due_at).total_seconds())
        out_calls.append({"order_id": o.id, "order_code": o.order_code, "customer": o.customer_name,
                          "company": o.customer_company, "phone": o.customer_phone,
                          "due_at": o.call_due_at.isoformat(), "seconds_left": left,
                          "link": f"/{'admin' if base.is_admin(user) else 'employee'}/orders/{o.id}"})
    if base.is_admin(user) or base.has_role(user, "management"):
        q = _waiting_call().where(SalesOrder.call_missed_at.is_not(None)).order_by(SalesOrder.call_due_at)
        area = "admin" if base.is_admin(user) else "employee"
        for o in db.scalars(q):
            d = o.designer
            out_esc.append({"order_id": o.id, "order_code": o.order_code, "customer": o.customer_name,
                            "phone": o.customer_phone, "designer": d.full_name if d else "-",
                            "designer_phone": d.phone if d else None,
                            "late_minutes": max(1, int((now - o.call_due_at).total_seconds() // 60)),
                            "link": f"/{area}/orders/{o.id}"})
    from app.services import order_production as prod

    approvals = [{k: a[k] for k in ("order_id", "order_code", "customer", "designer", "waiting_minutes", "link")}
                 | {"images": len(a["images"])} for a in prod.final_copies_waiting(db, user)]  # v2.94: Lallan Sir
    return {"name": user.full_name, "server_time": now.isoformat(), "office_open": office_open(now),
            "calls": out_calls, "escalations": out_esc, "approvals": approvals}


def log_call(db: Session, user: User, order_id: int, outcome: str, remarks: str, *, ip: str | None) -> None:
    from app.services import order_design as design

    if outcome not in ("connected", "not_connected"):
        raise ServiceError("From the desktop box you can log Connected or Not connected. For a call-back, open the order.")
    o = db.get(SalesOrder, order_id)
    if o is None or o.designer_id != user.id:
        raise NotFoundError("Order not found.")
    design.log_call(db, user, o, outcome=outcome, remarks=(remarks or "").strip() or None, called_at=None,
                    callback_at=None, ip=ip)
