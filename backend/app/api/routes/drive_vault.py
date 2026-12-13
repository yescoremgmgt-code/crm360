"""v2.17: My Drive and Password Vault."""
from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import drive as dv
from app.services import vault as vt

router = APIRouter(tags=["drive", "vault"])


# ----------------------------------------------------------------------------- My Drive

@router.get("/drive/me")
def drive_me(user: CurrentUser, db: DbDep) -> dict:
    return {"drive": dv.can_use(user), "vault": vt.can_use(user), "is_boss": dv.is_boss(user),
            "disk_free_bytes": dv.disk_free() if dv.is_boss(user) else None}


@router.get("/drive")
def drive_list(request: Request, user: CurrentUser, db: DbDep, folder_id: int | None = None, owner_id: int | None = None,
               q: str | None = Query(default=None, max_length=100), trash: bool = False) -> dict:
    out = dv.listing(db, user, owner_id=owner_id, folder_id=folder_id, q=q, trash=trash, ip=client_ip(request))
    db.commit()
    return out


@router.get("/drive/folders/all")
def drive_all_folders(user: CurrentUser, db: DbDep) -> list[dict]:
    return dv.all_folders(db, user)


class FolderIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    parent_id: int | None = None


class RenameMoveIn(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    move: bool = False
    target_folder_id: int | None = None


@router.post("/drive/folders")
def drive_new_folder(payload: FolderIn, user: CurrentUser, db: DbDep) -> dict:
    f = dv.create_folder(db, user, payload.name, payload.parent_id)
    db.commit()
    return dv.folder_out(f)


@router.patch("/drive/folders/{folder_id}")
def drive_update_folder(folder_id: int, payload: RenameMoveIn, user: CurrentUser, db: DbDep) -> dict:
    f = dv.update_folder(db, user, folder_id, name=payload.name, parent_id=payload.target_folder_id, move=payload.move)
    db.commit()
    return dv.folder_out(f)


@router.patch("/drive/files/{file_id}")
def drive_update_file(file_id: int, payload: RenameMoveIn, user: CurrentUser, db: DbDep) -> dict:
    f = dv.update_file(db, user, file_id, name=payload.name, folder_id=payload.target_folder_id, move=payload.move)
    db.commit()
    return dv.file_out(f)


class ItemRef(BaseModel):
    file_id: int | None = None
    folder_id: int | None = None


@router.post("/drive/trash")
def drive_trash(payload: ItemRef, user: CurrentUser, db: DbDep) -> dict:
    dv.trash(db, user, file_id=payload.file_id, folder_id=payload.folder_id)
    db.commit()
    return {"ok": True}


@router.post("/drive/restore")
def drive_restore(payload: ItemRef, user: CurrentUser, db: DbDep) -> dict:
    dv.restore(db, user, file_id=payload.file_id, folder_id=payload.folder_id)
    db.commit()
    return {"ok": True}


@router.post("/drive/delete-forever")
def drive_delete_forever(payload: ItemRef, user: CurrentUser, db: DbDep) -> dict:
    dv.delete_forever(db, user, file_id=payload.file_id, folder_id=payload.folder_id)
    db.commit()
    return {"ok": True}


@router.post("/drive/empty-trash")
def drive_empty_trash(user: CurrentUser, db: DbDep) -> dict:
    n = dv.empty_trash(db, user)
    db.commit()
    return {"removed": n}


class UploadStart(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0)
    folder_id: int | None = None


@router.post("/drive/uploads")
def drive_upload_start(payload: UploadStart, user: CurrentUser, db: DbDep) -> dict:
    out = dv.start_upload(db, user, name=payload.name, size=payload.size, folder_id=payload.folder_id)
    db.commit()
    return out


@router.get("/drive/uploads/{upload_id}")
def drive_upload_status(upload_id: str, user: CurrentUser, db: DbDep) -> dict:
    return dv.upload_status(db, user, upload_id)


@router.put("/drive/uploads/{upload_id}")
async def drive_upload_chunk(upload_id: str, request: Request, user: CurrentUser, db: DbDep,
                             offset: int = Query(ge=0)) -> dict:
    """One piece of the file, as the raw request body (application/octet-stream)."""
    data = await request.body()
    out = dv.upload_chunk(db, user, upload_id, offset, data)
    db.commit()
    return out


@router.delete("/drive/uploads/{upload_id}")
def drive_upload_cancel(upload_id: str, user: CurrentUser, db: DbDep) -> dict:
    dv.cancel_upload(db, user, upload_id)
    db.commit()
    return {"ok": True}


@router.get("/drive/files/{file_id}/content")
def drive_download(file_id: int, request: Request, user: CurrentUser, db: DbDep, inline: bool = False):
    f, path = dv.get_file(db, user, file_id, ip=client_ip(request))
    db.commit()
    show = inline and f.content_type in dv.INLINE
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if show:
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; media-src 'self'"
    return FileResponse(path, media_type=f.content_type if show else "application/octet-stream", filename=f.name,
                        content_disposition_type="inline" if show else "attachment", headers=headers)


# ----------------------------------------------------------------------------- the Boss's controls

@router.get("/drive-vault/people")
def dv_people(user: CurrentUser, db: DbDep) -> list[dict]:
    return dv.people(db, user)


class AccessIn(BaseModel):
    drive_enabled: bool | None = None
    vault_enabled: bool | None = None
    ads_enabled: bool | None = None
    marketing_enabled: bool | None = None  # v2.39
    drive_quota_mb: int | None = Field(default=None, ge=0, le=10_000_000)


@router.patch("/drive-vault/people/{person_id}")
def dv_set_access(person_id: int, payload: AccessIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    out = dv.set_access(db, user, person_id, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return out


# ----------------------------------------------------------------------------- Password Vault

class EntryIn(BaseModel):
    title: str = Field(min_length=2, max_length=120)
    website: str | None = Field(default=None, max_length=300)
    username: str | None = Field(default=None, max_length=300)
    password: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=4000)
    owner_id: int | None = None


class ShareIn(BaseModel):
    user_id: int
    can_edit: bool = False


@router.get("/vault")
def vault_list(user: CurrentUser, db: DbDep, q: str | None = Query(default=None, max_length=100),
               scope: str = Query(default="mine", pattern="^(mine|all)$"), owner_id: int | None = None) -> dict:
    return vt.listing(db, user, q=q, owner_id=owner_id, scope=scope)


@router.get("/vault/generate")
def vault_generate(user: CurrentUser, length: int = Query(default=16, ge=10, le=64)) -> dict:
    return {"password": vt.generate(length)}


@router.post("/vault")
def vault_create(payload: EntryIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = vt.create(db, user, payload.model_dump(), ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return vt.entry_out(user, e)


@router.post("/vault/{entry_id}/reveal")
def vault_reveal(entry_id: int, request: Request, user: CurrentUser, db: DbDep,
                 action: str = Query(default="view", pattern="^(view|copy)$")) -> dict:
    out = vt.reveal(db, user, entry_id, action=action, ip=client_ip(request))
    db.commit()
    return out


@router.put("/vault/{entry_id}")
def vault_update(entry_id: int, payload: EntryIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = vt.update(db, user, entry_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return vt.entry_out(user, e)


@router.delete("/vault/{entry_id}")
def vault_delete(entry_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    vt.delete(db, user, entry_id, ip=client_ip(request))
    db.commit()
    return {"deleted": True}


@router.post("/vault/{entry_id}/share")
def vault_share(entry_id: int, payload: ShareIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = vt.share(db, user, entry_id, payload.user_id, payload.can_edit, ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return vt.entry_out(user, e)


@router.delete("/vault/{entry_id}/share/{person_id}")
def vault_unshare(entry_id: int, person_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = vt.unshare(db, user, entry_id, person_id, ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return vt.entry_out(user, e)


@router.get("/vault-log")
def vault_log(user: CurrentUser, db: DbDep, entry_id: int | None = None, limit: int = Query(default=200, ge=1, le=1000)) -> list[dict]:
    return vt.access_log(db, user, limit=limit, entry_id=entry_id)
