"""v2.68: recurring tasks (Boss, 16 Dec 2026).

A task can be "one time" (as before) or repeat: Daily (choose days to skip, e.g. Sunday), Weekly (chosen days),
Monthly (a date), or Every N days; ending Never / after N times / on a date.

Each occurrence is created as a NORMAL task on its day at 07:00 India time (the first one straight away when the
series starts today), assigned to the same people, due that day. It is tracked and completed like any task. The next
one is created even if the previous is still open (that one simply becomes overdue).

Who: everyone may make recurring tasks for themselves only; the Boss, Lallan Sir and Satish Sir (management) for anyone.
The creator, the Boss and management can pause, resume or stop a series (tasks already created stay).
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Task, TaskSeries, User
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import notify

FREQS = ("daily", "weekly", "monthly", "every_n")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
RUN_HOUR = 7  # 07:00 India time


def _now() -> datetime:
    return datetime.now(ZoneInfo(get_settings().timezone))


def _is_manager(user: User) -> bool:
    from app.services.orders import has_role, is_admin

    return is_admin(user) or has_role(user, "management")


# ----------------------------------------------------------------------------- rules


def clean_repeat(r: dict, start: date) -> dict:
    """Check and normalise the repeat settings from the task form."""
    freq = (r.get("freq") or "").strip()
    if freq not in FREQS:
        raise ServiceError("Choose how often the task repeats.", field="repeat")
    out = {"freq": freq, "every_n": None, "weekdays": [], "skip_weekdays": [], "month_day": None,
           "start_date": r.get("start_date") or start, "end_mode": r.get("end_mode") or "never",
           "end_count": None, "end_date": None}
    days = lambda xs: sorted({int(x) for x in (xs or []) if 0 <= int(x) <= 6})  # noqa: E731
    if freq == "daily":
        out["skip_weekdays"] = days(r.get("skip_weekdays"))
        if len(out["skip_weekdays"]) == 7:
            raise ServiceError("A daily task can't skip every day of the week.", field="repeat")
    elif freq == "weekly":
        out["weekdays"] = days(r.get("weekdays"))
        if not out["weekdays"]:
            raise ServiceError("Choose the day(s) of the week the task repeats on.", field="repeat")
    elif freq == "monthly":
        md = int(r.get("month_day") or 0)
        if not 1 <= md <= 31:
            raise ServiceError("Choose the date of the month (1-31).", field="repeat")
        out["month_day"] = md
    else:
        n = int(r.get("every_n") or 0)
        if not 2 <= n <= 365:
            raise ServiceError("'Every N days' needs a number from 2 to 365.", field="repeat")
        out["every_n"] = n
    if out["end_mode"] == "count":
        c = int(r.get("end_count") or 0)
        if not 1 <= c <= 1000:
            raise ServiceError("'After how many times' needs a number from 1 to 1000.", field="repeat")
        out["end_count"] = c
    elif out["end_mode"] == "until":
        if not r.get("end_date"):
            raise ServiceError("Choose the end date.", field="repeat")
        out["end_date"] = r["end_date"]
        if out["end_date"] < out["start_date"]:
            raise ServiceError("The end date is before the start date.", field="repeat")
    elif out["end_mode"] != "never":
        raise ServiceError("Choose when the repeating stops.", field="repeat")
    return out


def occurs_on(s: TaskSeries, d: date) -> bool:
    if d < s.start_date:
        return False
    if s.freq == "daily":
        return d.weekday() not in (s.skip_weekdays or [])
    if s.freq == "weekly":
        return d.weekday() in (s.weekdays or [])
    if s.freq == "monthly":
        last = calendar.monthrange(d.year, d.month)[1]
        return d.day == min(s.month_day or 1, last)  # 31st -> last day in shorter months
    return (d - s.start_date).days % (s.every_n or 1) == 0


def label(s: TaskSeries) -> str:
    if s.freq == "daily":
        base = "Daily" + (f" (not {', '.join(DAYS[i] for i in s.skip_weekdays)})" if s.skip_weekdays else "")
    elif s.freq == "weekly":
        base = "Weekly on " + ", ".join(DAYS[i] for i in s.weekdays)
    elif s.freq == "monthly":
        base = f"Monthly on the {s.month_day}{_suffix(s.month_day or 1)}"
    else:
        base = f"Every {s.every_n} days"
    if s.end_mode == "count":
        base += f" · {s.end_count} times"
    elif s.end_mode == "until" and s.end_date:
        base += f" · until {s.end_date:%d %b %Y}"
    return base


def _suffix(n: int) -> str:
    return "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")


def _ended(s: TaskSeries, d: date) -> bool:
    return (s.end_mode == "count" and s.created_count >= (s.end_count or 0)) or \
        (s.end_mode == "until" and s.end_date is not None and d > s.end_date)


# ----------------------------------------------------------------------------- create


def create_series(db: Session, user: User, data, repeat: dict, *, ip: str | None) -> tuple[TaskSeries, Task | None]:
    """Save the series and, if it is due today, create today's task straight away."""
    ids = list(dict.fromkeys(data.assignee_ids))
    if not _is_manager(user) and ids != [user.id]:
        raise ForbiddenError("You can make a recurring task for yourself only. Ask Lallan Sir, Satish Sir or the "
                             "Boss to set a recurring task for someone else.")
    today = _now().date()
    r = clean_repeat(repeat, data.start_date or data.due_date or today)
    if r["start_date"] < today:
        r["start_date"] = today
    s = TaskSeries(
        title=data.title, description=data.description, department_id=data.department_id,
        priority=data.priority.value if hasattr(data.priority, "value") else data.priority,
        expected_result=data.expected_result, instructions=data.instructions, additional_notes=data.additional_notes,
        assignee_ids=ids, milestones=[m.model_dump(mode="json", exclude={"target_date"}) for m in data.milestones],
        created_by_id=user.id, status="active", created_count=0, **r,
    )
    db.add(s)
    db.flush()
    log_activity(db, actor_id=user.id, action="task.series_created", entity_type="task_series", entity_id=s.id,
                 details={"title": s.title, "repeat": label(s), "assignees": ids}, ip_address=ip)
    first = _run_one(db, s, today, strict=True) if occurs_on(s, today) else None
    return s, first


