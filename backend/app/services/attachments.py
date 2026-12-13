"""Task file attachments, stored on disk under storage/tasks/<task_id>/.

Security measures:
  * Only listed file types are accepted, checked by extension AND by the file's
    first bytes (so a renamed .exe is rejected).
  * Files are saved under a random name; the original name is only metadata.
  * The size limit is enforced while the file is being written.
  * Downloads go through an access check and are always sent as attachments
    with the type we determined, never the type the browser claimed.
"""
import hashlib
import re
import unicodedata
import uuid
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Task, TaskAttachment, User
from app.models.enums import AttachmentCategory, TaskStatus, UserRole
from app.schemas.phase3 import AttachmentOut
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify
from app.services.tasks import active_assignee_ids, user_brief, utcnow

PK_ZIP = (b"PK\x03\x04",)
OLE = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",)

# extension -> (content type, accepted leading bytes or None for text files)
ALLOWED: dict[str, tuple[str, tuple[bytes, ...] | None]] = {
    ".pdf": ("application/pdf", (b"%PDF-",)),
    ".png": ("image/png", (b"\x89PNG\r\n\x1a\n",)),
    ".jpg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".jpeg": ("image/jpeg", (b"\xff\xd8\xff",)),
    ".gif": ("image/gif", (b"GIF87a", b"GIF89a")),
    ".webp": ("image/webp", (b"RIFF",)),
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", PK_ZIP),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", PK_ZIP),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", PK_ZIP),
    ".doc": ("application/msword", OLE),
    ".xls": ("application/vnd.ms-excel", OLE),
    ".ppt": ("application/vnd.ms-powerpoint", OLE),
    ".csv": ("text/csv", None),
    ".txt": ("text/plain", None),
}
ALLOWED_LABEL = "PDF, images (PNG, JPG, GIF, WEBP), Word, Excel, PowerPoint, CSV or TXT"
CHUNK = 1024 * 1024


def task_dir(task_id: int) -> Path:
    return Path(get_settings().storage_dir) / "tasks" / str(int(task_id))


def file_path(att: TaskAttachment) -> Path:
    return task_dir(att.task_id) / att.stored_filename


def clean_filename(name: str | None) -> str:
    name = (name or "file").replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[\x00-\x1f\x7f<>:\"|?*]", "", name).strip(" .")
    return (name or "file")[:200]


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError:
        # A chunk boundary can split a multi-byte character; allow the last 3 bytes to be cut.
        try:
            head[:-3].decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def _real_image_ext(head: bytes) -> str | None:
    """The true picture type from the first bytes, whatever the file is called."""
    for e in (".png", ".jpg", ".gif", ".webp"):
        if _signature_ok(e, head):
            return e
    return None


def _signature_ok(ext: str, head: bytes) -> bool:
    _, magics = ALLOWED[ext]
    if magics is None:
        return _looks_like_text(head)
    if ext == ".webp":
        return head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    return any(head.startswith(m) for m in magics)


def to_out(att: TaskAttachment) -> AttachmentOut:
    return AttachmentOut(
        id=att.id,
        task_id=att.task_id,
        category=att.category,
        original_filename=att.original_filename,
        content_type=att.content_type,
        size_bytes=att.size_bytes,
        uploaded_by=user_brief(att.uploaded_by),
        created_at=att.created_at,
        download_url=f"/api/attachments/{att.id}/download",
    )


def _can_change(task: Task, user: User, category: AttachmentCategory | None = None) -> None:
    if task.archived_at is not None:
        raise ServiceError("This task is archived.")
    # Conversation files stay allowed on closed tasks (people can still talk about them).
    if category != AttachmentCategory.MESSAGE and user.role != UserRole.ADMIN.value and task.status in (
        TaskStatus.COMPLETED.value, TaskStatus.CANCELLED.value
    ):
        raise ForbiddenError("Files cannot be added to a closed task.")


