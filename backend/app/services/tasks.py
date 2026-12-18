"""Task management rules: who may see, create, change and move tasks."""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, exists, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import Department, Task, TaskAssignee, TaskMilestone, User
from app.models.enums import MilestoneStatus, TaskStatus, UserRole
from app.schemas.task import AssigneeOut, DepartmentBrief, TaskOut, UserBrief
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify

S = TaskStatus

DONE_STATUSES = (S.COMPLETED.value, S.CANCELLED.value)
PENDING_STATUSES = (S.NOT_STARTED.value, S.ON_HOLD.value, S.REVISION_REQUIRED.value)

# What an assigned employee may do directly. Submitting for review and the boss's
# decisions go through the review workflow (services/approvals.py).
EMPLOYEE_TRANSITIONS: dict[str, set[str]] = {
    S.NOT_STARTED.value: {S.IN_PROGRESS.value, S.ON_HOLD.value},
    S.IN_PROGRESS.value: {S.ON_HOLD.value},
    S.ON_HOLD.value: {S.IN_PROGRESS.value},
    S.REVISION_REQUIRED.value: {S.IN_PROGRESS.value},
}

# The admin can move a task to any of these from any other status.
ADMIN_TARGETS = {
    S.NOT_STARTED.value,
    S.IN_PROGRESS.value,
    S.ON_HOLD.value,
    S.COMPLETED.value,
    S.CANCELLED.value,
}

# Once a self-added task is submitted or closed, its owner can no longer edit it.
OWNER_LOCKED = {"under_review", "completed", "cancelled"}

EDITABLE_FIELDS = (
    "title",
    "description",
    "department_id",
    "priority",
    "start_date",
    "due_date",
    "expected_result",
    "instructions",
    "additional_notes",
)

PRIORITY_ORDER = {"low": 1, "medium": 2, "high": 3, "critical": 4}
STATUS_ORDER = {
    "not_started": 1,
    "in_progress": 2,
    "on_hold": 3,
    "revision_required": 4,
    "under_review": 5,
    "completed": 6,
    "cancelled": 7,
}


# ----------------------------------------------------------------------------- helpers


def today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def overdue_condition(on: date):
    return and_(Task.due_date.is_not(None), Task.due_date < on, Task.status.not_in(DONE_STATUSES))


def is_overdue(task: Task, on: date) -> bool:
    return bool(task.due_date and task.due_date < on and task.status not in DONE_STATUSES)


def active_assignee_ids(task: Task) -> list[int]:
    return [a.user_id for a in task.assignees if a.removed_at is None]


def is_assigned(task: Task, user: User) -> bool:
    return user.id in active_assignee_ids(task)


def assigned_to(user_id: int):
    """SQL condition: task currently assigned to this user."""
    return exists().where(
        TaskAssignee.task_id == Task.id,
        TaskAssignee.user_id == user_id,
        TaskAssignee.removed_at.is_(None),
    )


def compute_progress(task: Task) -> tuple[int, int, int]:
    """Return (progress %, milestones_total, milestones_completed)."""
    milestones = [
        m for m in task.milestones
        if m.deleted_at is None and m.status != MilestoneStatus.SKIPPED.value
    ]
    done = sum(1 for m in milestones if m.status == MilestoneStatus.COMPLETED.value)
    if task.status == S.COMPLETED.value:
        return 100, len(milestones), done
    if task.progress_mode == "manual" and task.manual_progress is not None:
        return task.manual_progress, len(milestones), done
    if milestones:
        return round(100 * done / len(milestones)), len(milestones), done
    return task.manual_progress or 0, 0, 0


def user_brief(u: User) -> UserBrief:
    return UserBrief.model_validate(u)


def to_out(task: Task, on: date | None = None) -> TaskOut:
    on = on or today()
    progress, total, done = compute_progress(task)
    return TaskOut(
        id=task.id,
        task_code=task.task_code,
        title=task.title,
        description=task.description,
        department=DepartmentBrief.model_validate(task.department) if task.department else None,
        priority=task.priority,
        status=task.status,
        start_date=task.start_date,
        due_date=task.due_date,
        expected_result=task.expected_result,
        instructions=task.instructions,
        additional_notes=task.additional_notes,
        progress=progress,
        progress_mode=task.progress_mode,
        is_overdue=is_overdue(task, on),
        assignees=[
            AssigneeOut(user=user_brief(a.user), access_role=a.access_role, assigned_at=a.assigned_at)
            for a in sorted(task.assignees, key=lambda a: a.assigned_at)
            if a.removed_at is None
        ],
        created_by=user_brief(task.created_by),
        assigner=user_brief(task.assigner) if task.assigner_id and task.assigner else None,
        created_at=task.created_at,
        updated_at=task.updated_at,
        submitted_at=task.submitted_at,
        completed_at=task.completed_at,
        archived_at=task.archived_at,
        milestones_total=total,
        milestones_completed=done,
        **_series_fields(task),
        # v2.75: cancel request
        cancel_requested_at=task.cancel_requested_at,
        cancel_requested_by=(task.cancel_requested_by.full_name if task.cancel_requested_by else None),
        cancel_reason=task.cancel_reason,
    )


