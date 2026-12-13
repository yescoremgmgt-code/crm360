"""The 'Result Achieved' section of a task."""
from sqlalchemy.orm import Session

from app.models import Task, TaskResult, User
from app.models.enums import TaskStatus, UserRole
from app.schemas.phase3 import ResultOut
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, ServiceError
from app.services.notifications import active_admin_ids, notify
from app.services.tasks import is_assigned, user_brief, utcnow

FIELDS = (
    "actual_result",
    "quantitative_result",
    "achievement_summary",
    "challenges_faced",
    "final_remarks",
)
LABELS = {
    "actual_result": "actual result",
    "quantitative_result": "quantitative result",
    "achievement_summary": "achievement summary",
    "challenges_faced": "challenges faced",
    "final_remarks": "final remarks",
}


def to_out(db: Session, result: TaskResult | None) -> ResultOut:
    if result is None:
        return ResultOut()
    updated_by = db.get(User, result.updated_by_id) if result.updated_by_id else None
    return ResultOut(
        **{f: getattr(result, f) for f in FIELDS},
        updated_at=result.updated_at,
        updated_by=user_brief(updated_by) if updated_by else None,
    )


def save_result(db: Session, user: User, task: Task, data: dict, *, ip: str | None) -> TaskResult:
    if task.archived_at is not None:
        raise ServiceError("This task is archived.")
    admin = user.role == UserRole.ADMIN.value
    if not admin and not is_assigned(task, user):
        raise ForbiddenError("Only the people doing this task record its result.")
    if not admin and task.status in (
        TaskStatus.COMPLETED.value, TaskStatus.CANCELLED.value, TaskStatus.UNDER_REVIEW.value
    ):
        raise ForbiddenError("The result cannot be changed while the task is under review or closed.")

    result = db.get(TaskResult, task.id)
    if result is None:
        result = TaskResult(task_id=task.id)
        db.add(result)
    changed = [f for f in FIELDS if f in data and getattr(result, f) != data[f]]
    for f in changed:
        setattr(result, f, data[f])
    if not changed:
        return result
    result.updated_by_id = user.id
    result.updated_at = utcnow()
    task.updated_by_id = user.id
    task.updated_at = utcnow()
    db.flush()

    log_activity(
        db, actor_id=user.id, action="task.result_updated", entity_type="task",
        entity_id=task.id, task_id=task.id, details={"fields": changed}, ip_address=ip,
    )
    if not admin:
        notify(
            db, active_admin_ids(db), type="task.result_updated",
            title=f"{user.full_name} updated the result of {task.task_code}",
            body="Changed: " + ", ".join(LABELS[f] for f in changed),
            task_id=task.id, actor_id=user.id, for_admin=True,
        )
    return result