def _run_one(db: Session, s: TaskSeries, d: date, *, strict: bool = False) -> Task | None:
    """Create the occurrence for day d."""
    from app.schemas.task import MilestoneCreate, TaskCreate
    from app.services import tasks as task_svc

    s.last_run_date = d
    if _ended(s, d):
        s.status = "finished"
        return None
    creator = db.get(User, s.created_by_id)
    if creator is None or not creator.is_active:
        s.status = "paused"
        return None
    try:
        data = TaskCreate(
            title=s.title, description=s.description, assignee_ids=list(s.assignee_ids),
            department_id=s.department_id, priority=s.priority, start_date=d, due_date=d,
            expected_result=s.expected_result, instructions=s.instructions, additional_notes=s.additional_notes,
            milestones=[MilestoneCreate(**m) for m in (s.milestones or [])],
        )
        with db.begin_nested():
            task = task_svc.create_task(db, creator, data, ip=None, allow_any=_is_manager(creator))
    except (ServiceError, ValueError) as e:  # e.g. an assignee left: pause and tell the creator
        if strict:  # while creating: show the problem on the form instead
            raise
        s.status = "paused"
        notify(db, [s.created_by_id], type="task.series_paused",
               title=f"Recurring task paused: {s.title}", body=f"Couldn't create today's task: {e}"[:300])
        return None
    s.created_count += 1
    task.series_id, task.occurrence_no = s.id, s.created_count
    if s.end_mode == "count" and s.created_count >= (s.end_count or 0):
        s.status = "finished"
    elif s.end_mode == "until" and s.end_date and d + timedelta(days=1) > s.end_date:
        s.status = "finished"
    db.flush()
    return task


def run_due(db: Session) -> int:
    """Called every minute: after 07:00 India time, create today's tasks for active series."""
    now = _now()
    if now.hour < RUN_HOUR:
        return 0
    today = now.date()
    made = 0
    for s in db.scalars(select(TaskSeries).where(TaskSeries.status == "active",
                                                 (TaskSeries.last_run_date.is_(None)) | (TaskSeries.last_run_date < today))):
        if _ended(s, today):
            s.status, s.last_run_date = "finished", today
            continue
        if occurs_on(s, today):
            if _run_one(db, s, today) is not None:
                made += 1
        else:
            s.last_run_date = today
    return made


# ----------------------------------------------------------------------------- manage


def get(db: Session, user: User, series_id: int) -> TaskSeries:
    s = db.get(TaskSeries, series_id)
    if s is None or not (_is_manager(user) or s.created_by_id == user.id or user.id in (s.assignee_ids or [])):
        raise NotFoundError("Recurring task not found.")
    return s


def set_status(db: Session, user: User, s: TaskSeries, action: str, *, ip: str | None) -> TaskSeries:
    if not (_is_manager(user) or s.created_by_id == user.id):
        raise ForbiddenError("Only the person who made it, the Boss, Lallan Sir or Satish Sir can change it.")
    if s.status in ("stopped", "finished"):
        raise ServiceError("This recurring task has already ended.")
    if action == "pause":
        s.status = "paused"
    elif action == "resume":
        s.status = "active"
        s.last_run_date = None if s.last_run_date and s.last_run_date < _now().date() else s.last_run_date
    elif action == "stop":
        s.status = "stopped"
        s.stopped_at, s.stopped_by_id = _now(), user.id
    else:
        raise ServiceError("Unknown action.")
    log_activity(db, actor_id=user.id, action=f"task.series_{action}", entity_type="task_series", entity_id=s.id,
                 details={"title": s.title}, ip_address=ip)
    db.flush()
    return s


def out(db: Session, user: User, s: TaskSeries) -> dict:
    done = db.scalar(select(func.count()).select_from(Task).where(Task.series_id == s.id,
                                                                  Task.status == "completed")) or 0
    return {
        "id": s.id, "title": s.title, "label": label(s), "status": s.status, "created_count": s.created_count,
        "done_count": int(done), "end_count": s.end_count, "start_date": s.start_date.isoformat(),
        "assignee_ids": list(s.assignee_ids), "created_by": s.created_by.full_name if s.created_by else None,
        "can_manage": s.status in ("active", "paused") and (_is_manager(user) or s.created_by_id == user.id),
    }


def list_for(db: Session, user: User) -> list[dict]:
    q = select(TaskSeries).order_by(TaskSeries.status, TaskSeries.created_at.desc())
    if not _is_manager(user):
        q = q.where((TaskSeries.created_by_id == user.id) | TaskSeries.assignee_ids.any(user.id))
    return [out(db, user, s) for s in db.scalars(q)]
