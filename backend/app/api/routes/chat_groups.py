"""v2.30: group chats made by the Boss."""
from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import chat_groups as svc

router = APIRouter(tags=["groups"])


def _publish(db, group_id: int, data: dict) -> None:
    from app.websocket.hub import hub

    hub.publish({"group_id": group_id, **data}, svc.audience(db, group_id))


class GroupIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    color: str | None = Field(default=None, max_length=12)
    priority: str = Field(default="normal", max_length=10)
    confidential: bool = False
    member_ids: list[int] | None = Field(default=None, max_length=200)


@router.get("/groups")
def groups(user: CurrentUser, db: DbDep) -> list[dict]:
    return svc.list_groups(db, user)


@router.get("/groups/unread")
def groups_unread(user: CurrentUser, db: DbDep) -> dict:
    return {"unread": svc.unread_total(db, user)}


@router.post("/groups", status_code=201)
def create_group(payload: GroupIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    g = svc.create_group(db, user, payload.model_dump(exclude={"member_ids"}), payload.member_ids or [],
                         ip=client_ip(request))
    db.commit()
    return {"id": g.id}


@router.put("/groups/{group_id}")
def update_group(group_id: int, payload: GroupIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    g = svc.update_group(db, user, group_id, payload.model_dump(exclude={"member_ids"}), payload.member_ids,
                         ip=client_ip(request))
    db.commit()
    _publish(db, g.id, {"type": "group.changed"})
    return {"id": g.id}


@router.post("/groups/{group_id}/close")
def close_group(group_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    g = svc.close_group(db, user, group_id, ip=client_ip(request))
    db.commit()
    _publish(db, g.id, {"type": "group.changed"})
    return {"id": g.id}


@router.get("/groups/{group_id}/messages")
def messages(group_id: int, user: CurrentUser, db: DbDep, before_id: int | None = None, after_id: int | None = None,
             q: str | None = Query(default=None, max_length=100)) -> dict:
    return svc.thread(db, user, group_id, before_id=before_id, after_id=after_id, q=q)


@router.post("/groups/{group_id}/messages")
async def post_message(
    group_id: int, request: Request, user: CurrentUser, db: DbDep,
    body: str = Form(default="", max_length=4000), parent_id: int | None = Form(default=None),
    drive_file_ids: str | None = Form(default=None, max_length=500),
    files: list[UploadFile] = File(default=[]),
) -> dict:
    ids = [int(x) for x in (drive_file_ids or "").split(",") if x.strip().isdigit()]
    msg = await svc.post(db, user, group_id, body, parent_id=parent_id, uploads=files, drive_file_ids=ids,
                         ip=client_ip(request))
    db.commit()
    out = svc.message_out(msg, group_id)
    _publish(db, group_id, {"type": "group.message", "message": out})
    return out


class EditIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


@router.put("/groups/{group_id}/messages/{message_id}")
def edit_message(group_id: int, message_id: int, payload: EditIn, user: CurrentUser, db: DbDep) -> dict:
    msg = svc.edit(db, user, group_id, message_id, payload.body)
    db.commit()
    out = svc.message_out(msg, group_id)
    _publish(db, group_id, {"type": "group.message", "message": out})
    return out


@router.delete("/groups/{group_id}/messages/{message_id}")
def delete_message(group_id: int, message_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    msg = svc.delete(db, user, group_id, message_id, ip=client_ip(request))
    db.commit()
    out = svc.message_out(msg, group_id)
    _publish(db, group_id, {"type": "group.message", "message": out})
    return out


class ReadIn(BaseModel):
    last_id: int = Field(ge=0)


@router.post("/groups/{group_id}/read")
def read(group_id: int, payload: ReadIn, user: CurrentUser, db: DbDep) -> dict:
    last = svc.mark_read(db, user, group_id, payload.last_id)
    db.commit()
    if last:
        _publish(db, group_id, {"type": "group.read", "user_id": user.id, "last_read_id": last})
    return {"last_read_id": last}


@router.get("/groups/{group_id}/files/{file_id}")
def group_file(group_id: int, file_id: int, request: Request, user: CurrentUser, db: DbDep, download: bool = False):
    path, f = svc.file_path(db, user, group_id, file_id, download=download, ip=client_ip(request))
    db.commit()
    show = not download and f.content_type in svc.INLINE
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if show:
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; media-src 'self'"
    return FileResponse(path, media_type=f.content_type if show else "application/octet-stream",
                        filename=f.original_filename, content_disposition_type="inline" if show else "attachment",
                        headers=headers)


@router.get("/groups/{group_id}/drive-picker")
def drive_picker(group_id: int, user: CurrentUser, db: DbDep, q: str | None = Query(default=None, max_length=100)) -> list[dict]:
    """Your own Drive files to share in this group."""
    from sqlalchemy import func, select

    from app.models import DriveFile
    from app.services import drive as dv
    from app.services.errors import ForbiddenError

    svc._require_access(db, user, group_id)
    if not dv.can_use(user):
        raise ForbiddenError("My Drive isn't switched on for you.")
    stmt = select(DriveFile).where(DriveFile.owner_id == user.id, DriveFile.deleted_at.is_(None))
    if q and q.strip():
        stmt = stmt.where(func.lower(DriveFile.name).like(f"%{q.strip().lower()}%"))
    rows = db.scalars(stmt.order_by(DriveFile.created_at.desc()).limit(60)).all()
    return [{"id": f.id, "name": f.name, "size_bytes": f.size_bytes, "content_type": f.content_type,
             "created_at": f.created_at.isoformat()} for f in rows]
