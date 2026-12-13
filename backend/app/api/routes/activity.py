"""Global activity / audit log — admin only. Read-only by design."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query
from sqlalchemy import func, select
from sqlalchemy.orm import aliased

from app.api.deps import AdminUser, DbDep
from app.models import ActivityLog, Task, User
from app.schemas.phase3 import ActivityFeedItem, ActivityFeedOut, TaskRef
from app.core.config import get_settings
from app.services.tasks import user_brief

router = APIRouter(prefix="/activity", tags=["activity log"])

CATEGORIES = {
    "tasks": "task.",
    "milestones": "milestone.",
    "attachments": "attachment.",
    "messages": "message.",
    "announcements": "announcement.",
    "logins": "auth.",
    "accounts": "user.",
}


@router.get("", response_model=ActivityFeedOut)
def activity_feed(
    _: AdminUser,
    db: DbDep,
    actor_id: int | None = None,
    task_id: int | None = None,
    category: str | None = Query(default=None, pattern="^(tasks|milestones|attachments|messages|announcements|logins|accounts)$"),
    date_from: date | None = None,
    date_to: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
):
    conds = []
    if actor_id:
        conds.append(ActivityLog.actor_id == actor_id)
    if task_id:
        conds.append(ActivityLog.task_id == task_id)
    if category:
        conds.append(ActivityLog.action.startswith(CATEGORIES[category]))
    tz = ZoneInfo(get_settings().timezone)  # dates are company-local days (IST)
    if date_from:
        conds.append(ActivityLog.created_at >= datetime.combine(date_from, time.min, tzinfo=tz))
    if date_to:
        conds.append(ActivityLog.created_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz))

    total = db.scalar(select(func.count(ActivityLog.id)).where(*conds)) or 0
    actor = aliased(User)
    rows = db.execute(
        select(ActivityLog, actor, Task)
        .outerjoin(actor, actor.id == ActivityLog.actor_id)
        .outerjoin(Task, Task.id == ActivityLog.task_id)
        .where(*conds)
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return ActivityFeedOut(
        items=[
            ActivityFeedItem(
                id=log.id,
                action=log.action,
                entity_type=log.entity_type,
                entity_id=log.entity_id,
                details=log.details,
                created_at=log.created_at,
                ip_address=log.ip_address,
                actor=user_brief(a) if a else None,
                task=TaskRef(id=t.id, task_code=t.task_code, title=t.title) if t else None,
            )
            for log, a, t in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )
