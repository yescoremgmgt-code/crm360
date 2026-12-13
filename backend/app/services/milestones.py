"""Task milestones (the task's step-by-step process)."""
from datetime import date

from sqlalchemy.orm import Session

from app.models import Task, TaskMilestone, User
from app.models.enums import MilestoneStatus, TaskStatus, UserRole
from app.schemas.phase3 import MilestoneOut
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify
from app.services.tasks import active_assignee_ids, user_brief, utcnow

EMPLOYEE_FIELDS = {"status", "remarks"}
LOCKED_FOR_EMPLOYEES = {
    TaskStatus.COMPLETED.value,
    TaskStatus.CANCELLED.value,
    TaskStatus.UNDER_REVIEW.value,
}
MAX_MILESTONES = 50


def _is_admin(user: User) -> bool:
    return user.role == UserRole.ADMIN.value


def live_milestones(task: Task) -> list[TaskMilestone]:
    return sorted(
        (m for m in task.milestones if m.deleted_at is None), key=lambda m: (m.position, m.id)
    )


def to_out(m: TaskMilestone) -> MilestoneOut:
    return MilestoneOut(
        id=m.id,
        position=m.position,
        title=m.title,
        description=m.description,
        assignee=user_brief(m.assignee) if m.assignee else None,
        status=m.status,
        target_date=m.target_date,
        completed_at=m.completed_at,
        remarks=m.remarks,
        updated_at=m.updated_at,
    )


def _can_manage(user: User, task: Task) -> bool:
    """The boss, or an employee on a task they added themselves, may add, rename, delete or reorder milestones."""
    return _is_admin(user) or task.created_by_id == user.id


def _check_editable(task: Task, user: User) -> None:
    if task.archived_at is not None:
        raise ServiceError("This task is archived.")
    if not _is_admin(user) and task.status in LOCKED_FOR_EMPLOYEES:
        raise ForbiddenError("Milestones cannot be changed while the task is under review or closed.")


def _check_assignee(task: Task, assignee_id: int | None) -> None:
    if assignee_id is not None and assignee_id not in active_assignee_ids(task):
        raise ServiceError("A milestone can only be given to someone assigned to this task.", field="assignee_id")


def _get(task: Task, milestone_id: int) -> TaskMilestone:
    for m in task.milestones:
        if m.id == milestone_id and m.deleted_at is None:
            return m
    raise NotFoundError("Milestone not found.")


def _json(v):
    return v.isoformat() if isinstance(v, date) else v


def _touch(task: Task, user: User) -> None:
    task.updated_by_id = user.id
    task.updated_at = utcnow()


def add_milestone(
    db: Session, user: User, task: Task, *, title: str, description: str | None,
    assignee_id: int | None, target_date: date | None, ip: str | None, log: bool = True,
) -> TaskMilestone:
    if not _can_manage(user, task):
        raise ForbiddenError("Only the admin can add milestones to this task.")
    _check_editable(task, user)
    _check_assignee(task, assignee_id)
    current = live_milestones(task)
    if len(current) >= MAX_MILESTONES:
        raise ServiceError(f"A task can have at most {MAX_MILESTONES} milestones.")
    if not current and task.progress_mode == "manual":
        # First milestone: from now on progress is calculated from milestones.
        task.progress_mode = "auto"
        task.manual_progress = None
    m = TaskMilestone(
        task_id=task.id,
        position=(current[-1].position + 1) if current else 0,
        title=title,
        description=description,
        assignee_id=assignee_id,
        target_date=target_date,
        status=MilestoneStatus.PENDING.value,
        updated_by_id=user.id,
    )
    task.milestones.append(m)
    db.flush()
    if log:
        log_activity(
            db, actor_id=user.id, action="milestone.created", entity_type="milestone",
            entity_id=m.id, task_id=task.id, details={"title": title}, ip_address=ip,
        )
        _touch(task, user)
    return m


def update_milestone(
    db: Session, user: User, task: Task, milestone_id: int, changes: dict, *, ip: str | None
) -> TaskMilestone:
    _check_editable(task, user)
    m = _get(task, milestone_id)
    admin = _is_admin(user)
    if not admin and not _can_manage(user, task):
        not_allowed = set(changes) - EMPLOYEE_FIELDS
        if not_allowed:
            raise ForbiddenError("You can only update a milestone's status and remarks.")
    if "title" in changes and changes["title"] is None:
        changes.pop("title")
    if "status" in changes:
        if changes["status"] is None:
            changes.pop("status")
        else:
            changes["status"] = changes["status"].value
    if "assignee_id" in changes:
        _check_assignee(task, changes["assignee_id"])

    diff: dict[str, dict] = {}
    for field, value in changes.items():
        if getattr(m, field) != value:
            diff[field] = {"from": _json(getattr(m, field)), "to": _json(value)}
            setattr(m, field, value)
    if not diff:
        return m

    if "status" in diff:
        if m.status == MilestoneStatus.COMPLETED.value:
            m.completed_at = utcnow()
        elif diff["status"]["from"] == MilestoneStatus.COMPLETED.value:
            m.completed_at = None
    m.updated_by_id = user.id
    m.updated_at = utcnow()
    _touch(task, user)

    log_activity(
        db, actor_id=user.id, action="milestone.updated", entity_type="milestone",
        entity_id=m.id, task_id=task.id, details={"title": m.title, "changes": diff}, ip_address=ip,
    )
    summary = (
        f"“{m.title}” is now {m.status.replace('_', ' ')}" if "status" in diff else f"“{m.title}” was updated"
    )
    if admin:
        notify(db, active_assignee_ids(task), type="milestone.updated",
               title=f"{task.task_code}: {summary}", task_id=task.id, actor_id=user.id)
    else:
        notify(db, active_admin_ids(db), type="milestone.updated",
               title=f"{user.full_name} — {task.task_code}: {summary}", body=m.remarks,
               task_id=task.id, actor_id=user.id, for_admin=True)
    return m


def delete_milestone(db: Session, user: User, task: Task, milestone_id: int, *, ip: str | None) -> None:
    if not _can_manage(user, task):
        raise ForbiddenError("Only the admin can delete milestones of this task.")
    _check_editable(task, user)
    m = _get(task, milestone_id)
    m.deleted_at = utcnow()
    m.updated_by_id = user.id
    _touch(task, user)
    log_activity(
        db, actor_id=user.id, action="milestone.deleted", entity_type="milestone",
        entity_id=m.id, task_id=task.id, details={"title": m.title}, ip_address=ip,
    )


def reorder(db: Session, user: User, task: Task, ids: list[int], *, ip: str | None) -> None:
    if not _can_manage(user, task):
        raise ForbiddenError("Only the admin can reorder milestones of this task.")
    _check_editable(task, user)
    current = live_milestones(task)
    if sorted(ids) != sorted(m.id for m in current):
        raise ServiceError("The list must contain every milestone of this task exactly once.")
    by_id = {m.id: m for m in current}
    for pos, mid in enumerate(ids):
        by_id[mid].position = pos
    _touch(task, user)
    log_activity(
        db, actor_id=user.id, action="milestone.reordered", entity_type="task",
        entity_id=task.id, task_id=task.id, ip_address=ip,
    )
