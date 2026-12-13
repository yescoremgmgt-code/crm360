"""The signed-in user's notifications (bell + history) and team announcements."""
from datetime import datetime, timezone

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import selectinload

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip
from app.models import Announcement, Notification, User
from app.models.enums import UserRole
from app.schemas.phase6 import (
    AnnouncementIn,
    AnnouncementOut,
    AnnouncementUpdate,
    NotificationOut,
    NotificationPage,
)
from app.services.activity import log_activity
from app.services.errors import NotFoundError, ServiceError
from app.services.notifications import notify
from app.services.tasks import user_brief

router = APIRouter(tags=["notifications"])

CONVERSATION_TYPES = {"message.new"}


def _link(n: Notification, user: User) -> str | None:
    """Build the link for *this* user's portal (never trust a stored link across roles)."""
    if n.task_id is None:
        return "/admin/announcements" if n.type == "announcement" and user.role == UserRole.ADMIN.value else (
            "/employee/dashboard" if n.type == "announcement" else None
        )
    base = "/admin/tasks" if user.role == UserRole.ADMIN.value else "/employee/tasks"
    suffix = "#conversation" if n.type in CONVERSATION_TYPES else ""
    return f"{base}/{n.task_id}{suffix}"


def _out(n: Notification, user: User, actors: dict[int, User]) -> NotificationOut:
    actor = actors.get(n.actor_id) if n.actor_id else None
    return NotificationOut(
        id=n.id, type=n.type, title=n.title, body=n.body, task_id=n.task_id, link=_link(n, user),
        actor=user_brief(actor) if actor else None, is_read=n.is_read, created_at=n.created_at,
    )


def _unread(db, user_id: int) -> int:
    return db.scalar(
        select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.is_read.is_(False))
    ) or 0


# ----------------------------------------------------------------------------- notifications


@router.get("/notifications", response_model=NotificationPage)
def list_notifications(
    user: CurrentUser,
    db: DbDep,
    unread_only: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
):
    conds = [Notification.user_id == user.id]
    if unread_only:
        conds.append(Notification.is_read.is_(False))
    total = db.scalar(select(func.count(Notification.id)).where(*conds)) or 0
    rows = db.scalars(
        select(Notification).where(*conds)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    ).all()
    actor_ids = {n.actor_id for n in rows if n.actor_id}
    actors = {u.id: u for u in db.scalars(select(User).where(User.id.in_(actor_ids)))} if actor_ids else {}
    return NotificationPage(
        items=[_out(n, user, actors) for n in rows], total=total, unread=_unread(db, user.id),
        page=page, page_size=page_size,
    )


@router.get("/notifications/unread-count")
def unread_count(user: CurrentUser, db: DbDep):
    return {"unread": _unread(db, user.id)}


@router.post("/notifications/{notification_id}/read", status_code=204)
def mark_read(notification_id: int, user: CurrentUser, db: DbDep):
    n = db.get(Notification, notification_id)
    if n is None or n.user_id != user.id:  # other people's notifications look like missing ones
        raise NotFoundError("Notification not found.")
    if not n.is_read:
        n.is_read = True
        n.read_at = datetime.now(timezone.utc)
        db.commit()
    return Response(status_code=204)


@router.post("/notifications/read-all", status_code=204)
def mark_all_read(user: CurrentUser, db: DbDep, task_id: int | None = None):
    stmt = (
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True, read_at=datetime.now(timezone.utc))
    )
    if task_id is not None:
        stmt = stmt.where(Notification.task_id == task_id)
    db.execute(stmt)
    db.commit()
    return Response(status_code=204)


# ----------------------------------------------------------------------------- announcements


def _ann_out(a: Announcement, now: datetime) -> AnnouncementOut:
    active = a.deleted_at is None and a.published_at <= now and (a.expires_at is None or a.expires_at > now)
    return AnnouncementOut(
        id=a.id, title=a.title, body=a.body, is_pinned=a.is_pinned, published_at=a.published_at,
        expires_at=a.expires_at, created_by=user_brief(a.created_by), is_active=active,
    )


@router.get("/announcements", response_model=list[AnnouncementOut])
def list_announcements(user: CurrentUser, db: DbDep, include_expired: bool = False):
    now = datetime.now(timezone.utc)
    conds = [Announcement.deleted_at.is_(None)]
    if not (include_expired and user.role == UserRole.ADMIN.value):
        conds += [Announcement.published_at <= now, or_(Announcement.expires_at.is_(None), Announcement.expires_at > now)]
    rows = db.scalars(
        select(Announcement).where(*conds)
        .options(selectinload(Announcement.created_by))
        .order_by(Announcement.is_pinned.desc(), Announcement.published_at.desc())
        .limit(100)
    ).all()
    return [_ann_out(a, now) for a in rows]


def _check_expiry(expires_at: datetime | None) -> None:
    if expires_at is not None:
        if expires_at.tzinfo is None:
            raise ServiceError("Expiry time must include a time zone.", field="expires_at")
        if expires_at <= datetime.now(timezone.utc):
            raise ServiceError("Expiry must be in the future.", field="expires_at")


@router.post("/announcements", response_model=AnnouncementOut, status_code=201)
def create_announcement(payload: AnnouncementIn, request: Request, admin: AdminUser, db: DbDep):
    _check_expiry(payload.expires_at)
    a = Announcement(
        title=payload.title, body=payload.body, is_pinned=payload.is_pinned,
        expires_at=payload.expires_at, created_by_id=admin.id,
    )
    db.add(a)
    db.flush()
    log_activity(db, actor_id=admin.id, action="announcement.created", entity_type="announcement",
                 entity_id=a.id, details={"title": a.title}, ip_address=client_ip(request))
    if payload.notify_team:
        team = db.scalars(
            select(User.id).where(User.role == UserRole.EMPLOYEE.value, User.is_active.is_(True), User.deleted_at.is_(None))
        ).all()
        notify(db, team, type="announcement", title=f"Announcement: {a.title}", body=a.body[:300], actor_id=admin.id)
    db.commit()
    db.refresh(a)
    return _ann_out(a, datetime.now(timezone.utc))


def _get_ann(db, ann_id: int) -> Announcement:
    a = db.get(Announcement, ann_id)
    if a is None or a.deleted_at is not None:
        raise NotFoundError("Announcement not found.")
    return a


@router.patch("/announcements/{ann_id}", response_model=AnnouncementOut)
def update_announcement(ann_id: int, payload: AnnouncementUpdate, request: Request, admin: AdminUser, db: DbDep):
    a = _get_ann(db, ann_id)
    changes = payload.model_dump(exclude_unset=True)
    if "expires_at" in changes:
        _check_expiry(changes["expires_at"])
    for k, v in changes.items():
        if v is None and k in ("title", "body", "is_pinned"):
            continue
        setattr(a, k, v)
    log_activity(db, actor_id=admin.id, action="announcement.updated", entity_type="announcement",
                 entity_id=a.id, details={"fields": sorted(changes)}, ip_address=client_ip(request))
    db.commit()
    db.refresh(a)
    return _ann_out(a, datetime.now(timezone.utc))


@router.delete("/announcements/{ann_id}", status_code=204)
def delete_announcement(ann_id: int, request: Request, admin: AdminUser, db: DbDep):
    a = _get_ann(db, ann_id)
    a.deleted_at = datetime.now(timezone.utc)
    log_activity(db, actor_id=admin.id, action="announcement.deleted", entity_type="announcement",
                 entity_id=a.id, details={"title": a.title}, ip_address=client_ip(request))
    db.commit()
    return Response(status_code=204)