def _series_fields(task: Task) -> dict:
    """v2.68: recurring task info for the task card / page."""
    if not task.series_id or task.series is None:
        return {}
    from app.services.task_series import label

    return {"series_id": task.series_id, "series_label": label(task.series), "series_status": task.series.status,
            "occurrence_no": task.occurrence_no}


def _load_options():
    return (
        selectinload(Task.assignees).selectinload(TaskAssignee.user),
        selectinload(Task.milestones),
        selectinload(Task.created_by),
        selectinload(Task.assigner),
        selectinload(Task.department),
    )


def get_task_for_user(db: Session, user: User, task_id: int) -> Task:
    """Load a task the user may see, else raise NotFound (also for 'exists but not yours')."""
    task = db.scalar(select(Task).where(Task.id == task_id).options(*_load_options()))
    if task is None:
        raise NotFoundError("Task not found.")
    if user.role == UserRole.ADMIN.value:
        return task
    if task.archived_at is not None or not (is_assigned(task, user) or task.assigner_id == user.id):
        raise NotFoundError("Task not found.")
    return task


def _assignable_users(db: Session, ids: list[int], creator: User | None = None) -> list[User]:
    """Employees, plus the Boss himself when the Boss is the one creating/editing (his own tasks).
    Nobody else can put the Boss on a task."""
    users = list(db.scalars(select(User).where(User.id.in_(ids))))
    found = {u.id: u for u in users}
    for uid in ids:
        u = found.get(uid)
        if u is None or u.deleted_at is not None:
            raise ServiceError("One of the selected employees does not exist.", field="assignee_ids")
        boss_self = creator is not None and creator.role == UserRole.ADMIN.value and u.id == creator.id
        if u.role != UserRole.EMPLOYEE.value and not boss_self:
            raise ServiceError("Tasks can only be assigned to employees (and the Boss to himself).", field="assignee_ids")
        if not u.is_active:
            raise ServiceError(f"{u.full_name}'s account is deactivated.", field="assignee_ids")
    return [found[i] for i in ids]


def _check_department(db: Session, department_id: int | None) -> None:
    if department_id is not None and db.get(Department, department_id) is None:
        raise ServiceError("Department not found.", field="department_id")


