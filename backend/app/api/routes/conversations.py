"""Task conversations (REST). Live updates are pushed over /api/ws."""
from fastapi import APIRouter, Query, Request

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip
from app.schemas.conversations import (
    ConversationSummary,
    MessageEdit,
    MessageIn,
    MessageOut,
    ReadIn,
    RevisionOut,
    SearchHit,
    ThreadOut,
)
from app.services import conversations as svc
from app.services.tasks import get_task_for_user
from app.websocket.hub import hub

router = APIRouter(tags=["conversations"])


def _push(db, task, event: str, payload: dict) -> None:
    hub.publish({"type": event, "task_id": task.id, **payload}, svc.audience(db, task))


def _message_for_user(db, user, comment_id: int):
    c = svc.load_message(db, comment_id)
    task = get_task_for_user(db, user, c.task_id)  # 404 if no access
    return c, task


@router.get("/tasks/{task_id}/comments", response_model=ThreadOut)
def get_thread(
    task_id: int,
    user: CurrentUser,
    db: DbDep,
    before_id: int | None = Query(default=None, ge=1),
    after_id: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    task = get_task_for_user(db, user, task_id)
    items, has_more = svc.thread(db, task, before_id=before_id, after_id=after_id, limit=limit)
    return ThreadOut(items=[svc.to_out(c) for c in items], has_more=has_more, reads=svc.read_states(db, task))


@router.post("/tasks/{task_id}/comments", response_model=MessageOut, status_code=201)
def post_message(task_id: int, payload: MessageIn, request: Request, user: CurrentUser, db: DbDep):
    task = get_task_for_user(db, user, task_id)
    c = svc.post_message(
        db, user, task, payload.body, payload.parent_id, payload.attachment_ids, ip=client_ip(request),
        drive_file_ids=payload.drive_file_ids,
    )
    db.commit()
    db.expire_all()
    task = get_task_for_user(db, user, task_id)
    out = svc.to_out(svc.load_message(db, c.id))
    _push(db, task, "message.created", {"message": out.model_dump(mode="json")})
    _push(db, task, "read", {"user_id": user.id, "last_read_comment_id": c.id})
    hub.publish({"type": "notification"}, svc.audience(db, task) - {user.id})
    return out


@router.patch("/comments/{comment_id}", response_model=MessageOut)
def edit_message(comment_id: int, payload: MessageEdit, request: Request, user: CurrentUser, db: DbDep):
    c, task = _message_for_user(db, user, comment_id)
    svc.edit_message(db, user, task, c, payload.body, ip=client_ip(request))
    db.commit()
    db.expire_all()
    out = svc.to_out(svc.load_message(db, comment_id))
    _push(db, task, "message.updated", {"message": out.model_dump(mode="json")})
    return out


@router.delete("/comments/{comment_id}", response_model=MessageOut)
def delete_message(comment_id: int, request: Request, user: CurrentUser, db: DbDep):
    c, task = _message_for_user(db, user, comment_id)
    svc.delete_message(db, user, task, c, ip=client_ip(request))
    db.commit()
    db.expire_all()
    out = svc.to_out(svc.load_message(db, comment_id))
    _push(db, task, "message.updated", {"message": out.model_dump(mode="json")})
    return out


@router.get("/comments/{comment_id}/revisions", response_model=list[RevisionOut])
def message_revisions(comment_id: int, admin: AdminUser, db: DbDep):
    """Audit trail of edits and deletions — admin only."""
    c, _ = _message_for_user(db, admin, comment_id)
    return svc.revisions(db, c)


@router.post("/tasks/{task_id}/comments/read", status_code=204)
def mark_read(task_id: int, payload: ReadIn, user: CurrentUser, db: DbDep):
    from fastapi import Response

    task = get_task_for_user(db, user, task_id)
    if svc.mark_read(db, user, task, payload.last_read_comment_id):
        db.commit()
        _push(db, task, "read", {"user_id": user.id, "last_read_comment_id": payload.last_read_comment_id})
    return Response(status_code=204)


@router.get("/tasks/{task_id}/comments/search", response_model=list[SearchHit])
def search_messages(task_id: int, user: CurrentUser, db: DbDep, q: str = Query(min_length=2, max_length=100)):
    task = get_task_for_user(db, user, task_id)
    return svc.search(db, task, q)


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    user: CurrentUser,
    db: DbDep,
    assignee_id: int | None = None,
    awaiting: bool = False,
):
    return svc.conversations(db, user, assignee_id=assignee_id, awaiting_only=awaiting)


