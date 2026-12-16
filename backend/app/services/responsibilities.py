"""v2.68: each employee's Roles & responsibilities (Boss, 16 Dec 2026).

Written by the Boss, Lallan Sir or Satish Sir (management) on the employee's page. The employee reads it on their
dashboard and must tick "I have read and understood" the first time and after every change. Every version is kept.
Text format: one point per line; a line starting with "#" is a heading (e.g. "# Daily").
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import User, UserResponsibility
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import notify

MAX_LEN = 20_000


def can_edit(user: User) -> bool:
    from app.services.orders import has_role, is_admin

    return is_admin(user) or has_role(user, "management")


def _current(db: Session, uid: int) -> UserResponsibility | None:
    return db.scalar(select(UserResponsibility).where(UserResponsibility.user_id == uid)
                     .order_by(UserResponsibility.id.desc()).limit(1))


def _v(r: UserResponsibility) -> dict:
    return {"id": r.id, "body": r.body, "updated_at": r.created_at.isoformat(),
            "updated_by": r.updated_by.full_name if r.updated_by else None,
            "ack_at": r.ack_at.isoformat() if r.ack_at else None}


def get_for(db: Session, viewer: User, uid: int, *, history: bool = False) -> dict:
    if viewer.id != uid and not can_edit(viewer):
        raise ForbiddenError("You can only see your own roles & responsibilities.")
    person = db.get(User, uid)
    if person is None:
        raise NotFoundError("Employee not found.")
    cur = _current(db, uid)
    out = {"user_id": uid, "name": person.full_name, "current": _v(cur) if cur else None,
           "can_edit": can_edit(viewer), "needs_ack": bool(cur and not cur.ack_at and viewer.id == uid)}
    if history and can_edit(viewer):
        rows = db.scalars(select(UserResponsibility).where(UserResponsibility.user_id == uid)
                          .order_by(UserResponsibility.id.desc()).limit(30))
        out["history"] = [_v(r) for r in rows]
    return out


def save(db: Session, editor: User, uid: int, body: str, *, ip: str | None) -> dict:
    if not can_edit(editor):
        raise ForbiddenError("Only the Boss, Lallan Sir and Satish Sir can set roles & responsibilities.")
    person = db.get(User, uid)
    if person is None:
        raise NotFoundError("Employee not found.")
    body = "\n".join(line.rstrip() for line in (body or "").strip().splitlines())
    if len(body) < 5:
        raise ServiceError("Write the roles & responsibilities (at least one point).", field="body")
    if len(body) > MAX_LEN:
        raise ServiceError("That is too long.", field="body")
    cur = _current(db, uid)
    if cur and cur.body == body:
        return get_for(db, editor, uid, history=True)
    db.add(UserResponsibility(user_id=uid, body=body, updated_by_id=editor.id))
    log_activity(db, actor_id=editor.id, action="user.responsibilities_updated", entity_type="user", entity_id=uid,
                 details={"name": person.full_name, "lines": body.count("\n") + 1}, ip_address=ip)
    notify(db, [uid], type="user.responsibilities", title="Your roles & responsibilities were updated",
           body=f"By {editor.full_name}. Please read them on your dashboard and confirm.",
           actor_id=editor.id, link="/employee/dashboard")
    db.flush()
    return get_for(db, editor, uid, history=True)


def acknowledge(db: Session, user: User, *, ip: str | None) -> dict:
    cur = _current(db, user.id)
    if cur is None:
        raise ServiceError("Nothing to confirm yet.")
    if not cur.ack_at:
        cur.ack_at = datetime.now(timezone.utc)
        log_activity(db, actor_id=user.id, action="user.responsibilities_read", entity_type="user", entity_id=user.id,
                     details={"version": cur.id}, ip_address=ip)
        db.flush()
    return get_for(db, user, user.id)


def people(db: Session, viewer: User) -> list[dict]:
    """Everyone active, with the state of their roles & responsibilities (for the editors' list)."""
    if not can_edit(viewer):
        raise ForbiddenError("Only the Boss, Lallan Sir and Satish Sir can set roles & responsibilities.")
    latest: dict[int, UserResponsibility] = {}
    for r in db.scalars(select(UserResponsibility).order_by(UserResponsibility.user_id, UserResponsibility.id.desc())):
        latest.setdefault(r.user_id, r)
    out = []
    for u in db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name)):
        r = latest.get(u.id)
        out.append({"id": u.id, "name": u.full_name, "designation": getattr(u, "designation", None),
                    "role": u.role, "set": r is not None,
                    "updated_at": r.created_at.isoformat() if r else None,
                    "acknowledged": bool(r and r.ack_at)})
    return out
