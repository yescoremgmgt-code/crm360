from datetime import date
from typing import Literal

from fastapi import APIRouter, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip
from app.models import ActivityLog, User
from app.models.enums import TaskPriority, TaskStatus
from app.schemas.phase3 import CalendarItem
from app.schemas.task import (
    ProgressUpdate,
    SortField,
    StatusChange,
    TaskActivityOut,
    TaskCreate,
    TaskListOut,
    TaskOut,
    TaskUpdate,
    UserBrief,
)
from app.services import tasks as svc

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _fresh(db, user, task_id: int) -> TaskOut:
    db.expire_all()
    return svc.to_out(svc.get_task_for_user(db, user, task_id))


@router.get("", response_model=TaskListOut)
def list_tasks(
    user: CurrentUser,
    db: DbDep,
    q: str | None = Query(default=None, max_length=100),
    status_: list[TaskStatus] | None = Query(default=None, alias="status"),
    priority: list[TaskPriority] | None = Query(default=None),
    assignee_id: int | None = None,
    department_id: int | None = None,
    start_from: date | None = None,
    start_to: date | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    overdue: bool | None = None,
    added_by: str | None = Query(default=None, pattern="^(admin|employee|assigned)$"),
    assigned_by_me: bool = False,
    include_archived: bool = False,
    label_id: int | None = None,
    starred: bool = False,
    view: str | None = Query(default=None, pattern="^(today|overdue|upcoming|in_review|done|cancel_requests)$"),
    sort: SortField = "updated_at",
    order: Literal["asc", "desc"] = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    filters = svc.TaskFilters(
        q=q,
        statuses=[s.value for s in status_] if status_ else None,
        priorities=[p.value for p in priority] if priority else None,
        assignee_id=assignee_id,
        department_id=department_id,
        start_from=start_from,
        start_to=start_to,
        due_from=due_from,
        due_to=due_to,
        overdue=overdue,
        include_archived=include_archived,
        added_by=added_by,
        assigned_by_me=assigned_by_me,
        label_id=label_id,
        starred=starred,
        view=view,
    )
    items, total, on = svc.list_tasks(
        db, user, filters, sort=sort, order=order, page=page, page_size=page_size, pin_starred=True
    )
    from app.services import task_labels

    extra = task_labels.list_extras(db, user, [t.id for t in items])
    return TaskListOut(
        items=[svc.to_out(t, on) for t in items], total=total, page=page, page_size=page_size, **extra
    )


@router.post("", response_model=TaskOut, status_code=status.HTTP_201_CREATED)
def create_task(payload: TaskCreate, request: Request, user: CurrentUser, db: DbDep):
    """The boss creates tasks for anyone; employees for themselves or the people the Boss allowed."""
    if payload.source == "voice":
        from app.api.routes.settings import _voice_enabled
        from app.services.errors import ForbiddenError

        if not _voice_enabled(db):
            raise ForbiddenError("Speak a task is switched off by the Boss. Please type the task instead.")
    task = svc.create_task(db, user, payload, ip=client_ip(request))
    db.commit()
    return _fresh(db, user, task.id)


# ----------------------------------------------------------------------------- v2.68: recurring tasks

class RepeatIn(BaseModel):
    freq: str = Field(max_length=10)
    every_n: int | None = None
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    skip_weekdays: list[int] = Field(default_factory=list, max_length=7)
    month_day: int | None = None
    start_date: date | None = None
    end_mode: str = Field(default="never", max_length=8)
    end_count: int | None = None
    end_date: date | None = None


class RecurringCreate(TaskCreate):
    repeat: RepeatIn


@router.post("/recurring", status_code=status.HTTP_201_CREATED)
def create_recurring(payload: RecurringCreate, request: Request, user: CurrentUser, db: DbDep) -> dict:
    """A repeating task: today's task is made now if it is due today, the rest each day at 07:00."""
    from app.services import task_series

    series, first = task_series.create_series(db, user, payload, payload.repeat.model_dump(), ip=client_ip(request))
    db.commit()
    return {"series": task_series.out(db, user, series), "task_id": first.id if first else None}


@router.get("/recurring")
def list_recurring(user: CurrentUser, db: DbDep) -> list[dict]:
    from app.services import task_series

    return task_series.list_for(db, user)


@router.post("/recurring/{series_id}/{action}")
def recurring_action(series_id: int, action: str, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import task_series

    s = task_series.get(db, user, series_id)
    task_series.set_status(db, user, s, action, ip=client_ip(request))
    db.commit()
    return task_series.out(db, user, s)


@router.get("/view-counts")
def view_counts(user: CurrentUser, db: DbDep, assigned_by_me: bool = False) -> dict:
    """v2.75: counts for the Today / Overdue / Upcoming / In review / Cancel requests tabs."""
    return svc.view_counts(db, user, assigned_by_me=assigned_by_me)


@router.get("/team-today")
def team_today(user: CurrentUser, db: DbDep) -> list[dict]:
    """v2.75: the Boss, Lallan Sir and Satish Sir - each person's tasks for today."""
    return svc.team_today(db, user)


@router.get("/calendar", response_model=list[CalendarItem])
def calendar(
    user: CurrentUser,
    db: DbDep,
    start: date,
    end: date,
    assignee_id: int | None = None,
):
    """Tasks due between start and end (inclusive), for the calendar view."""
    if end < start or (end - start).days > 62:
        from app.services.errors import ServiceError

        raise ServiceError("Choose a date range of at most two months.")
    filters = svc.TaskFilters(due_from=start, due_to=end, assignee_id=assignee_id)
    items, _, on = svc.list_tasks(db, user, filters, sort="due_date", order="asc", page=1, page_size=1000)
    return [
        CalendarItem(
            id=t.id,
            task_code=t.task_code,
            title=t.title,
            status=t.status,
            priority=t.priority,
            start_date=t.start_date,
            due_date=t.due_date,
            is_overdue=svc.is_overdue(t, on),
            assignees=[a.user.full_name for a in t.assignees if a.removed_at is None],
        )
        for t in items
    ]


@router.get("/assignable", response_model=list[UserBrief])
def assignable(user: CurrentUser, db: DbDep):
    """People the current user may assign tasks to (besides themselves). Empty = own tasks only."""
    from app.services.task_assign import assignable_users

    return [svc.user_brief(u) for u in assignable_users(db, user)]


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: int, user: CurrentUser, db: DbDep):
    return svc.to_out(svc.get_task_for_user(db, user, task_id))


@router.patch("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, payload: TaskUpdate, request: Request, user: CurrentUser, db: DbDep):
    """The boss edits any task; an employee edits only tasks they added, until submitted."""
    task = svc.get_task_for_user(db, user, task_id)
    svc.update_task(db, user, task, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return _fresh(db, user, task_id)


@router.post("/{task_id}/status", response_model=TaskOut)
def change_status(task_id: int, payload: StatusChange, request: Request, user: CurrentUser, db: DbDep):
    task = svc.get_task_for_user(db, user, task_id)
    svc.change_status(db, user, task, payload.status, payload.note, ip=client_ip(request))
    db.commit()
    return _fresh(db, user, task_id)


class CancelRequestIn(BaseModel):  # v2.75
    reason: str = Field(min_length=5, max_length=1000)


class CancelDecisionIn(BaseModel):
    approve: bool
    reply: str | None = Field(default=None, max_length=1000)


@router.post("/{task_id}/cancel-request", response_model=TaskOut)
def cancel_request(task_id: int, payload: CancelRequestIn, request: Request, user: CurrentUser, db: DbDep):
    task = svc.get_task_for_user(db, user, task_id)
    svc.request_cancel(db, user, task, payload.reason, ip=client_ip(request))
    db.commit()
    return _fresh(db, user, task_id)


@router.post("/{task_id}/cancel-decision", response_model=TaskOut)
def cancel_decision(task_id: int, payload: CancelDecisionIn, request: Request, user: CurrentUser, db: DbDep):
    task = svc.get_task_for_user(db, user, task_id)
    svc.decide_cancel(db, user, task, payload.approve, payload.reply, ip=client_ip(request))
    db.commit()
    return _fresh(db, user, task_id)


@router.post("/{task_id}/progress", response_model=TaskOut)
def update_progress(
    task_id: int, payload: ProgressUpdate, request: Request, user: CurrentUser, db: DbDep
):
    task = svc.get_task_for_user(db, user, task_id)
    svc.set_progress(db, user, task, payload.progress, payload.note, ip=client_ip(request))
    db.commit()
    return _fresh(db, user, task_id)


@router.post("/{task_id}/progress/auto", response_model=TaskOut)
def use_milestone_progress(task_id: int, request: Request, admin: AdminUser, db: DbDep):
    task = svc.get_task_for_user(db, admin, task_id)
    svc.use_milestone_progress(db, admin, task, ip=client_ip(request))
    db.commit()
    return _fresh(db, admin, task_id)


@router.post("/{task_id}/archive", response_model=TaskOut)
def archive_task(task_id: int, request: Request, admin: AdminUser, db: DbDep):
    task = svc.get_task_for_user(db, admin, task_id)
    svc.set_archived(db, admin, task, True, ip=client_ip(request))
    db.commit()
    return _fresh(db, admin, task_id)


@router.post("/{task_id}/restore", response_model=TaskOut)
def restore_task(task_id: int, request: Request, admin: AdminUser, db: DbDep):
    task = svc.get_task_for_user(db, admin, task_id)
    svc.set_archived(db, admin, task, False, ip=client_ip(request))
    db.commit()
    return _fresh(db, admin, task_id)


@router.get("/{task_id}/activity", response_model=list[TaskActivityOut])
def task_activity(task_id: int, user: CurrentUser, db: DbDep):
    svc.get_task_for_user(db, user, task_id)  # access check
    rows = db.execute(
        select(ActivityLog, User)
        .outerjoin(User, User.id == ActivityLog.actor_id)
        .where(ActivityLog.task_id == task_id)
        .order_by(ActivityLog.created_at, ActivityLog.id)
    ).all()
    return [
        TaskActivityOut(
            id=log.id,
            action=log.action,
            details=log.details,
            created_at=log.created_at,
            actor=svc.user_brief(actor) if actor else None,
        )
        for log, actor in rows
    ]
