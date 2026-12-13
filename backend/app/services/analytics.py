"""Command Center and Reports & Analytics — every number comes from the database.

Definitions used in all reports (shown in the UI too):
  * Assigned in period   : tasks created between start and end (inclusive, IST days).
  * Completed in period  : tasks whose official completion date falls in the period.
  * On time              : completed on or before the due date (or no due date set).
  * Completion time      : days from the start date (or creation, if no start date)
                           to the completion date.
  * Overdue (now)        : open tasks whose due date has passed — a current snapshot.
  * Workload (now)       : open tasks (not completed / cancelled) — a current snapshot.
"""
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import mean
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import Department, Task, TaskAssignee, TaskResult, User
from app.models.enums import UserRole
from app.services.errors import ServiceError
from app.services.tasks import DONE_STATUSES, PENDING_STATUSES, compute_progress, is_overdue, today, user_brief, utcnow

STALE_DAYS = 3
HIGH_WORKLOAD_OPEN = 8
HIGH_WORKLOAD_OVERDUE = 3
MAX_RANGE_DAYS = 366
PRIORITIES = ("critical", "high", "medium", "low")


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def local_date(dt: datetime | None) -> date | None:
    return dt.astimezone(_tz()).date() if dt else None


def _people(t: Task) -> list[User]:
    return [a.user for a in t.assignees if a.removed_at is None]


def _brief(t: Task, on: date) -> dict:
    progress, _, _ = compute_progress(t)
    return {
        "id": t.id,
        "task_code": t.task_code,
        "title": t.title,
        "status": t.status,
        "priority": t.priority,
        "due_date": t.due_date,
        "is_overdue": is_overdue(t, on),
        "days_overdue": (on - t.due_date).days if is_overdue(t, on) else 0,
        "progress": progress,
        "assignees": [u.full_name for u in _people(t)],
        "updated_at": t.updated_at,
        "completed_at": t.completed_at,
    }


def _load_tasks(db: Session) -> list[Task]:
    return list(
        db.scalars(
            select(Task)
            .where(Task.archived_at.is_(None))
            .options(
                selectinload(Task.assignees).selectinload(TaskAssignee.user),
                selectinload(Task.milestones),
                selectinload(Task.department),
            )
        )
    )


def _employees(db: Session) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(User.role == UserRole.EMPLOYEE.value, User.deleted_at.is_(None))
            .order_by(User.id)
        )
    )


# ----------------------------------------------------------------------------- command center


def command_center(db: Session) -> dict:
    on = today()
    now = utcnow()
    tasks = _load_tasks(db)
    open_tasks = [t for t in tasks if t.status not in DONE_STATUSES]

    workloads = []
    for u in _employees(db):
        mine = [t for t in open_tasks if u.id in {p.id for p in _people(t)}]
        overdue = sum(1 for t in mine if is_overdue(t, on))
        row = {
            "user": user_brief(u),
            "is_active": u.is_active,
            "open": len(mine),
            "in_progress": sum(1 for t in mine if t.status == "in_progress"),
            "pending": sum(1 for t in mine if t.status in PENDING_STATUSES),
            "under_review": sum(1 for t in mine if t.status == "under_review"),
            "overdue": overdue,
            "due_7_days": sum(1 for t in mine if t.due_date and on <= t.due_date <= on + timedelta(days=6)),
            "urgent": sum(1 for t in mine if t.priority in ("critical", "high")),
            "last_activity_at": u.last_activity_at,
        }
        row["high_workload"] = row["open"] >= HIGH_WORKLOAD_OPEN or overdue >= HIGH_WORKLOAD_OVERDUE
        workloads.append(row)

    stale_before = now - timedelta(days=STALE_DAYS)
    stale = sorted(
        (t for t in open_tasks if t.status != "under_review" and t.updated_at < stale_before),
        key=lambda t: t.updated_at,
    )
    by_due = lambda t: (t.due_date or date.max, t.id)  # noqa: E731
    week_ago = now - timedelta(days=7)

    from app.services.approvals import pending_list
    from app.services.conversations import conversations

    admin = db.scalar(select(User).where(User.role == UserRole.ADMIN.value).limit(1))
    awaiting = conversations(db, admin, awaiting_only=True) if admin else []

    return {
        "today": on,
        "stale_days": STALE_DAYS,
        "workloads": workloads,
        "high_workload": [w for w in workloads if w["high_workload"]],
        "overdue": [_brief(t, on) for t in sorted((t for t in open_tasks if is_overdue(t, on)), key=by_due)][:50],
        "due_today": [_brief(t, on) for t in sorted((t for t in open_tasks if t.due_date == on), key=by_due)],
        "due_7_days": [
            _brief(t, on)
            for t in sorted((t for t in open_tasks if t.due_date and on < t.due_date <= on + timedelta(days=6)), key=by_due)
        ],
        "stale": [_brief(t, on) for t in stale][:50],
        "waiting_approval": [p.model_dump() for p in pending_list(db)],
        "awaiting_reply": [
            c.model_dump() for c in awaiting if c.status not in DONE_STATUSES
        ][:50],
        "recently_completed": [
            _brief(t, on)
            for t in sorted(
                (t for t in tasks if t.status == "completed" and t.completed_at and t.completed_at >= week_ago),
                key=lambda t: t.completed_at,
                reverse=True,
            )
        ][:20],
    }


# ----------------------------------------------------------------------------- reports


@dataclass
class ReportFilters:
    start: date
    end: date
    employee_id: int | None = None
    department_id: int | None = None

    def validate(self) -> None:
        if self.end < self.start:
            raise ServiceError("The end date is before the start date.")
        if (self.end - self.start).days > MAX_RANGE_DAYS:
            raise ServiceError("Choose a range of at most one year.")