async def save_upload(
    db: Session, user: User, task: Task, upload: UploadFile, category: AttachmentCategory,
    *, ip: str | None,
) -> TaskAttachment:
    _can_change(task, user, category)

    folder = task_dir(task.id)
    original, stored, size, sha, ctype = await store_validated_upload(upload, folder)
    final = folder / stored

    att = TaskAttachment(
        task_id=task.id,
        uploaded_by_id=user.id,
        category=category.value,
        original_filename=original,
        stored_filename=stored,
        content_type=ctype,
        size_bytes=size,
        sha256=sha,
    )
    att.uploaded_by = user
    db.add(att)
    try:
        db.flush()
    except Exception:
        final.unlink(missing_ok=True)
        raise
    task.updated_by_id = user.id
    task.updated_at = utcnow()

    log_activity(
        db, actor_id=user.id, action="attachment.uploaded", entity_type="attachment",
        entity_id=att.id, task_id=task.id,
        details={"filename": original, "size": size, "category": category.value}, ip_address=ip,
    )
    if category == AttachmentCategory.MESSAGE:
        pass  # the message itself notifies people once it is sent
    elif user.role == UserRole.ADMIN.value:
        notify(db, active_assignee_ids(task), type="attachment.uploaded",
               title=f"New file on {task.task_code}: {original}", task_id=task.id, actor_id=user.id)
    else:
        notify(db, active_admin_ids(db), type="attachment.uploaded",
               title=f"{user.full_name} uploaded {original} to {task.task_code}",
               task_id=task.id, actor_id=user.id, for_admin=True)
    return att


async def store_validated_upload(upload, folder: Path) -> tuple[str, str, int, str, str]:
    """Save an upload safely into `folder`: allowed type, real content, size limit, random name.

    Returns (original_name, stored_name, size, sha256, content_type). Shared by task and order files.
    """
    original = clean_filename(upload.filename)
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED:
        raise ServiceError(f"This file type is not allowed. Allowed: {ALLOWED_LABEL}.", field="file")

    max_bytes = get_settings().max_upload_mb * 1024 * 1024
    folder.mkdir(parents=True, exist_ok=True)
    stored = f"{uuid.uuid4().hex}{ext}"
    final = folder / stored
    partial = folder / f"{stored}.part"

    digest = hashlib.sha256()
    size = 0
    head = b""
    try:
        with open(partial, "wb") as out:
            while chunk := await upload.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise ServiceError(
                        f"The file is larger than {get_settings().max_upload_mb} MB.", field="file"
                    )
                if len(head) < 4096:
                    head += chunk[: 4096 - len(head)]
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise ServiceError("The file is empty.", field="file")
        if not _signature_ok(ext, head):
            # v2.35.2: phones / WhatsApp often save a WebP or PNG picture with a .jpeg name. If it really is one of
            # the allowed picture types, accept it under its true type instead of refusing it.
            real = _real_image_ext(head) if ext in IMAGE_EXTS else None
            if real is None:
                raise ServiceError(
                    f"The file content does not match a real {ext[1:].upper()} file.", field="file"
                )
            ext = real
            stored = f"{Path(stored).stem}{ext}"
            final = folder / stored
            original = f"{Path(original).stem}{ext}"
        partial.replace(final)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    return original, stored, size, digest.hexdigest(), ALLOWED[ext][0]


def get_attachment(db: Session, attachment_id: int) -> TaskAttachment:
    att = db.get(TaskAttachment, attachment_id)
    if att is None or att.deleted_at is not None:
        raise NotFoundError("File not found.")
    return att


def delete_attachment(db: Session, user: User, task: Task, att: TaskAttachment, *, ip: str | None) -> None:
    """Soft delete: hidden from the task, but the file and its record are kept for audit."""
    admin = user.role == UserRole.ADMIN.value
    if not admin:
        _can_change(task, user)
        if att.uploaded_by_id != user.id:
            raise ForbiddenError("You can only remove files you uploaded.")
    att.deleted_at = utcnow()
    att.deleted_by_id = user.id
    log_activity(
        db, actor_id=user.id, action="attachment.deleted", entity_type="attachment",
        entity_id=att.id, task_id=task.id, details={"filename": att.original_filename}, ip_address=ip,
    )
