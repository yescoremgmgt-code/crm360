"""Review workflow: employee submits -> boss approves / requests revision / rejects.

Tasks an employee assigned to someone else are approved in two steps (v2.2):
  1. the assigner approves (or asks for a revision / rejects) -> review_stage 'assigner'
  2. then the Boss gives the final approval                    -> review_stage 'boss'
  The task is Completed only after the Boss approves. The Boss can still decide at step 1
  (full control); approving early is recorded as an override. If the assigner is deactivated,
  or submitted the work themselves, the submission goes straight to the Boss.

Rules
  * Only someone assigned to the task can submit it, and only from In Progress or
    Revision Required.
  * Only the admin can review, and never their own submission (also enforced by a
    database constraint).
  * Approve      -> task Completed (official completion date set).
  * Revision     -> task Revision Required; the employee updates and resubmits.
  * Reject       -> task In Progress; the submission is turned down without a
                    formal revision request (e.g. wrong deliverable).
  * Every submission and decision is kept in task_approvals (history) and in the
    activity log.
"""
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Task, TaskApproval, TaskAssignee, TaskAttachment, TaskResult, User
from app.models.enums import ApprovalDecision, TaskStatus, UserRole
from app.schemas.approvals import ApprovalOut, PendingApproval
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, ServiceError
from app.services.notifications import active_admin_ids, notify
from app.services.tasks import (
    active_assignee_ids,
    compute_progress,
    is_assigned,
    is_overdue,
    today,
    user_brief,
    utcnow,
)

S = TaskStatus
SUBMITTABLE = {S.IN_PROGRESS.value, S.REVISION_REQUIRED.value}

DECISION_STATUS = {
    ApprovalDecision.APPROVED.value: S.COMPLETED.value,
    ApprovalDecision.REVISION_REQUESTED.value: S.REVISION_REQUIRED.value,
    ApprovalDecision.REJECTED.value: S.IN_PROGRESS.value,
}


def pending_for(db: Session, task_id: int) -> TaskApproval | None:
    return db.scalar(
        select(TaskApproval).where(
            TaskApproval.task_id == task_id,
            TaskApproval.decision == ApprovalDecision.PENDING.value,
        )
    )


def to_out(a: TaskApproval) -> ApprovalOut:
    return ApprovalOut(
        review_stage=a.review_stage,
        assigner=user_brief(a.assigner) if a.assigner_id and a.assigner else None,
        assigner_approved_at=a.assigner_approved_at,
        assigner_note=a.assigner_note,
        boss_override=a.boss_override,
        id=a.id,
        submitted_by=user_brief(a.submitted_by),
        submitted_at=a.submitted_at,
        submission_note=a.submission_note,
        decision=a.decision,
        reviewer=user_brief(a.reviewer) if a.reviewer else None,
        review_note=a.review_note,
        reviewed_at=a.reviewed_at,
    )


def history(db: Session, task_id: int) -> list[TaskApproval]:
    return list(
        db.scalars(
            select(TaskApproval)
            .where(TaskApproval.task_id == task_id)
            .options(selectinload(TaskApproval.submitted_by), selectinload(TaskApproval.reviewer),
                     selectinload(TaskApproval.assigner))
            .order_by(TaskApproval.submitted_at.desc(), TaskApproval.id.desc())
        )
    )


