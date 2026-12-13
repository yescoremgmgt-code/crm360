"""v2.17: My Drive — each person's own file storage on the office server.

- Who: the Boss always; anyone else only when the Boss switches "My Drive" on for them (users.drive_enabled).
- Storage limit per person (users.drive_quota_mb, default 2 GB). Files in Trash still count until removed.
- Any file size: big files (reels) come in pieces of CHUNK bytes — Cloudflare's free plan refuses single uploads
  over 100 MB. An upload can continue after a dropped connection (the server says how much it already has).
- Program files (.exe, .bat …) are refused. Previews in the browser only for images, video, audio and PDF;
  everything else downloads.
- Deleting moves to Trash; Trash is emptied automatically after 30 days, or by "Delete forever".
- The Boss can open, view and download anyone's drive (read-only); each time is in the Activity Log.
"""
from __future__ import annotations

import hashlib
import mimetypes
import secrets
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import DriveFile, DriveFolder, DriveUpload, User
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

CHUNK = 16 * 1024 * 1024  # 16 MB per piece (under the 40 MB web limit and Cloudflare's 100 MB)
TRASH_DAYS = 30
BLOCKED = {"exe", "msi", "bat", "cmd", "com", "scr", "ps1", "psm1", "vbs", "vbe", "jse", "wsf", "wsh", "dll", "sys",
           "cpl", "lnk", "hta", "reg", "pif", "msc", "jar", "gadget", "inf"}
INLINE = {"image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf", "video/mp4", "video/webm",
          "video/quicktime", "audio/mpeg", "audio/mp4", "audio/ogg", "audio/wav", "text/plain"}
mimetypes.add_type("video/quicktime", ".mov")
mimetypes.add_type("image/webp", ".webp")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_boss(user: User) -> bool:
    return getattr(user.role, "value", user.role) == "admin"


def can_use(user: User) -> bool:
    return is_boss(user) or bool(user.drive_enabled)


def root() -> Path:
    return Path(get_settings().storage_dir) / "drive"


