"""Milestones, Result Achieved and attachments of a task."""
from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, DbDep, client_ip
from app.models import TaskAttachment
from app.models.enums import AttachmentCategory
from app.schemas.phase3 import (
    AttachmentOut,
    MilestoneCreate,
    MilestoneOut,
    MilestoneReorder,
    MilestoneUpdate,
    ResultIn,
    ResultOut,
)
from app.services import attachments as att_svc
from app.services import milestones as ms_svc
from app.services import results as res_svc
from app.services.errors import NotFoundError
from app.services.tasks import get_task_for_user

router = APIRouter(tags=["task details"])


def _milestones(db, user, task_id: int) -> list[MilestoneOut]:
    db.expire_all()
    task = get_task_for_user(db, user, task_id)
    return [ms_svc.to_out(m) for m in ms_svc.live_milestones(task)]


# ----------------------------------------------------------------------------- milestones


@router.get("/tasks/{task_id}/milestones", response_model=list[MilestoneOut])
def list_milestones(task_id: int, user: CurrentUser, db: DbDep):
    task = get_task_for_user(db, user, task_id)
    return [ms_svc.to_out(m) for m in ms_svc.live_milestones(task)]


@router.post("/tasks/{task_id}/milestones", response_model=list[MilestoneOut], status_code=201)
def add_milestone(task_id: int, payload: MilestoneCreate, request: Request, user: CurrentUser, db: DbDep):
    task = get_task_for_user(db, user, task_id)
    ms_svc.add_milestone(
        db, user, task, title=payload.title, description=payload.description,
        assignee_id=payload.assignee_id, target_date=payload.target_date, ip=client_ip(request),
    )
    db.commit()
    return _milestones(db, user, task_id)


@router.patch("/tasks/{task_id}/milestones/{milestone_id}", response_model=list[MilestoneOut])
def update_milestone(
    task_id: int, milestone_id: int, payload: MilestoneUpdate, request: Request,
    user: CurrentUser, db: DbDep,
):
    task = get_task_for_user(db, user, task_id)
    ms_svc.update_milestone(
        db, user, task, milestone_id, payload.model_dump(exclude_unset=True), ip=client_ip(request)
    )
    db.commit()
    return _milestones(db, user, task_id)


@router.delete("/tasks/{task_id}/milestones/{milestone_id}", response_model=list[MilestoneOut])
def delete_milestone(task_id: int, milestone_id: int, request: Request, user: CurrentUser, db: DbDep):
    task = get_task_for_user(db, user, task_id)
    ms_svc.delete_milestone(db, user, task, milestone_id, ip=client_ip(request))
    db.commit()
    return _milestones(db, user, task_id)


@router.post("/tasks/{task_id}/milestones/reorder", response_model=list[MilestoneOut])
def reorder_milestones(task_id: int, payload: MilestoneReorder, request: Request, user: CurrentUser, db: DbDep):
    task = get_task_for_user(db, user, task_id)
    ms_svc.reorder(db, user, task, payload.ids, ip=client_ip(request))
    db.commit()
    return _milestones(db, user, task_id)


# ----------------------------------------------------------------------------- result achieved


@router.get("/tasks/{task_id}/result", response_model=ResultOut)
def get_result(task_id: int, user: CurrentUser, db: DbDep):
    from app.models import TaskResult

    get_task_for_user(db, user, task_id)
    return res_svc.to_out(db, db.get(TaskResult, task_id))


@router.put("/tasks/{task_id}/result", response_model=ResultOut)
def save_result(task_id: int, payload: ResultIn, request: Request, user: CurrentUser, db: DbDep):
    task = get_task_for_user(db, user, task_id)
    result = res_svc.save_result(db, user, task, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    db.refresh(result)
    return res_svc.to_out(db, result)


# ----------------------------------------------------------------------------- attachments


@router.get("/tasks/{task_id}/attachments", response_model=list[AttachmentOut])
def list_attachments(task_id: int, user: CurrentUser, db: DbDep):
    from sqlalchemy import select

    get_task_for_user(db, user, task_id)
    rows = db.scalars(
        select(TaskAttachment)
        .where(TaskAttachment.task_id == task_id, TaskAttachment.deleted_at.is_(None))
        .order_by(TaskAttachment.created_at.desc(), TaskAttachment.id.desc())
    ).all()
    return [att_svc.to_out(a) for a in rows]


@router.post("/tasks/{task_id}/attachments", response_model=AttachmentOut, status_code=status.HTTP_201_CREATED)
async def upload_attachment(
    task_id: int,
    request: Request,
    user: CurrentUser,
    db: DbDep,
    file: UploadFile = File(...),
    category: AttachmentCategory = Form(default=AttachmentCategory.GENERAL),
):
    task = get_task_for_user(db, user, task_id)
    try:
        att = await att_svc.save_upload(db, user, task, file, category, ip=client_ip(request))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        await file.close()
    return att_svc.to_out(att)


def _attachment_for_user(db, user, attachment_id: int):
    att = att_svc.get_attachment(db, attachment_id)
    task = get_task_for_user(db, user, att.task_id)  # raises NotFound if no access
    return att, task


@router.get("/attachments/{attachment_id}/download")
def download_attachment(attachment_id: int, user: CurrentUser, db: DbDep):
    att, _ = _attachment_for_user(db, user, attachment_id)
    path = att_svc.file_path(att)
    if not path.is_file():
        raise NotFoundError("The file is missing from storage. Restore it from a backup.")
    return FileResponse(
        path,
        media_type=att.content_type,
        filename=att.original_filename,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.delete("/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_attachment(attachment_id: int, request: Request, user: CurrentUser, db: DbDep):
    from fastapi import Response

    att, task = _attachment_for_user(db, user, attachment_id)
    att_svc.delete_attachment(db, user, task, att, ip=client_ip(request))
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