def submit(db: Session, user: User, task: Task, note: str | None, *, ip: str | None) -> TaskApproval:
    if user.role == UserRole.ADMIN.value:
        raise ForbiddenError("Only an assigned employee submits a task for review.")
    if not is_assigned(task, user):
        raise ForbiddenError("You are not assigned to this task.")
    if task.archived_at is not None:
        raise ServiceError("This task is archived.")
    if task.status == S.UNDER_REVIEW.value:
        raise ServiceError("This task is already waiting for review.")
    if task.status not in SUBMITTABLE:
        raise ServiceError("Start the task (In Progress) before submitting it for review.")

    now = utcnow()
    approval = TaskApproval(
        task_id=task.id,
        submitted_by_id=user.id,
        submitted_at=now,
        submission_note=note,
        decision=ApprovalDecision.PENDING.value,
    )
    approval.submitted_by = user
    assigner = db.get(User, task.assigner_id) if task.assigner_id else None
    two_step = assigner is not None and assigner.is_active and assigner.deleted_at is None and assigner.id != user.id
    if two_step:
        approval.assigner_id = assigner.id
        approval.review_stage = "assigner"
    db.add(approval)
    old = task.status
    task.status = S.UNDER_REVIEW.value
    task.submitted_at = now
    task.updated_by_id = user.id
    task.updated_at = now
    db.flush()

    log_activity(
        db, actor_id=user.id, action="task.submitted", entity_type="approval", entity_id=approval.id,
        task_id=task.id, details={"from": old, "note": note}, ip_address=ip,
    )
    if two_step:
        notify(
            db, [assigner.id], type="task.submitted",
            title=f"{user.full_name} submitted {task.task_code} for your approval",
            body=note or task.title, task_id=task.id, actor_id=user.id,
        )
    notify(
        db, active_admin_ids(db), type="task.submitted",
        title=(f"{user.full_name} submitted {task.task_code} — waiting for {assigner.full_name}'s approval first"
               if two_step else f"{user.full_name} submitted {task.task_code} for approval"),
        body=note or task.title, task_id=task.id, actor_id=user.id, for_admin=True,
    )
    return approval


def review(
    db: Session, admin: User, task: Task, decision: str, note: str | None, *, ip: str | None
) -> TaskApproval:
    if task.archived_at is not None:
        raise ServiceError("This task is archived.")
    approval = pending_for(db, task.id)
    if approval is None or task.status != S.UNDER_REVIEW.value:
        raise ServiceError("There is no submission waiting for review on this task.")
    if approval.submitted_by_id == admin.id:
        raise ForbiddenError("You cannot review your own submission.")
    is_boss = admin.role == UserRole.ADMIN.value
    if not is_boss:
        if approval.review_stage != "assigner" or approval.assigner_id != admin.id:
            if approval.assigner_id == admin.id:
                raise ForbiddenError("You already approved this. It's waiting for the Boss's final approval.")
            raise ForbiddenError("Only the Boss, or the person who assigned this task, can review it.")
        if decision == ApprovalDecision.APPROVED.value:
            return _assigner_approves(db, admin, task, approval, note, ip=ip)
    elif decision == ApprovalDecision.APPROVED.value and approval.review_stage == "assigner":
        approval.boss_override = True  # Boss approved without waiting for the assigner

    now = utcnow()
    approval.decision = decision
    approval.reviewer_id = admin.id
    approval.reviewer = admin
    approval.review_note = note
    approval.reviewed_at = now

    task.status = DECISION_STATUS[decision]
    task.completed_at = now if decision == ApprovalDecision.APPROVED.value else None
    task.updated_by_id = admin.id
    task.updated_at = now

    action = {
        ApprovalDecision.APPROVED.value: "task.approved",
        ApprovalDecision.REVISION_REQUESTED.value: "task.revision_requested",
        ApprovalDecision.REJECTED.value: "task.rejected",
    }[decision]
    log_activity(
        db, actor_id=admin.id, action=action, entity_type="approval", entity_id=approval.id,
        task_id=task.id, details={"note": note, "submitted_by": approval.submitted_by_id,
                                  "stage": "assigner" if not is_boss else "boss",
                                  "override": approval.boss_override}, ip_address=ip,
    )
    title = {
        "task.approved": f"{task.task_code} approved — well done",
        "task.revision_requested": f"Revision requested on {task.task_code}",
        "task.rejected": f"Submission for {task.task_code} was not accepted",
    }[action]
    if not is_boss:
        title = title.replace(" — well done", "") + f" by {admin.full_name}"
    notify(db, active_assignee_ids(task), type=action, title=title, body=note, task_id=task.id, actor_id=admin.id)
    # Keep the other side informed: the assigner hears the Boss's decision, the Boss hears the assigner's.
    if is_boss and approval.assigner_id and approval.assigner_id not in active_assignee_ids(task):
        notify(db, [approval.assigner_id], type=action, title=f"Boss decided on {task.task_code}: {action.split('.')[1].replace('_', ' ')}",
               body=note, task_id=task.id, actor_id=admin.id)
    if not is_boss:
        notify(db, active_admin_ids(db), type=action,
               title=f"{admin.full_name} sent {task.task_code} back: {action.split('.')[1].replace('_', ' ')}",
               body=note, task_id=task.id, actor_id=admin.id, for_admin=True)
    return approval