def owner_dir(owner_id: int) -> Path:
    d = root() / str(owner_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _owner(db: Session, user: User, owner_id: int | None, *, write: bool) -> User:
    """Whose drive: your own, or (Boss only, read-only) someone else's."""
    if not can_use(user):
        raise ForbiddenError("My Drive isn't switched on for you. Ask the Boss.")
    if owner_id in (None, user.id):
        return user
    if not is_boss(user):
        raise ForbiddenError("You can only open your own drive.")
    if write:
        raise ForbiddenError("Other people's drives are view-only.")
    other = db.get(User, owner_id)
    if other is None:
        raise NotFoundError("Person not found.")
    return other


def clean_name(name: str, *, limit: int = 255) -> str:
    n = " ".join((name or "").replace("/", "-").replace("\\", "-").replace("\x00", "").split()).strip(" .")
    if not n:
        raise ServiceError("Give it a name.", field="name")
    return n[:limit]


def ext_of(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def check_type(name: str) -> None:
    if ext_of(name) in BLOCKED:
        raise ServiceError(f"Program files (.{ext_of(name)}) can't be stored in the drive, for safety. Put it in a "
                           "ZIP if it must be kept.", field="file")


def used_bytes(db: Session, owner_id: int) -> int:
    return int(db.scalar(select(func.coalesce(func.sum(DriveFile.size_bytes), 0))
                         .where(DriveFile.owner_id == owner_id)) or 0)


def quota_bytes(owner: User) -> int:
    return int(owner.drive_quota_mb) * 1024 * 1024


def usage(db: Session, owner: User) -> dict:
    used = used_bytes(db, owner.id)
    trash = int(db.scalar(select(func.coalesce(func.sum(DriveFile.size_bytes), 0))
                          .where(DriveFile.owner_id == owner.id, DriveFile.deleted_at.is_not(None))) or 0)
    return {"used_bytes": used, "trash_bytes": trash, "quota_bytes": quota_bytes(owner)}


def _folder(db: Session, owner_id: int, folder_id: int | None, *, allow_trashed: bool = False) -> DriveFolder | None:
    if folder_id is None:
        return None
    f = db.get(DriveFolder, folder_id)
    if f is None or f.owner_id != owner_id or (f.deleted_at is not None and not allow_trashed):
        raise NotFoundError("Folder not found.")
    return f


def _in_trash(db: Session, folder: DriveFolder | None) -> bool:
    """True when the folder or any folder above it is in Trash."""
    seen = 0
    while folder is not None and seen < 100:
        if folder.deleted_at is not None:
            return True
        folder = db.get(DriveFolder, folder.parent_id) if folder.parent_id else None
        seen += 1
    return False


def _breadcrumb(db: Session, folder: DriveFolder | None) -> list[dict]:
    out = []
    while folder is not None and len(out) < 100:
        out.insert(0, {"id": folder.id, "name": folder.name})
        folder = db.get(DriveFolder, folder.parent_id) if folder.parent_id else None
    return out


def file_out(f: DriveFile) -> dict:
    return {"id": f.id, "name": f.name, "folder_id": f.folder_id, "size_bytes": f.size_bytes,
            "content_type": f.content_type, "preview": f.content_type in INLINE, "created_at": f.created_at,
            "updated_at": f.updated_at, "deleted_at": f.deleted_at}


def folder_out(f: DriveFolder) -> dict:
    return {"id": f.id, "name": f.name, "parent_id": f.parent_id, "created_at": f.created_at,
            "deleted_at": f.deleted_at}


# ----------------------------------------------------------------------------- browsing

def listing(db: Session, user: User, *, owner_id: int | None, folder_id: int | None, q: str | None,
            trash: bool, ip: str | None) -> dict:
    owner = _owner(db, user, owner_id, write=False)
    purge_old_trash(db, owner.id)
    if owner.id != user.id:
        log_activity(db, actor_id=user.id, action="drive.viewed_other", entity_type="user", entity_id=owner.id,
                     details={"owner": owner.full_name, "folder_id": folder_id, "trash": trash}, ip_address=ip)
    if trash:
        folders = db.scalars(select(DriveFolder).where(DriveFolder.owner_id == owner.id,
                                                       DriveFolder.deleted_at.is_not(None))
                             .order_by(DriveFolder.deleted_at.desc())).all()
        files = db.scalars(select(DriveFile).where(DriveFile.owner_id == owner.id, DriveFile.deleted_at.is_not(None))
                           .order_by(DriveFile.deleted_at.desc())).all()
        crumbs: list[dict] = []
    elif q and q.strip():
        like = f"%{q.strip()}%"
        folders = [f for f in db.scalars(select(DriveFolder).where(
            DriveFolder.owner_id == owner.id, DriveFolder.deleted_at.is_(None), DriveFolder.name.ilike(like))
            .order_by(DriveFolder.name)).all() if not _in_trash(db, f)]
        files = [f for f in db.scalars(select(DriveFile).where(
            DriveFile.owner_id == owner.id, DriveFile.deleted_at.is_(None), DriveFile.name.ilike(like))
            .order_by(DriveFile.name).limit(300)).all()
            if not _in_trash(db, db.get(DriveFolder, f.folder_id) if f.folder_id else None)]
        crumbs = []
    else:
        folder = _folder(db, owner.id, folder_id)
        if folder is not None and _in_trash(db, folder):
            raise NotFoundError("This folder is in Trash.")
        folders = db.scalars(select(DriveFolder).where(
            DriveFolder.owner_id == owner.id, DriveFolder.deleted_at.is_(None),
            DriveFolder.parent_id.is_(None) if folder is None else DriveFolder.parent_id == folder.id)
            .order_by(func.lower(DriveFolder.name))).all()
        files = db.scalars(select(DriveFile).where(
            DriveFile.owner_id == owner.id, DriveFile.deleted_at.is_(None),
            DriveFile.folder_id.is_(None) if folder is None else DriveFile.folder_id == folder.id)
            .order_by(func.lower(DriveFile.name))).all()
        crumbs = _breadcrumb(db, folder)
    return {
        "owner": {"id": owner.id, "full_name": owner.full_name}, "own": owner.id == user.id,
        "folder_id": folder_id, "breadcrumb": crumbs, "trash": trash,
        "folders": [folder_out(f) for f in folders], "files": [file_out(f) for f in files],
        "usage": usage(db, owner), "chunk_size": CHUNK, "trash_days": TRASH_DAYS,
    }


def all_folders(db: Session, user: User) -> list[dict]:
    """Every folder of your own drive (for "Move to")."""
    _owner(db, user, None, write=True)
    rows = db.scalars(select(DriveFolder).where(DriveFolder.owner_id == user.id, DriveFolder.deleted_at.is_(None))).all()
    by_id = {f.id: f for f in rows}

    def path(f: DriveFolder) -> str:
        parts, cur, n = [], f, 0
        while cur is not None and n < 100:
            parts.insert(0, cur.name)
            cur = by_id.get(cur.parent_id) if cur.parent_id else None
            n += 1
        return " / ".join(parts)

    return sorted(({"id": f.id, "path": path(f)} for f in rows if not _in_trash(db, f)), key=lambda x: x["path"].lower())


# ----------------------------------------------------------------------------- folders

def create_folder(db: Session, user: User, name: str, parent_id: int | None) -> DriveFolder:
    _owner(db, user, None, write=True)
    parent = _folder(db, user.id, parent_id)
    name = clean_name(name, limit=120)
    _no_clash(db, user.id, parent_id, name)
    f = DriveFolder(owner_id=user.id, parent_id=parent.id if parent else None, name=name)
    db.add(f)
    db.flush()
    return f


def _no_clash(db: Session, owner_id: int, parent_id: int | None, name: str, exclude: int | None = None) -> None:
    q = select(DriveFolder.id).where(DriveFolder.owner_id == owner_id, DriveFolder.deleted_at.is_(None),
                                     func.lower(DriveFolder.name) == name.lower(),
                                     DriveFolder.parent_id.is_(None) if parent_id is None else DriveFolder.parent_id == parent_id)
    if exclude:
        q = q.where(DriveFolder.id != exclude)
    if db.scalar(q):
        raise ServiceError(f"A folder called \"{name}\" is already here.", field="name")


def update_folder(db: Session, user: User, folder_id: int, *, name: str | None, parent_id: int | None,
                  move: bool) -> DriveFolder:
    _owner(db, user, None, write=True)
    f = _folder(db, user.id, folder_id)
    new_parent = f.parent_id
    if move:
        target = _folder(db, user.id, parent_id)
        cur, n = target, 0
        while cur is not None and n < 100:  # can't move a folder inside itself
            if cur.id == f.id:
                raise ServiceError("A folder can't be moved inside itself.")
            cur = db.get(DriveFolder, cur.parent_id) if cur.parent_id else None
            n += 1
        new_parent = target.id if target else None
    new_name = clean_name(name, limit=120) if name is not None else f.name
    _no_clash(db, user.id, new_parent, new_name, exclude=f.id)
    f.name, f.parent_id, f.updated_at = new_name, new_parent, utcnow()
    db.flush()
    return f


# ----------------------------------------------------------------------------- uploads (in pieces)

def start_upload(db: Session, user: User, *, name: str, size: int, folder_id: int | None) -> dict:
    _owner(db, user, None, write=True)
    _folder(db, user.id, folder_id)
    name = clean_name(name)
    check_type(name)
    if size < 0:
        raise ServiceError("Invalid file size.")
    left = quota_bytes(user) - used_bytes(db, user.id)
    if size > left:
        raise ServiceError(f"Not enough space: the file is {_mb(size)}, {_mb(max(left, 0))} left of {_mb(quota_bytes(user))}. "
                           "Empty Trash, delete old files, or ask the Boss for more space.", field="file")
    _cleanup_stale(db)
    up = DriveUpload(id=secrets.token_hex(16), owner_id=user.id, folder_id=folder_id, name=name, size_bytes=size,
                     received_bytes=0)
    db.add(up)
    db.flush()
    _part(up.id).write_bytes(b"")
    return {"upload_id": up.id, "received_bytes": 0, "chunk_size": CHUNK}


def _part(upload_id: str) -> Path:
    d = root() / "_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{upload_id}.part"


def upload_status(db: Session, user: User, upload_id: str) -> dict:
    up = db.get(DriveUpload, upload_id)
    if up is None or up.owner_id != user.id:
        raise NotFoundError("Upload not found. Start it again.")
    return {"upload_id": up.id, "received_bytes": up.received_bytes, "size_bytes": up.size_bytes}


def upload_chunk(db: Session, user: User, upload_id: str, offset: int, data: bytes) -> dict:
    """Add one piece. The piece must start where the previous one ended; otherwise the client is told where to
    continue from (after a dropped connection)."""
    up = db.get(DriveUpload, upload_id)
    if up is None or up.owner_id != user.id:
        raise NotFoundError("Upload not found. Start it again.")
    if offset != up.received_bytes:
        return {"upload_id": up.id, "received_bytes": up.received_bytes, "done": False, "resync": True}
    if len(data) > CHUNK or up.received_bytes + len(data) > up.size_bytes:
        raise ServiceError("This piece doesn't fit the file. Start the upload again.")
    with _part(up.id).open("r+b" if _part(up.id).exists() else "wb") as fh:
        fh.seek(offset)
        fh.write(data)
        fh.truncate()
    up.received_bytes += len(data)
    up.updated_at = utcnow()
    if up.received_bytes < up.size_bytes:
        db.flush()
        return {"upload_id": up.id, "received_bytes": up.received_bytes, "done": False}
    return {"upload_id": up.id, "received_bytes": up.received_bytes, "done": True, "file": file_out(_finish(db, user, up))}


def _finish(db: Session, user: User, up: DriveUpload) -> DriveFile:
    part = _part(up.id)
    size = part.stat().st_size
    if size != up.size_bytes:
        raise ServiceError("The upload is incomplete. Start it again.")
    if size > quota_bytes(user) - used_bytes(db, user.id):
        part.unlink(missing_ok=True)
        db.delete(up)
        raise ServiceError("Not enough space left in your drive for this file.")
    h = hashlib.sha256()
    with part.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    stored = secrets.token_hex(16) + (f".{ext_of(up.name)}" if ext_of(up.name) and len(ext_of(up.name)) <= 10 else "")
    shutil.move(str(part), str(owner_dir(user.id) / stored))
    folder = db.get(DriveFolder, up.folder_id) if up.folder_id else None
    f = DriveFile(owner_id=user.id, folder_id=folder.id if folder is not None and folder.deleted_at is None else None,
                  name=_unique_file_name(db, user.id, up.folder_id, up.name), stored_filename=stored,
                  content_type=mimetypes.guess_type(up.name)[0] or "application/octet-stream", size_bytes=size,
                  sha256=h.hexdigest())
    db.add(f)
    db.delete(up)
    db.flush()
    return f


def _unique_file_name(db: Session, owner_id: int, folder_id: int | None, name: str) -> str:
    """"report.pdf" → "report (2).pdf" when a file with that name is already in the folder."""
    taken = {n.lower() for n in db.scalars(select(DriveFile.name).where(
        DriveFile.owner_id == owner_id, DriveFile.deleted_at.is_(None),
        DriveFile.folder_id.is_(None) if folder_id is None else DriveFile.folder_id == folder_id))}
    if name.lower() not in taken:
        return name
    stem, dot, ext = name.rpartition(".") if "." in name else (name, "", "")
    for n in range(2, 1000):
        cand = f"{stem} ({n}){dot}{ext}" if dot else f"{name} ({n})"
        if cand.lower() not in taken:
            return cand
    return f"{secrets.token_hex(3)}-{name}"


def cancel_upload(db: Session, user: User, upload_id: str) -> None:
    up = db.get(DriveUpload, upload_id)
    if up is not None and up.owner_id == user.id:
        _part(up.id).unlink(missing_ok=True)
        db.delete(up)


def _cleanup_stale(db: Session) -> None:
    """Uploads left unfinished for 3 days are removed."""
    old = db.scalars(select(DriveUpload).where(DriveUpload.updated_at < utcnow() - timedelta(days=3))).all()
    for up in old:
        _part(up.id).unlink(missing_ok=True)
        db.delete(up)


# ----------------------------------------------------------------------------- files

def get_file(db: Session, user: User, file_id: int, *, ip: str | None) -> tuple[DriveFile, Path]:
    f = db.get(DriveFile, file_id)
    if f is None:
        raise NotFoundError("File not found.")
    if f.owner_id != user.id:
        _owner(db, user, f.owner_id, write=False)
        log_activity(db, actor_id=user.id, action="drive.downloaded_other", entity_type="user", entity_id=f.owner_id,
                     details={"file": f.name, "file_id": f.id}, ip_address=ip)
    elif not can_use(user):
        raise ForbiddenError("My Drive isn't switched on for you.")
    path = root() / str(f.owner_id) / f.stored_filename
    if not path.exists():
        raise NotFoundError("The file is missing on the server.")
    return f, path


def update_file(db: Session, user: User, file_id: int, *, name: str | None, folder_id: int | None,
                move: bool) -> DriveFile:
    _owner(db, user, None, write=True)
    f = db.get(DriveFile, file_id)
    if f is None or f.owner_id != user.id or f.deleted_at is not None:
        raise NotFoundError("File not found.")
    if move:
        target = _folder(db, user.id, folder_id)
        f.folder_id = target.id if target else None
    if name is not None:
        new = clean_name(name)
        check_type(new)
        if new.lower() != f.name.lower():
            new = _unique_file_name(db, user.id, f.folder_id, new)
        f.name = new
    f.updated_at = utcnow()
    db.flush()
    return f


def trash(db: Session, user: User, *, file_id: int | None = None, folder_id: int | None = None) -> None:
    _owner(db, user, None, write=True)
    now = utcnow()
    if file_id is not None:
        f = db.get(DriveFile, file_id)
        if f is None or f.owner_id != user.id:
            raise NotFoundError("File not found.")
        f.deleted_at = now
    if folder_id is not None:
        fo = _folder(db, user.id, folder_id)
        fo.deleted_at = now  # what's inside stays with it and comes back on Restore
    db.flush()


def restore(db: Session, user: User, *, file_id: int | None = None, folder_id: int | None = None) -> None:
    _owner(db, user, None, write=True)
    if file_id is not None:
        f = db.get(DriveFile, file_id)
        if f is None or f.owner_id != user.id or f.deleted_at is None:
            raise NotFoundError("File not found in Trash.")
        parent = db.get(DriveFolder, f.folder_id) if f.folder_id else None
        if parent is not None and _in_trash(db, parent):
            f.folder_id = None  # its folder is gone: back to My Drive
        f.name = _unique_file_name(db, user.id, f.folder_id, f.name)
        f.deleted_at = None
    if folder_id is not None:
        fo = _folder(db, user.id, folder_id, allow_trashed=True)
        parent = db.get(DriveFolder, fo.parent_id) if fo.parent_id else None
        if parent is not None and _in_trash(db, parent):
            fo.parent_id = None
        base, n = fo.name, 2
        while db.scalar(select(DriveFolder.id).where(
                DriveFolder.owner_id == user.id, DriveFolder.deleted_at.is_(None), DriveFolder.id != fo.id,
                func.lower(DriveFolder.name) == fo.name.lower(),
                DriveFolder.parent_id.is_(None) if fo.parent_id is None else DriveFolder.parent_id == fo.parent_id)):
            fo.name, n = f"{base} ({n})", n + 1
        fo.deleted_at = None
    db.flush()


def delete_forever(db: Session, user: User, *, file_id: int | None = None, folder_id: int | None = None) -> None:
    _owner(db, user, None, write=True)
    if file_id is not None:
        f = db.get(DriveFile, file_id)
        if f is None or f.owner_id != user.id or f.deleted_at is None:
            raise NotFoundError("Only files in Trash can be deleted for good.")
        _remove_file(db, f)
    if folder_id is not None:
        fo = _folder(db, user.id, folder_id, allow_trashed=True)
        if fo.deleted_at is None:
            raise NotFoundError("Only folders in Trash can be deleted for good.")
        _remove_folder(db, fo)
    db.flush()


def empty_trash(db: Session, user: User) -> int:
    _owner(db, user, None, write=True)
    n = 0
    for f in db.scalars(select(DriveFile).where(DriveFile.owner_id == user.id, DriveFile.deleted_at.is_not(None))).all():
        _remove_file(db, f)
        n += 1
    for fo in db.scalars(select(DriveFolder).where(DriveFolder.owner_id == user.id, DriveFolder.deleted_at.is_not(None))).all():
        if db.get(DriveFolder, fo.id) is not None:
            _remove_folder(db, fo)
            n += 1
    db.flush()
    return n


def _remove_file(db: Session, f: DriveFile) -> None:
    (root() / str(f.owner_id) / f.stored_filename).unlink(missing_ok=True)
    db.delete(f)


def _remove_folder(db: Session, fo: DriveFolder) -> None:
    for f in db.scalars(select(DriveFile).where(DriveFile.folder_id == fo.id)).all():
        _remove_file(db, f)
    for child in db.scalars(select(DriveFolder).where(DriveFolder.parent_id == fo.id)).all():
        _remove_folder(db, child)
    db.delete(fo)


def purge_old_trash(db: Session, owner_id: int) -> None:
    cutoff = utcnow() - timedelta(days=TRASH_DAYS)
    for f in db.scalars(select(DriveFile).where(DriveFile.owner_id == owner_id, DriveFile.deleted_at < cutoff)).all():
        _remove_file(db, f)
    for fo in db.scalars(select(DriveFolder).where(DriveFolder.owner_id == owner_id, DriveFolder.deleted_at < cutoff)).all():
        if db.get(DriveFolder, fo.id) is not None:
            _remove_folder(db, fo)
    db.flush()


# ----------------------------------------------------------------------------- the Boss's overview

def people(db: Session, user: User) -> list[dict]:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can see everyone's drive and vault access.")
    from app.models import VaultEntry

    sizes = dict(db.execute(select(DriveFile.owner_id, func.sum(DriveFile.size_bytes)).group_by(DriveFile.owner_id)).all())
    counts = dict(db.execute(select(DriveFile.owner_id, func.count()).where(DriveFile.deleted_at.is_(None))
                             .group_by(DriveFile.owner_id)).all())
    logins = dict(db.execute(select(VaultEntry.owner_id, func.count()).group_by(VaultEntry.owner_id)).all())
    rows = db.scalars(select(User).where(User.is_active.is_(True)).order_by(func.lower(User.full_name))).all()
    return [{"id": u.id, "full_name": u.full_name, "designation": u.designation, "is_boss": is_boss(u),
             "drive_enabled": is_boss(u) or u.drive_enabled, "vault_enabled": is_boss(u) or u.vault_enabled,
             "ads_enabled": is_boss(u) or u.ads_enabled,
             "marketing_enabled": is_boss(u) or u.marketing_enabled,
             "drive_quota_mb": u.drive_quota_mb, "used_bytes": int(sizes.get(u.id) or 0),
             "files": int(counts.get(u.id) or 0), "vault_logins": int(logins.get(u.id) or 0)} for u in rows]


def set_access(db: Session, user: User, person_id: int, values: dict, *, ip: str | None) -> dict:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can change who uses My Drive, the Password Vault and Ad Accounts.")
    p = db.get(User, person_id)
    if p is None:
        raise NotFoundError("Person not found.")
    before = {"drive_enabled": p.drive_enabled, "vault_enabled": p.vault_enabled, "ads_enabled": p.ads_enabled,
              "marketing_enabled": p.marketing_enabled, "drive_quota_mb": p.drive_quota_mb}
    if "drive_enabled" in values and values["drive_enabled"] is not None:
        p.drive_enabled = bool(values["drive_enabled"])
    if "vault_enabled" in values and values["vault_enabled"] is not None:
        p.vault_enabled = bool(values["vault_enabled"])
    if "ads_enabled" in values and values["ads_enabled"] is not None:
        p.ads_enabled = bool(values["ads_enabled"])
    if values.get("marketing_enabled") is not None:
        p.marketing_enabled = bool(values["marketing_enabled"])
    if values.get("drive_quota_mb") is not None:
        q = int(values["drive_quota_mb"])
        if q < 0 or q > 10_000_000:
            raise ServiceError("Enter a storage limit between 0 and 10,000,000 MB.", field="drive_quota_mb")
        p.drive_quota_mb = q
    after = {"drive_enabled": p.drive_enabled, "vault_enabled": p.vault_enabled, "ads_enabled": p.ads_enabled,
             "marketing_enabled": p.marketing_enabled, "drive_quota_mb": p.drive_quota_mb}
    if before != after:
        log_activity(db, actor_id=user.id, action="user.drive_vault_access", entity_type="user", entity_id=p.id,
                     details={"from": before, "to": after}, ip_address=ip)
    db.flush()
    return after


def disk_free() -> int | None:
    try:
        return shutil.disk_usage(Path(get_settings().storage_dir)).free
    except OSError:
        return None


def _mb(n: int) -> str:
    return f"{n / (1024 ** 3):.2f} GB" if n >= 1024 ** 3 else f"{n / (1024 ** 2):.1f} MB"