@router.get("/conversations/unread-count")
def unread_total(user: CurrentUser, db: DbDep):
    return {"unread": sum(c.unread for c in svc.conversations(db, user))}



# ----------------------------------------------------------------------------- v2.21: My Drive files in chat

@router.get("/tasks/{task_id}/drive-picker")
def drive_picker(task_id: int, user: CurrentUser, db: DbDep, q: str | None = None) -> list[dict]:
    """Your own Drive files (newest first) to share in this task's chat."""
    from sqlalchemy import func, select

    from app.models import DriveFile
    from app.services import drive as dv
    from app.services.errors import ForbiddenError

    get_task_for_user(db, user, task_id)
    if not dv.can_use(user):
        raise ForbiddenError("My Drive isn't switched on for you.")
    stmt = select(DriveFile).where(DriveFile.owner_id == user.id, DriveFile.deleted_at.is_(None))
    if q and q.strip():
        stmt = stmt.where(func.lower(DriveFile.name).like(f"%{q.strip().lower()[:100]}%"))
    rows = db.scalars(stmt.order_by(DriveFile.created_at.desc()).limit(60)).all()
    return [{"id": f.id, "name": f.name, "size_bytes": f.size_bytes, "content_type": f.content_type,
             "created_at": f.created_at.isoformat()} for f in rows]


@router.get("/tasks/{task_id}/drive-files/{share_id}/content")
def drive_share_content(task_id: int, share_id: int, request: Request, user: CurrentUser, db: DbDep,
                        inline: bool = False):
    """Open or download a Drive file shared in this task's chat. Anyone who can read the chat may."""
    from fastapi.responses import FileResponse

    from app.models import TaskComment, TaskDriveShare
    from app.services import drive as dv
    from app.services.activity import log_activity
    from app.services.errors import NotFoundError

    task = get_task_for_user(db, user, task_id)  # 404 if you can't see this task
    sh = db.get(TaskDriveShare, share_id)
    if sh is None or sh.task_id != task.id:
        raise NotFoundError("File not found.")
    c = db.get(TaskComment, sh.comment_id)
    if c is None or c.deleted_at is not None:
        raise NotFoundError("This message was deleted.")
    f = sh.file
    if f is None or f.deleted_at is not None:
        raise NotFoundError("The owner has removed this file from their Drive.")
    path = dv.root() / str(f.owner_id) / f.stored_filename
    if not path.exists():
        raise NotFoundError("The file is missing on the server.")
    # Log each open / download (not every chunk of a playing video: Range requests after the first are skipped)
    rng = request.headers.get("range", "")
    if not rng or rng.startswith("bytes=0-"):
        log_activity(db, actor_id=user.id, action="drive.shared_opened" if inline else "drive.shared_downloaded",
                     entity_type="user", entity_id=f.owner_id, task_id=task.id,
                     details={"file": f.name, "file_id": f.id, "share_id": sh.id}, ip_address=client_ip(request))
        db.commit()
    show = inline and f.content_type in dv.INLINE
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if show:
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; media-src 'self'"
    return FileResponse(path, media_type=f.content_type if show else "application/octet-stream", filename=f.name,
                        content_disposition_type="inline" if show else "attachment", headers=headers)