def _json(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


# ----------------------------------------------------------------------------- create / update


def is_self_added(task: Task) -> bool:
    """True when an employee created this task for themselves (not given by the boss or another employee)."""
    return task.created_by is not None and task.created_by.role == UserRole.EMPLOYEE.value and task.assigner_id is None


def can_owner_edit(user: User, task: Task) -> bool:
    """An employee may edit the details of a task they added themselves, until it is submitted or closed."""
    return (
        user.role == UserRole.EMPLOYEE.value
        and task.created_by_id == user.id
        and task.archived_at is None
        and task.status not in OWNER_LOCKED
    )


def create_task(db: Session, admin: User, data, *, ip: str | None, allow_any: bool = False) -> Task:
    """Create a task. `admin` is the creator: the boss, an employee adding a task for themselves, or an
    employee assigning a task to people the Boss allowed (services/task_assign.py)."""
    from app.services.task_assign import check_assignees

    by_employee = admin.role != UserRole.ADMIN.value
    assignees = _assignable_users(db, data.assignee_ids, admin)
    if by_employee and not allow_any:  # v2.68: management's recurring tasks may go to anyone
        check_assignees(db, admin, assignees)
    assigned = by_employee and any(u.id != admin.id for u in assignees)
    self_added = by_employee and not assigned
    _check_department(db, data.department_id)
    department_id = data.department_id
    if department_id is None:
        department_id = assignees[0].department_id

    task = Task(
        title=data.title,
        description=data.description,
        department_id=department_id,
        priority=data.priority.value,
        status=S.NOT_STARTED.value,
        start_date=data.start_date,
        due_date=data.due_date,
        expected_result=data.expected_result,
        instructions=data.instructions,
        additional_notes=data.additional_notes,
        created_by_id=admin.id,
        updated_by_id=admin.id,
        assigner_id=admin.id if assigned else None,
    )
    db.add(task)
    db.flush()
    for u in assignees:
        db.add(TaskAssignee(task_id=task.id, user_id=u.id, assigned_by_id=admin.id))
    assignee_ids = {u.id for u in assignees}
    for pos, ms in enumerate(data.milestones):
        if ms.assignee_id is not None and ms.assignee_id not in assignee_ids:
            raise ServiceError(
                f"Milestone “{ms.title}” is given to someone not assigned to the task.",
                field="milestones",
            )
        db.add(
            TaskMilestone(
                task_id=task.id,
                position=pos,
                title=ms.title,
                description=ms.description,
                assignee_id=ms.assignee_id,
                target_date=ms.target_date,
                updated_by_id=admin.id,
            )
        )
    db.flush()
    db.refresh(task)

    log_activity(
        db,
        actor_id=admin.id,
        action="task.created",
        entity_type="task",
        entity_id=task.id,
        task_id=task.id,
        details={
            "title": task.title,
            "priority": task.priority,
            "due_date": _json(task.due_date),
            "assignees": [{"id": u.id, "name": u.full_name} for u in assignees],
            "milestones": len(data.milestones),
            "self_added": self_added,
            "assigned_by_employee": assigned,
            "source": getattr(data, "source", None) or "form",
        },
        ip_address=ip,
    )
    due = f"Due {task.due_date:%d %b %Y}" if task.due_date else None
    if assigned:
        others = [u for u in assignees if u.id != admin.id]
        notify(
            db,
            [u.id for u in others],
            type="task.assigned",
            title=f"New task from {admin.full_name} — {task.task_code}: {task.title}",
            body=due,
            task_id=task.id,
            actor_id=admin.id,
        )
        names = ", ".join(u.full_name for u in others)
        notify(
            db,
            active_admin_ids(db),
            type="task.employee_assigned",
            title=f"{admin.full_name} assigned {task.task_code} to {names}",
            body=f"{task.title} · {task.priority.title()} priority" + (f" · {due}" if due else ""),
            task_id=task.id,
            actor_id=admin.id,
            for_admin=True,
        )
    elif self_added:
        notify(
            db,
            active_admin_ids(db),
            type="task.self_added",
            title=f"{admin.full_name} added a task {task.task_code}: {task.title}",
            body=due,
            task_id=task.id,
            actor_id=admin.id,
            for_admin=True,
        )
    else:
        notify(
            db,
            [u.id for u in assignees],
            type="task.assigned",
            title=f"New task {task.task_code}: {task.title}",
            body=due,
            task_id=task.id,
            actor_id=admin.id,
        )
    return task


def update_task(db: Session, admin: User, task: Task, changes: dict, *, ip: str | None) -> Task:
    """Edit a task. `admin` is the editor: the boss, or the employee who added the task themselves."""
    if task.archived_at is not None:
        raise ServiceError("Restore this task before editing it.")
    from app.services.task_assign import check_assignees

    by_owner = admin.role != UserRole.ADMIN.value
    if by_owner:
        if not can_owner_edit(admin, task):
            raise ForbiddenError(
                "You can edit only tasks you added or assigned, and only before they are submitted for review."
            )
        new_ids = changes.get("assignee_ids")
        if new_ids is not None:
            if not new_ids:
                raise ServiceError("A task needs at least one person.", field="assignee_ids")
            current = {a.user_id for a in task.assignees if a.removed_at is None}
            check_assignees(db, admin, _assignable_users(db, new_ids, admin), keep=current)
            if any(i != admin.id for i in new_ids):
                task.assigner_id = admin.id  # an own task given to others becomes an assigned task

    if "title" in changes and changes["title"] is None:
        changes.pop("title")
    if "priority" in changes:
        if changes["priority"] is None:
            changes.pop("priority")
        else:
            changes["priority"] = changes["priority"].value
    if "department_id" in changes:
        _check_department(db, changes["department_id"])

    start = changes.get("start_date", task.start_date)
    due = changes.get("due_date", task.due_date)
    if start and due and due < start:
        raise ServiceError("Due date cannot be before the start date.", field="due_date")

    diff: dict[str, dict] = {}
    for field in EDITABLE_FIELDS:
        if field in changes and getattr(task, field) != changes[field]:
            diff[field] = {"from": _json(getattr(task, field)), "to": _json(changes[field])}
            setattr(task, field, changes[field])

    added: list[User] = []
    removed: list[User] = []
    new_ids = changes.get("assignee_ids")
    if new_ids is not None:
        wanted = _assignable_users(db, new_ids, admin)
        current = {a.user_id: a for a in task.assignees}
        now = utcnow()
        for u in wanted:
            row = current.get(u.id)
            if row is None:
                task.assignees.append(
                    TaskAssignee(task_id=task.id, user_id=u.id, assigned_by_id=admin.id, user=u)
                )
                added.append(u)
            elif row.removed_at is not None:
                row.removed_at = None
                row.assigned_at = now
                row.assigned_by_id = admin.id
                added.append(u)
        wanted_ids = {u.id for u in wanted}
        for row in task.assignees:
            if row.removed_at is None and row.user_id not in wanted_ids and row.id is not None:
                row.removed_at = now
                removed.append(row.user)

    if not diff and not added and not removed:
        return task
    if "due_date" in diff:
        task.overdue_notified_at = None  # a new deadline gets its own overdue alert

    task.updated_by_id = admin.id
    task.updated_at = utcnow()

    if diff:
        log_activity(
            db,
            actor_id=admin.id,
            action="task.updated",
            entity_type="task",
            entity_id=task.id,
            task_id=task.id,
            details={"changes": diff},
            ip_address=ip,
        )
    if added or removed:
        log_activity(
            db,
            actor_id=admin.id,
            action="task.assignees_changed",
            entity_type="task",
            entity_id=task.id,
            task_id=task.id,
            details={
                "added": [{"id": u.id, "name": u.full_name} for u in added],
                "removed": [{"id": u.id, "name": u.full_name} for u in removed],
            },
            ip_address=ip,
        )
    db.flush()

    if added:
        notify(
            db,
            [u.id for u in added],
            type="task.assigned",
            title=f"New task {task.task_code}: {task.title}",
            task_id=task.id,
            actor_id=admin.id,
        )
    if added and by_owner:
        notify(
            db,
            active_admin_ids(db),
            type="task.employee_assigned",
            title=f"{admin.full_name} added {', '.join(u.full_name for u in added)} to {task.task_code}",
            body=task.title,
            task_id=task.id,
            actor_id=admin.id,
            for_admin=True,
        )
    if diff and by_owner:
        what = ", ".join(f.replace("_", " ") for f in diff)
        notify(
            db,
            [uid for uid in active_assignee_ids(task) if uid != admin.id and uid not in {u.id for u in added}],
            type="task.updated",
            title=f"{admin.full_name} updated {task.task_code}",
            body=f"Changed: {what}",
            task_id=task.id,
            actor_id=admin.id,
        )
        notify(
            db,
            active_admin_ids(db),
            type="task.updated",
            title=f"{admin.full_name} edited {task.task_code}: {task.title}",
            body=f"Changed: {what}",
            task_id=task.id,
            actor_id=admin.id,
            for_admin=True,
        )
    elif diff:
        what = ", ".join(f.replace("_", " ") for f in diff)
        notify(
            db,
            [uid for uid in active_assignee_ids(task) if uid not in {u.id for u in added}],
            type="task.updated",
            title=f"{task.task_code} was updated",
            body=f"Changed: {what}",
            task_id=task.id,
            actor_id=admin.id,
        )
    if removed:
        notify(
            db,
            [u.id for u in removed],
            type="task.unassigned",
            title=f"You were removed from {task.task_code}: {task.title}",
            actor_id=admin.id,
        )
    return task


# ----------------------------------------------------------------------------- v2.75: team today


def team_today(db: Session, user: User) -> list[dict]:
    """Each person's work for today (due today + overdue), what is waiting for review, and what they finished today."""
    if user.role != UserRole.ADMIN.value and not _is_manager(user):
        raise ForbiddenError("Only the Boss, Lallan Sir and Satish Sir can see the team's day.")
    on = today()
    tz = ZoneInfo(get_settings().timezone)
    day_start = datetime(on.year, on.month, on.day, tzinfo=tz)
    rows = db.execute(
        select(TaskAssignee.user_id, Task)
        .join(Task, Task.id == TaskAssignee.task_id)
        .where(TaskAssignee.removed_at.is_(None), Task.archived_at.is_(None),
               or_(view_condition("today", on), Task.status == S.UNDER_REVIEW.value,
                   and_(Task.status == S.COMPLETED.value, Task.completed_at >= day_start)))
    ).all()
    people: dict[int, dict] = {}
    for u in db.scalars(select(User).where(User.is_active.is_(True), User.deleted_at.is_(None),
                                          User.role != UserRole.ADMIN.value).order_by(User.full_name)):
        people[u.id] = {"id": u.id, "name": u.full_name, "designation": getattr(u, "designation", None),
                        "today": 0, "overdue": 0, "in_review": 0, "done_today": 0, "tasks": []}
    prio = PRIORITY_ORDER
    for uid, t in rows:
        p = people.get(uid)
        if p is None:
            continue
        if t.status in WORK_STATUSES and t.due_date is not None:
            late = t.due_date < on
            p["overdue" if late else "today"] += 1
            p["tasks"].append({"id": t.id, "code": t.task_code, "title": t.title, "status": t.status,
                               "priority": t.priority, "due_date": t.due_date.isoformat(), "overdue": late})
        elif t.status == S.UNDER_REVIEW.value:
            p["in_review"] += 1
        else:
            p["done_today"] += 1
    for p in people.values():
        p["tasks"].sort(key=lambda x: (not x["overdue"], x["due_date"], -prio.get(x["priority"], 0)))
    return sorted(people.values(), key=lambda p: (-(p["overdue"]), -(p["today"]), p["name"]))


# ----------------------------------------------------------------------------- v2.75: cancel requests


def _is_manager(user: User) -> bool:
    from app.services.orders import has_role

    return has_role(user, "management")


def can_request_cancel(task: Task, user: User) -> bool:
    """Employees ask the Boss to cancel a task given to them (or one they made for themselves)."""
    return (user.role != UserRole.ADMIN.value and task.archived_at is None
            and task.status not in (S.COMPLETED.value, S.CANCELLED.value, S.UNDER_REVIEW.value)
            and task.cancel_requested_at is None
            and (is_assigned(task, user) or task.created_by_id == user.id)
            and not (task.assigner_id == user.id and _is_manager(user)))


def request_cancel(db: Session, user: User, task: Task, reason: str, *, ip: str | None) -> Task:
    if not can_request_cancel(task, user):
        raise ForbiddenError("You can't ask to cancel this task.")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Write why the task should be cancelled.", field="reason")
    task.cancel_requested_at, task.cancel_requested_by_id, task.cancel_reason = utcnow(), user.id, reason[:1000]
    task.updated_at, task.updated_by_id = utcnow(), user.id
    log_activity(db, actor_id=user.id, action="task.cancel_requested", entity_type="task", entity_id=task.id,
                 details={"task": task.task_code, "reason": reason[:300]}, ip_address=ip)
    notify(db, active_admin_ids(db), type="task.status_changed", for_admin=True,
           title=f"{user.full_name} asks to cancel {task.task_code}", body=f"{task.title} · Reason: {reason[:200]}",
           task_id=task.id, actor_id=user.id)
    return task


def decide_cancel(db: Session, admin: User, task: Task, approve: bool, reply: str | None, *, ip: str | None) -> Task:
    if admin.role != UserRole.ADMIN.value:
        raise ForbiddenError("Only the Boss can decide a cancel request.")
    if task.cancel_requested_at is None or task.status == S.CANCELLED.value:
        raise ServiceError("There is no cancel request on this task.")
    who = task.cancel_requested_by_id
    reason = task.cancel_reason
    reply = (reply or "").strip() or None
    if approve:
        change_status(db, admin, task, S.CANCELLED, f"Cancel request approved. Reason: {reason}"
                      + (f" — {reply}" if reply else ""), ip=ip)
    log_activity(db, actor_id=admin.id, action="task.cancel_approved" if approve else "task.cancel_rejected",
                 entity_type="task", entity_id=task.id,
                 details={"task": task.task_code, "reason": reason, "reply": reply}, ip_address=ip)
    task.cancel_requested_at, task.cancel_requested_by_id, task.cancel_reason = None, None, None
    if who:
        notify(db, [who], type="task.status_changed",
               title=(f"{task.task_code} cancelled - the Boss approved your request" if approve
                      else f"Cancel request for {task.task_code} rejected - please continue the task"),
               body=reply or task.title, task_id=task.id, actor_id=admin.id)
    return task


# ----------------------------------------------------------------------------- status & progress


def change_status(
    db: Session, user: User, task: Task, new_status: TaskStatus, note: str | None, *, ip: str | None
) -> Task:
    if task.archived_at is not None:
        raise ServiceError("This task is archived.")
    old = task.status
    new = new_status.value
    if old == new:
        return task

    if old == S.UNDER_REVIEW.value:
        raise ServiceError(
            "This task is waiting for review. Approve, request a revision or reject the submission instead."
        )
    if user.role == UserRole.ADMIN.value:
        if new not in ADMIN_TARGETS:
            raise ServiceError(
                "Under Review and Revision Required are set through the review workflow."
            )
    else:
        allowed = set(EMPLOYEE_TRANSITIONS.get(old, set())) if is_assigned(task, user) else set()
        if task.assigner_id == user.id and old not in OWNER_LOCKED and _is_manager(user):
            # v2.75: Lallan Sir / Satish Sir (Management) may still cancel tasks they gave; everyone else
            # asks the Boss with "Request cancellation"
            allowed.add(S.CANCELLED.value)
        if new not in allowed:
            if new == S.CANCELLED.value:
                raise ForbiddenError("Use 'Request cancellation' - the Boss approves cancelling a task.")
            if new == S.COMPLETED.value:
                raise ForbiddenError("Only the admin can mark a task as completed.")
            raise ForbiddenError(
                f"You cannot change a task from '{old.replace('_', ' ')}' to '{new.replace('_', ' ')}'."
            )

    task.status = new
    task.updated_by_id = user.id
    task.updated_at = utcnow()
    if new == S.COMPLETED.value:
        task.completed_at = utcnow()
    elif old == S.COMPLETED.value:
        task.completed_at = None

    log_activity(
        db,
        actor_id=user.id,
        action="task.status_changed",
        entity_type="task",
        entity_id=task.id,
        task_id=task.id,
        details={"from": old, "to": new, "note": note},
        ip_address=ip,
    )
    label = new.replace("_", " ").title()
    if user.role == UserRole.ADMIN.value:
        notify(
            db,
            active_assignee_ids(task),
            type="task.status_changed",
            title=f"{task.task_code} is now {label}",
            body=note,
            task_id=task.id,
            actor_id=user.id,
        )
    else:
        if task.assigner_id and task.assigner_id != user.id:
            notify(
                db,
                [task.assigner_id],
                type="task.status_changed",
                title=f"{user.full_name} moved {task.task_code} to {label}",
                body=note,
                task_id=task.id,
                actor_id=user.id,
            )
        if new == S.CANCELLED.value:
            notify(
                db,
                [uid for uid in active_assignee_ids(task) if uid != user.id],
                type="task.status_changed",
                title=f"{task.task_code} was cancelled by {user.full_name}",
                body=note,
                task_id=task.id,
                actor_id=user.id,
            )
        notify(
            db,
            active_admin_ids(db),
            type="task.status_changed",
            title=f"{user.full_name} moved {task.task_code} to {label}",
            body=note,
            task_id=task.id,
            actor_id=user.id,
            for_admin=True,
        )
    return task


def has_milestones(task: Task) -> bool:
    return any(
        m.deleted_at is None and m.status != MilestoneStatus.SKIPPED.value for m in task.milestones
    )


def set_progress(
    db: Session, user: User, task: Task, value: int, note: str | None, *, ip: str | None
) -> Task:
    """Set progress by hand. For tasks with milestones only the admin may do this
    (a manual override); employees update the milestones instead."""
    if task.archived_at is not None or task.status in DONE_STATUSES:
        raise ServiceError("Progress cannot be changed on a closed task.")
    admin = user.role == UserRole.ADMIN.value
    if not admin and not is_assigned(task, user):
        raise ForbiddenError("Only the people doing this task update its progress.")
    if not admin and task.status == S.UNDER_REVIEW.value:
        raise ForbiddenError("This task is under review.")
    if not admin and has_milestones(task) and task.progress_mode != "manual":
        raise ForbiddenError("Progress on this task follows its milestones. Update the milestones instead.")
    before, _, _ = compute_progress(task)
    task.progress_mode = "manual"
    task.manual_progress = value
    task.updated_by_id = user.id
    task.updated_at = utcnow()
    log_activity(
        db,
        actor_id=user.id,
        action="task.progress_updated",
        entity_type="task",
        entity_id=task.id,
        task_id=task.id,
        details={"from": before, "to": value, "note": note},
        ip_address=ip,
    )
    if not admin:
        notify(
            db,
            active_admin_ids(db),
            type="task.progress_updated",
            title=f"{user.full_name} updated {task.task_code} to {value}%",
            body=note,
            task_id=task.id,
            actor_id=user.id,
            for_admin=True,
        )
    return task


def use_milestone_progress(db: Session, admin: User, task: Task, *, ip: str | None) -> Task:
    """Admin: remove a manual override so progress is calculated from milestones again."""
    if task.progress_mode == "auto":
        return task
    task.progress_mode = "auto"
    task.manual_progress = None
    task.updated_by_id = admin.id
    task.updated_at = utcnow()
    log_activity(
        db, actor_id=admin.id, action="task.progress_auto", entity_type="task",
        entity_id=task.id, task_id=task.id, ip_address=ip,
    )
    return task


def set_archived(db: Session, admin: User, task: Task, archived: bool, *, ip: str | None) -> Task:
    if (task.archived_at is not None) == archived:
        return task
    task.archived_at = utcnow() if archived else None
    task.archived_by_id = admin.id if archived else None
    log_activity(
        db,
        actor_id=admin.id,
        action="task.archived" if archived else "task.restored",
        entity_type="task",
        entity_id=task.id,
        task_id=task.id,
        ip_address=ip,
    )
    return task


# ----------------------------------------------------------------------------- listing


@dataclass
class TaskFilters:
    q: str | None = None
    statuses: list[str] | None = None
    priorities: list[str] | None = None
    assignee_id: int | None = None
    department_id: int | None = None
    start_from: date | None = None
    start_to: date | None = None
    due_from: date | None = None
    due_to: date | None = None
    overdue: bool | None = None
    include_archived: bool = False
    added_by: str | None = None  # "admin" (given by the boss), "employee" (self-added) or "assigned" (by an employee)
    assigned_by_me: bool = False  # employee: tasks I gave to others
    label_id: int | None = None  # v2.19: tasks under one label (mine; the Boss can use anyone's)
    starred: bool = False  # v2.19: only tasks I starred
    view: str | None = None  # v2.75: today | overdue | upcoming | in_review | done | cancel_requests


def _conditions(user: User, f: TaskFilters, on: date) -> list:
    conds = []
    is_admin = user.role == UserRole.ADMIN.value
    if not is_admin:
        conds.append(Task.assigner_id == user.id if f.assigned_by_me else assigned_to(user.id))
    if not (is_admin and f.include_archived):
        conds.append(Task.archived_at.is_(None))
    if f.q:
        like = f"%{f.q.strip()}%"
        conds.append(or_(Task.title.ilike(like), Task.task_code.ilike(like), Task.description.ilike(like)))
    if f.statuses:
        conds.append(Task.status.in_(f.statuses))
    if f.priorities:
        conds.append(Task.priority.in_(f.priorities))
    if f.assignee_id and is_admin:
        conds.append(assigned_to(f.assignee_id))
    if f.department_id:
        conds.append(Task.department_id == f.department_id)
    if f.start_from:
        conds.append(Task.start_date >= f.start_from)
    if f.start_to:
        conds.append(Task.start_date <= f.start_to)
    if f.due_from:
        conds.append(Task.due_date >= f.due_from)
    if f.due_to:
        conds.append(Task.due_date <= f.due_to)
    if f.added_by == "assigned":
        conds.append(Task.assigner_id.is_not(None))
    elif f.added_by in ("admin", "employee"):
        role = UserRole.ADMIN.value if f.added_by == "admin" else UserRole.EMPLOYEE.value
        conds.append(Task.created_by_id.in_(select(User.id).where(User.role == role)))
        if f.added_by == "employee":
            conds.append(Task.assigner_id.is_(None))
    if f.overdue is True:
        conds.append(overdue_condition(on))
    elif f.overdue is False:
        conds.append(~overdue_condition(on))
    if f.view:
        conds.append(view_condition(f.view, on))
    return conds


# v2.75 (Boss, 18 Dec 2026): the task views. "Work" = still to be done by the person (not sent for review,
# not completed, not cancelled). Today = due today + everything overdue (shown red, on top).
WORK_STATUSES = (S.NOT_STARTED.value, S.IN_PROGRESS.value, S.ON_HOLD.value, S.REVISION_REQUIRED.value)
VIEWS = ("today", "overdue", "upcoming", "in_review", "done", "cancel_requests")


def view_condition(view: str, on: date):
    from datetime import timedelta

    work = Task.status.in_(WORK_STATUSES)
    if view == "today":
        return and_(work, Task.due_date.is_not(None), Task.due_date <= on)
    if view == "overdue":
        return and_(work, Task.due_date.is_not(None), Task.due_date < on)
    if view == "upcoming":
        return and_(work, Task.due_date > on, Task.due_date <= on + timedelta(days=7))
    if view == "in_review":
        return Task.status == S.UNDER_REVIEW.value
    if view == "done":
        return Task.status == S.COMPLETED.value
    if view == "cancel_requests":
        return and_(Task.cancel_requested_at.is_not(None), Task.status != S.CANCELLED.value)
    raise ServiceError("Unknown view.")


def view_order(view: str, on: date) -> list:
    prio = case(PRIORITY_ORDER, value=Task.priority, else_=0)
    if view in ("today", "overdue"):  # overdue first (oldest first), then priority, then oldest task
        return [case((Task.due_date < on, 0), else_=1), Task.due_date.asc(), prio.desc(), Task.id.asc()]
    if view == "upcoming":
        return [Task.due_date.asc(), prio.desc(), Task.id.asc()]
    if view == "done":
        return [Task.completed_at.desc().nulls_last(), Task.id.desc()]
    return [Task.updated_at.desc(), Task.id.desc()]


def view_counts(db: Session, user: User, *, assigned_by_me: bool = False) -> dict:
    on = today()
    base = _conditions(user, TaskFilters(assigned_by_me=assigned_by_me), on)
    out = {}
    for v in VIEWS:
        if v == "done":
            continue
        out[v] = db.scalar(select(func.count(Task.id)).where(*base, view_condition(v, on))) or 0
    return out


def _order_by(sort: str, order: str):
    desc = order == "desc"
    if sort == "priority":
        col = case(PRIORITY_ORDER, value=Task.priority, else_=0)
    elif sort == "status":
        col = case(STATUS_ORDER, value=Task.status, else_=0)
    else:
        col = getattr(Task, sort)
    primary = col.desc() if desc else col.asc()
    if sort in ("start_date", "due_date"):
        primary = primary.nulls_last()
    return [primary, Task.id.desc()]


def list_tasks(
    db: Session,
    user: User,
    f: TaskFilters,
    *,
    sort: str = "updated_at",
    order: str = "desc",
    page: int = 1,
    page_size: int = 25,
    pin_starred: bool = False,
) -> tuple[list[Task], int, date]:
    on = today()
    conds = _conditions(user, f, on)
    from app.services import task_labels as labels  # v2.19

    if f.label_id:
        conds.append(labels.label_condition(db, user, f.label_id))
    if f.starred:
        conds.append(labels.starred_condition(user))
    total = db.scalar(select(func.count(Task.id)).where(*conds)) or 0
    ordering = view_order(f.view, on) if f.view else _order_by(sort, order)
    if pin_starred and not f.view:  # v2.19: my starred tasks first
        ordering = [case((labels.starred_condition(user), 0), else_=1), *ordering]
    stmt = (
        select(Task)
        .where(*conds)
        .options(*_load_options())
        .order_by(*ordering)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(db.scalars(stmt)), total, on


# ----------------------------------------------------------------------------- dashboards


def count_columns(on: date):
    """Conditional aggregates shared by the admin and employee dashboards."""

    def n(cond):
        return func.count(Task.id).filter(cond)

    return (
        func.count(Task.id).label("total"),
        n(Task.status.in_(PENDING_STATUSES)).label("pending"),
        n(Task.status == S.IN_PROGRESS.value).label("in_progress"),
        n(Task.status == S.COMPLETED.value).label("completed"),
        n(overdue_condition(on)).label("overdue"),
        n(Task.status == S.UNDER_REVIEW.value).label("under_review"),
        n(Task.status == S.ON_HOLD.value).label("on_hold"),
        n(Task.status == S.REVISION_REQUIRED.value).label("revision_required"),
        n(Task.status == S.NOT_STARTED.value).label("not_started"),
        n(Task.status == S.CANCELLED.value).label("cancelled"),
    )


def completion_percent(counts) -> int:
    countable = counts["total"] - counts["cancelled"]
    return round(100 * counts["completed"] / countable) if countable > 0 else 0


def _awaiting(db: Session) -> int:
    from app.services.conversations import awaiting_admin_reply_count  # avoid import cycle

    return awaiting_admin_reply_count(db)


def admin_dashboard(db: Session) -> dict:
    on = today()
    totals = db.execute(select(*count_columns(on)).where(Task.archived_at.is_(None))).mappings().one()

    employees = list(
        db.scalars(
            select(User)
            .where(User.role == UserRole.EMPLOYEE.value, User.deleted_at.is_(None))
            .order_by(User.id)
        )
    )
    per_user = db.execute(
        select(TaskAssignee.user_id, *count_columns(on))
        .join(Task, Task.id == TaskAssignee.task_id)
        .where(TaskAssignee.removed_at.is_(None), Task.archived_at.is_(None))
        .group_by(TaskAssignee.user_id)
    ).mappings().all()
    by_user = {row["user_id"]: dict(row) for row in per_user}

    team = []
    for u in employees:
        c = by_user.get(u.id) or {}
        counts = {k: c.get(k, 0) for k in totals.keys()}
        team.append(
            {
                "user": user_brief(u),
                "is_active": u.is_active,
                "last_activity_at": u.last_activity_at,
                "counts": counts,
                "completion_percent": completion_percent(counts),
            }
        )
    return {
        "total_employees": sum(1 for u in employees if u.is_active),
        "counts": dict(totals),
        "awaiting_boss_response": _awaiting(db),
        "team": team,
    }


def employee_dashboard(db: Session, user: User) -> dict:
    on = today()
    mine = [assigned_to(user.id), Task.archived_at.is_(None)]
    counts = db.execute(select(*count_columns(on)).where(*mine)).mappings().one()
    open_ = Task.status.not_in(DONE_STATUSES)
    week_end = on + timedelta(days=6)

    due_today = db.scalar(select(func.count(Task.id)).where(*mine, open_, Task.due_date == on)) or 0
    due_week = db.scalar(
        select(func.count(Task.id)).where(*mine, open_, Task.due_date >= on, Task.due_date <= week_end)
    ) or 0
    upcoming = db.scalars(
        select(Task).where(*mine, open_, Task.due_date >= on).order_by(Task.due_date, Task.id).limit(8)
    ).all()
    overdue = db.scalars(
        select(Task).where(*mine, overdue_condition(on)).order_by(Task.due_date, Task.id).limit(8)
    ).all()

    def summary(t: Task) -> dict:
        return {
            "id": t.id,
            "task_code": t.task_code,
            "title": t.title,
            "priority": t.priority,
            "status": t.status,
            "due_date": t.due_date,
            "is_overdue": is_overdue(t, on),
        }

    return {
        "counts": dict(counts),
        "due_today": due_today,
        "due_this_week": due_week,
        "upcoming": [summary(t) for t in upcoming],
        "overdue": [summary(t) for t in overdue],
        "today": on,
    }