def _completion_days(t: Task) -> float | None:
    done = local_date(t.completed_at)
    if not done:
        return None
    begin = t.start_date or local_date(t.created_at)
    return max(0, (done - begin).days)


def _on_time(t: Task) -> bool | None:
    done = local_date(t.completed_at)
    if not done:
        return None
    return t.due_date is None or done <= t.due_date


def _stats(assigned: list[Task], completed: list[Task], open_now: list[Task], on: date) -> dict:
    times = [d for d in (_completion_days(t) for t in completed) if d is not None]
    on_time = [x for x in (_on_time(t) for t in completed) if x is not None]
    return {
        "assigned": len(assigned),
        "completed": len(completed),
        "on_time": sum(on_time),
        "on_time_percent": round(100 * sum(on_time) / len(on_time)) if on_time else None,
        "avg_completion_days": round(mean(times), 1) if times else None,
        "open_now": len(open_now),
        "overdue_now": sum(1 for t in open_now if is_overdue(t, on)),
    }


def report(db: Session, f: ReportFilters) -> dict:
    f.validate()
    on = today()
    tasks = _load_tasks(db)

    def keep(t: Task) -> bool:
        if f.department_id and t.department_id != f.department_id:
            return False
        if f.employee_id and f.employee_id not in {p.id for p in _people(t)}:
            return False
        return True

    tasks = [t for t in tasks if keep(t)]
    in_range = lambda d: d is not None and f.start <= d <= f.end  # noqa: E731
    assigned = [t for t in tasks if in_range(local_date(t.created_at))]
    completed = [t for t in tasks if t.status == "completed" and in_range(local_date(t.completed_at))]
    open_now = [t for t in tasks if t.status not in DONE_STATUSES]

    # 1 + 7. Employee-wise performance and average completion time
    employees = _employees(db)
    if f.employee_id:
        employees = [u for u in employees if u.id == f.employee_id]
    has = lambda t, uid: uid in {p.id for p in _people(t)}  # noqa: E731
    employee_rows = [
        {
            "user_id": u.id,
            "name": u.full_name,
            "designation": u.designation,
            **_stats(
                [t for t in assigned if has(t, u.id)],
                [t for t in completed if has(t, u.id)],
                [t for t in open_now if has(t, u.id)],
                on,
            ),
        }
        for u in employees
    ]

    # 2. Department-wise
    departments = {d.id: d.name for d in db.scalars(select(Department))}
    dept_ids = sorted({t.department_id for t in tasks}, key=lambda i: (i is None, departments.get(i, "")))
    department_rows = [
        {
            "department_id": did,
            "name": departments.get(did, "No department") if did else "No department",
            **_stats(
                [t for t in assigned if t.department_id == did],
                [t for t in completed if t.department_id == did],
                [t for t in open_now if t.department_id == did],
                on,
            ),
        }
        for did in dept_ids
    ]
    department_rows = [r for r in department_rows if r["assigned"] or r["completed"] or r["open_now"]]

    # 3. Completed vs pending (status of tasks assigned in the period)
    status_counts = Counter(t.status for t in assigned)

    # 4. Overdue report (current)
    overdue_rows = [_brief(t, on) for t in sorted((t for t in open_now if is_overdue(t, on)), key=lambda t: t.due_date)]

    # 5. Trend: tasks assigned vs completed per day (or per week for long ranges)
    days = (f.end - f.start).days + 1
    weekly = days > 62
    buckets: dict[date, dict] = {}
    cursor = f.start - timedelta(days=f.start.weekday()) if weekly else f.start
    while cursor <= f.end:
        buckets[cursor] = {"period": cursor, "assigned": 0, "completed": 0}
        cursor += timedelta(days=7 if weekly else 1)

    def bucket(d: date) -> date:
        return d - timedelta(days=d.weekday()) if weekly else d

    for t in assigned:
        buckets[bucket(local_date(t.created_at))]["assigned"] += 1
    for t in completed:
        buckets[bucket(local_date(t.completed_at))]["completed"] += 1

    # 6. Expected vs achieved (completed in period)
    results = {
        r.task_id: r for r in db.scalars(select(TaskResult).where(TaskResult.task_id.in_([t.id for t in completed] or [0])))
    }
    expected_rows = [
        {
            "id": t.id,
            "task_code": t.task_code,
            "title": t.title,
            "assignees": [u.full_name for u in _people(t)],
            "completed_on": local_date(t.completed_at),
            "on_time": _on_time(t),
            "expected_result": t.expected_result,
            "actual_result": results[t.id].actual_result if t.id in results else None,
            "quantitative_result": results[t.id].quantitative_result if t.id in results else None,
        }
        for t in sorted(completed, key=lambda t: t.completed_at, reverse=True)
    ]

    # 8. Workload distribution (current open tasks by priority)
    workload_rows = []
    for u in employees:
        mine = [t for t in open_now if has(t, u.id)]
        counts = Counter(t.priority for t in mine)
        workload_rows.append({"user_id": u.id, "name": u.full_name, "open": len(mine), **{p: counts.get(p, 0) for p in PRIORITIES}})

    totals = _stats(assigned, completed, open_now, on)
    return {
        "start": f.start,
        "end": f.end,
        "generated_at": utcnow(),
        "trend_granularity": "week" if weekly else "day",
        "totals": totals,
        "employees": employee_rows,
        "departments": department_rows,
        "status_breakdown": [{"status": s, "count": status_counts.get(s, 0)} for s in (
            "not_started", "in_progress", "on_hold", "under_review", "revision_required", "completed", "cancelled"
        )],
        "overdue": overdue_rows,
        "trend": list(buckets.values()),
        "expected_vs_achieved": expected_rows,
        "workload": workload_rows,
    }

