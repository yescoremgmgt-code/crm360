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
APP_PREFIX = "App · "  # v2.103: devices linked by the CRM 360 Windows app (CRM360.exe) are named "App · <PC name>"
APP_ON = timedelta(minutes=3)  # the app checks every 15 s; last_seen is saved at most every 2 minutes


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
    # v2.103: the Windows app links itself again whenever needed — replace this PC's old link instead of adding one
    for d in [d for d in active if d.name == name or (name.startswith(APP_PREFIX) and not d.name.startswith(APP_PREFIX))]:
        d.revoked_at = _now()
    active = [d for d in active if d.revoked_at is None]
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


# v2.116 (Boss, 1 Jan 2027): when a payment is uploaded, a big pop-up on the Boss's and Satish Sir's PC to verify it.
PAYMENT_ALERT_USERNAMES = {"satish"}
PAYMENT_ALERT_HOURS = 48  # older unchecked payments stay in the CRM's "to check" list, without a pop-up
PAYMENT_ALERT_MAX = 6  # at most this many pop-ups at once (one per order, newest first)


def gets_payment_alerts(user: User) -> bool:
    return base.is_admin(user) or (user.username or "").lower() in PAYMENT_ALERT_USERNAMES


def payments_to_verify(db: Session, user: User, now: datetime | None = None) -> list[dict]:
    """One pop-up per order with payments waiting for a check (not already confirmed by the bank statement), added in
    the last 48 hours by someone else. It closes by itself once they are verified or rejected."""
    if not gets_payment_alerts(user):
        return []
    from app.models import OrderPayment
    from app.services import order_payments as pay

    now = now or _now()
    rows = db.scalars(select(OrderPayment).where(OrderPayment.status == "pending", OrderPayment.bank_line_id.is_(None),
                                                 OrderPayment.added_at >= now - timedelta(hours=PAYMENT_ALERT_HOURS))
                      .order_by(OrderPayment.added_at.desc()).limit(200)).all()
    by: dict[int, list] = {}
    for p in rows:
        if p.added_by_id == user.id:
            continue
        by.setdefault(p.order_id, []).append(p)
    if not by:
        return []
    orders = {o.id: o for o in db.scalars(select(SalesOrder).where(SalesOrder.id.in_(list(by))))}
    area = "admin" if base.is_admin(user) else "employee"
    out = []
    for oid, ps in by.items():
        o = orders.get(oid)
        if o is None or o.stage == "cancelled":
            continue
        total = sum((p.amount for p in ps), 0)
        first = min(p.added_at for p in ps)
        who = sorted({p.added_by.full_name for p in ps if p.added_by})
        modes = sorted({pay.MODES.get(p.mode, p.mode) for p in ps})
        out.append({"order_id": o.id, "order_code": o.order_code, "customer": o.customer_name,
                    "amount": f"₹{total:,.2f}".replace(".00", ""), "count": len(ps), "modes": ", ".join(modes),
                    "added_by": ", ".join(who) or "-", "manual": any(getattr(p, "manual", False) for p in ps),
                    "waiting_minutes": max(0, int((now - first).total_seconds() // 60)),
                    "link": f"/{area}/orders/{o.id}", "_last": max(p.added_at for p in ps)})
    out.sort(key=lambda r: r["_last"], reverse=True)
    for r in out:
        r.pop("_last", None)
    return out[:PAYMENT_ALERT_MAX]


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
            "calls": out_calls, "escalations": out_esc, "approvals": approvals,
            "payments": payments_to_verify(db, user, now),  # v2.116: Boss and Satish Sir
            # v2.103: the Windows app — only the Boss, Satish Sir and Lallan Sir may quit it
            "can_quit": base.is_admin(user) or base.has_role(user, "management"),
            "app_version": app_version()}


# ----------------------------------------------------------------------------- v2.103: the Windows app (CRM360.exe)

def app_dir():
    from pathlib import Path

    return Path(__file__).resolve().parents[3] / "desktop-build"


def app_version() -> str | None:
    try:
        return (app_dir() / "version.txt").read_text().strip() or None
    except OSError:
        return None


def ensure_app_built() -> bool:
    """On the VPS (Linux): if desktop-build/CRM360.exe is missing or older than desktop-app/VERSION, start
    deploy/vps/build-desktop-app.sh in the background (one at a time). Never blocks or fails the CRM."""
    import os
    import subprocess
    import sys

    try:
        if not sys.platform.startswith("linux"):
            return False
        root = app_dir().parent
        script = root / "deploy" / "vps" / "build-desktop-app.sh"
        want = (root / "desktop-app" / "VERSION").read_text().strip()
        if not script.is_file() or not want:
            return False
        if (app_dir() / "CRM360.exe").is_file() and app_version() == want:
            return False
        lock = root / "logs" / "desktop-build.lock"
        lock.parent.mkdir(parents=True, exist_ok=True)
        if lock.exists() and (datetime.now().timestamp() - lock.stat().st_mtime) < 30 * 60:
            return False  # a build is running (or ran in the last 30 minutes)
        lock.write_text(str(os.getpid()))
        log = open(root / "logs" / "desktop-build.log", "ab")  # noqa: SIM115 — handed to the child
        subprocess.Popen(["bash", "-c", f'bash "{script}"; rm -f "{lock}"'], cwd=str(root), stdout=log,
                         stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        return True
    except Exception:  # noqa: BLE001
        return False


def app_seen(db: Session, user_ids: list[int]) -> dict[int, datetime]:
    """Last time each person's Windows app checked in (any PC)."""
    from sqlalchemy import func

    if not user_ids:
        return {}
    rows = db.execute(select(DesktopDevice.user_id, func.max(DesktopDevice.last_seen_at))
                      .where(DesktopDevice.user_id.in_(user_ids), DesktopDevice.revoked_at.is_(None),
                             DesktopDevice.name.like(APP_PREFIX + "%"))
                      .group_by(DesktopDevice.user_id)).all()
    return {u: t for u, t in rows if t is not None}


_OFF_TOLD: dict[int, datetime] = {}


def watch_app_off(db: Session) -> int:
    """Every minute in office hours: a designer present today whose app has been off for 5+ minutes → tell the
    Boss and management once (again only after the app has come back and gone off again)."""
    from app.services.designer_assign import designers, present_ids
    from app.services.notifications import notify

    now = _now()
    if not office_open(now):
        return 0
    here = present_ids(db)
    people = [u for u in designers(db) if u.id in here]
    seen = app_seen(db, [u.id for u in people])
    told = 0
    boss = [u.id for u in db.scalars(select(User).where(User.is_active.is_(True)))
            if base.is_admin(u) or base.has_role(u, "management")]
    for u in people:
        t = seen.get(u.id)
        if t is None:  # never used the app — nothing to compare
            continue
        if now - t < timedelta(minutes=5):
            _OFF_TOLD.pop(u.id, None)
            continue
        if _OFF_TOLD.get(u.id) == t:
            continue
        _OFF_TOLD[u.id] = t
        notify(db, boss, type="desktop.app_off", title=f"{u.full_name}'s CRM app is off",
               body=f"Not running since {t.astimezone(IST):%I:%M %p}. New-order pop-ups won't reach them.",
               link="/admin/boards/designers")
        told += 1
    return told


def log_call(db: Session, user: User, order_id: int, outcome: str, remarks: str, *, ip: str | None) -> None:
    from app.services import order_design as design

    if outcome not in ("connected", "not_connected"):
        raise ServiceError("From the desktop box you can log Connected or Not connected. For a call-back, open the order.")
    o = db.get(SalesOrder, order_id)
    if o is None or o.designer_id != user.id:
        raise NotFoundError("Order not found.")
    design.log_call(db, user, o, outcome=outcome, remarks=(remarks or "").strip() or None, called_at=None,
                    callback_at=None, ip=ip)
