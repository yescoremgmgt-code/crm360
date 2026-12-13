from fastapi import APIRouter, Request

from app.api.deps import CurrentUser, DbDep, client_ip
from app.schemas.approvals import ApprovalOut, PendingApproval, ReviewIn, SubmitIn
from app.schemas.task import TaskOut
from app.services import approvals as svc
from app.services import tasks as task_svc

router = APIRouter(tags=["approvals"])


def _fresh(db, user, task_id: int) -> TaskOut:
    db.expire_all()
    return task_svc.to_out(task_svc.get_task_for_user(db, user, task_id))


@router.post("/tasks/{task_id}/submit", response_model=TaskOut)
def submit_task(task_id: int, payload: SubmitIn, request: Request, user: CurrentUser, db: DbDep):
    task = task_svc.get_task_for_user(db, user, task_id)
    svc.submit(db, user, task, payload.note, ip=client_ip(request))
    db.commit()
    return _fresh(db, user, task_id)


@router.post("/tasks/{task_id}/review", response_model=TaskOut)
def review_task(task_id: int, payload: ReviewIn, request: Request, admin: CurrentUser, db: DbDep):
    """The Boss reviews any submission; an employee reviews (step 1) a task they assigned."""
    task = task_svc.get_task_for_user(db, admin, task_id)
    svc.review(db, admin, task, payload.decision, payload.note, ip=client_ip(request))
    db.commit()
    return _fresh(db, admin, task_id)


@router.get("/tasks/{task_id}/approvals", response_model=list[ApprovalOut])
def approval_history(task_id: int, user: CurrentUser, db: DbDep):
    task_svc.get_task_for_user(db, user, task_id)  # access check
    return [svc.to_out(a) for a in svc.history(db, task_id)]


@router.get("/approvals/pending", response_model=list[PendingApproval])
def pending_approvals(user: CurrentUser, db: DbDep):
    return svc.pending_list(db, user)