def _assigner_approves(db: Session, assigner: User, task: Task, approval: TaskApproval, note: str | None,
                       *, ip: str | None) -> TaskApproval:
    """Step 1 of 2: the assigner approves; the task stays Under Review until the Boss approves."""
    now = utcnow()
    approval.assigner_approved_at = now
    approval.assigner_note = note
    approval.review_stage = "boss"
    task.updated_by_id = assigner.id
    task.updated_at = now
    db.flush()
    log_activity(
        db, actor_id=assigner.id, action="task.assigner_approved", entity_type="approval", entity_id=approval.id,
        task_id=task.id, details={"note": note, "submitted_by": approval.submitted_by_id}, ip_address=ip,
    )
    notify(db, active_admin_ids(db), type="task.submitted",
           title=f"{assigner.full_name} approved {task.task_code} — needs your final approval",
           body=note or task.title, task_id=task.id, actor_id=assigner.id, for_admin=True)
    notify(db, [u for u in active_assignee_ids(task) if u != assigner.id], type="task.assigner_approved",
           title=f"{assigner.full_name} approved {task.task_code}. Waiting for the Boss's final approval.",
           body=note, task_id=task.id, actor_id=assigner.id)
    return approval


def pending_list(db: Session, user: User | None = None) -> list[PendingApproval]:
    """Boss: every open submission. Employee: submissions waiting for them as the assigner."""
    on = today()
    conds = [TaskApproval.decision == ApprovalDecision.PENDING.value, Task.archived_at.is_(None)]
    if user is not None and user.role != UserRole.ADMIN.value:
        conds += [TaskApproval.review_stage == "assigner", TaskApproval.assigner_id == user.id]
    rows = db.scalars(
        select(TaskApproval)
        .join(Task, Task.id == TaskApproval.task_id)
        .where(*conds)
        .options(selectinload(TaskApproval.submitted_by), selectinload(TaskApproval.assigner))
        .order_by(TaskApproval.submitted_at)
    ).all()
    if not rows:
        return []
    task_ids = [a.task_id for a in rows]
    tasks = {
        t.id: t
        for t in db.scalars(
            select(Task).where(Task.id.in_(task_ids)).options(
                selectinload(Task.milestones), selectinload(Task.assignees).selectinload(TaskAssignee.user)
            )
        )
    }
    files = dict(
        db.execute(
            select(TaskAttachment.task_id, func.count(TaskAttachment.id))
            .where(TaskAttachment.task_id.in_(task_ids), TaskAttachment.deleted_at.is_(None))
            .group_by(TaskAttachment.task_id)
        ).all()
    )
    results = {
        r.task_id: r for r in db.scalars(select(TaskResult).where(TaskResult.task_id.in_(task_ids)))
    }
    previous = dict(
        db.execute(
            select(TaskApproval.task_id, func.count(TaskApproval.id))
            .where(TaskApproval.task_id.in_(task_ids), TaskApproval.decision != ApprovalDecision.PENDING.value)
            .group_by(TaskApproval.task_id)
        ).all()
    )

    out = []
    for a in rows:
        t = tasks[a.task_id]
        progress, total, done = compute_progress(t)
        r = results.get(t.id)
        out.append(
            PendingApproval(
                approval_id=a.id,
                task_id=t.id,
                task_code=t.task_code,
                title=t.title,
                priority=t.priority,
                due_date=t.due_date,
                is_overdue=is_overdue(t, on),
                progress=progress,
                milestones_total=total,
                milestones_completed=done,
                has_result=bool(r and (r.actual_result or r.quantitative_result or r.achievement_summary)),
                attachments=files.get(t.id, 0),
                submitted_by=user_brief(a.submitted_by),
                submitted_at=a.submitted_at,
                submission_note=a.submission_note,
                previous_submissions=previous.get(t.id, 0),
                review_stage=a.review_stage,
                assigner=user_brief(a.assigner) if a.assigner_id and a.assigner else None,
                assigner_approved_at=a.assigner_approved_at,
                assigner_note=a.assigner_note,
            )
        )
    return out
