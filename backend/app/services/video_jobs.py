"""v2.31: Video Jobs (agreed with the Boss, 29 Nov 2026).

- Work role "video_editor". Video editors see their own jobs; the Boss sees all; a job giver sees the jobs they give
  or must check.
- Job givers: the Boss and the people the Boss allowed to assign tasks (assign_scope selected / everyone), within the
  same limits as tasks.
- Clients: a separate Video Jobs client list. Editors, givers and the Boss add clients; jobs sit under a client.
- A video editor may create a job for himself (for his own client); he picks who checks it.
- Files: reference files (giver) and output files (editor) go to storage\\video_jobs, NOT to anyone's My Drive, in 16 MB
  pieces (resumable, up to 5 GB a file).
- The editor submits; the giver (or the Boss) verifies it -> Completed, or sends it back with a note.
- The giver or the Boss can move a job to another video editor; files stay with the job.

v2.46 (Boss, 5 Dec 2026): the same system now also runs **Graphic Jobs** for the "graphic_designer" role
(video_jobs.kind = 'graphic' | 'video'). One job = one design / video, with a category and a job date (may be past).
Two-level approval: the assignee approves (level 1) -> client review -> the assignee records the client's answer
(level 2). Every send-back is counted (internal / client). Clients are the Marketing clients (one list). A client-approved
job is marked posted from the Marketing client page by the Posts & Reels handler (or the Boss).
"""
from __future__ import annotations

import hashlib
import mimetypes
import secrets
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import MkClient, User, VideoClient, VideoJob, VideoJobEvent, VideoJobFile, VideoJobUpload
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

ROLE = "video_editor"
ROLES = {"video": "video_editor", "graphic": "graphic_designer"}  # v2.46
KIND_LABEL = {"video": "Video", "graphic": "Graphic"}
KIND_PATH = {"video": "video-jobs", "graphic": "graphic-jobs"}
CATEGORIES = {"static_post": "Static Post", "carousel": "Carousel", "reel": "Reel", "thumbnail": "Thumbnail",
              "festival_post": "Festival Post", "video": "Video", "other": "Other"}
DEFAULT_CATEGORY = {"video": "reel", "graphic": "static_post"}
CHUNK = 16 * 1024 * 1024  # same as My Drive: under Cloudflare's 100 MB request limit
MAX_FILE = 5 * 1024 ** 3  # 5 GB a file (agreed)
WARN_TOTAL = 400 * 1024 ** 3  # warn when the Video Jobs store passes 400 GB
DISK_MARGIN = 2 * 1024 ** 3  # always leave 2 GB free on the disk
BLOCKED = {"exe", "msi", "bat", "cmd", "com", "scr", "ps1", "vbs", "js", "jar", "dll", "sh"}
INLINE = {"video/mp4", "video/webm", "image/png", "image/jpeg", "image/webp", "image/gif", "application/pdf",
          "audio/mpeg", "audio/mp4", "audio/wav"}

STATUS = {"assigned": "Assigned", "in_progress": "In progress", "submitted": "Waiting for check",
          "returned": "Sent back", "client_review": "With client", "verified": "Client approved",
          "cancelled": "Cancelled"}
OPEN = ("assigned", "in_progress", "submitted", "returned", "client_review")
CHECKING = ("submitted", "client_review")  # the designer can't change files while it's being checked
ACTIONS = {
    "created": "created the job", "assigned_self": "created this job for themselves", "started": "started working",
    "submitted": "submitted it for checking", "verified": "verified it — job completed",
    "returned": "sent it back for changes", "reassigned": "moved the job", "cancelled": "cancelled the job",
    "reopened": "reopened the job", "comment": "commented", "file_added": "uploaded", "file_removed": "removed a file",
    "updated": "edited the job", "level1_approved": "approved it — sent to the client",
    "client_approved": "recorded: client approved ✓", "client_rejected": "recorded: client asked for changes",
    "posted": "marked it posted", "unposted": "undid posted",
    "graphics_count": "corrected the graphics count",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_boss(u: User) -> bool:
    return u.role == UserRole.ADMIN.value


def is_editor(u: User, kind: str = "video") -> bool:
    return bool(u.is_active) and ROLES.get(kind, ROLE) in (u.work_roles or [])


def is_giver(u: User) -> bool:
    from app.services.task_assign import can_assign_any

    return is_boss(u) or can_assign_any(u)


def can_open_tab(u: User, kind: str = "video") -> bool:
    return is_boss(u) or is_editor(u, kind) or is_giver(u)


def root() -> Path:
    d = Path(get_settings().storage_dir) / "video_jobs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def job_dir(job_id: int) -> Path:
    d = root() / str(int(job_id))
    d.mkdir(parents=True, exist_ok=True)
    return d


def _part(upload_id: str) -> Path:
    d = root() / "_uploads"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{upload_id}.part"


def _gb(n: int) -> str:
    return f"{n / (1024 ** 3):.2f} GB" if n >= 1024 ** 3 else f"{n / (1024 ** 2):.1f} MB"


def _ext(name: str) -> str:
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def _require_tab(u: User, kind: str = "video") -> None:
    if not can_open_tab(u, kind):
        raise ForbiddenError(f"{KIND_LABEL.get(kind, 'Video')} Jobs is for the people who do them and the people who give them.")


def _kind(kind: str | None) -> str:
    if kind not in ROLES:
        raise ServiceError("Unknown job type.")
    return kind


def _event(db: Session, job: VideoJob, actor: User | None, action: str, note: str | None = None) -> None:
    db.add(VideoJobEvent(job_id=job.id, actor_id=actor.id if actor else None, action=action, note=note))


def _notify(db: Session, job: VideoJob, user_ids: set[int], title: str, body: str, actor: User) -> None:
    from app.services.notifications import notify

    ids = {i for i in user_ids if i and i != actor.id}
    if not ids:
        return
    bosses = set(db.scalars(select(User.id).where(User.role == UserRole.ADMIN.value)))
    for uid in ids:
        notify(db, [uid], type=f"{job.kind}.job", title=title, body=body[:200], actor_id=actor.id,
               link=f"/{'admin' if uid in bosses else 'employee'}/{KIND_PATH.get(job.kind, 'video-jobs')}/{job.id}",
               tag=f"{job.kind}:{job.id}")


# ----------------------------------------------------------------------------- people

def editors(db: Session, kind: str = "video") -> list[User]:
    rows = db.scalars(select(User).where(User.is_active.is_(True), User.work_roles.any(ROLES.get(kind, ROLE)))
                      .order_by(User.full_name))
    return list(rows)


def checkers(db: Session) -> list[User]:
    """People who can check (verify) a job: the Boss and everyone allowed to assign tasks."""
    rows = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name))
    return [u for u in rows if is_giver(u)]


def _can_give_to(db: Session, giver: User, editor: User) -> bool:
    from app.services.task_assign import can_assign

    return is_boss(giver) or can_assign(db, giver, editor)


def people(db: Session, user: User, kind: str = "video") -> dict:
    kind = _kind(kind)
    _require_tab(user, kind)
    eds = [u for u in editors(db, kind) if is_giver(user) and _can_give_to(db, user, u)] if is_giver(user) else []
    if is_editor(user, kind) and all(u.id != user.id for u in eds):
        eds.insert(0, user)
    last = db.scalar(select(VideoJob.giver_id).where(VideoJob.editor_id == user.id, VideoJob.giver_id != user.id,
                                                     VideoJob.kind == kind)
                     .order_by(VideoJob.id.desc()).limit(1))
    boss = db.scalar(select(User.id).where(User.role == UserRole.ADMIN.value, User.is_active.is_(True)).limit(1))
    return {
        "editors": [{"id": u.id, "name": u.full_name} for u in eds],
        "checkers": [{"id": u.id, "name": u.full_name} for u in checkers(db) if u.id != user.id or is_boss(user)],
        "default_checker_id": last or boss,
        "me": {"id": user.id, "is_boss": is_boss(user), "is_editor": is_editor(user, kind), "is_giver": is_giver(user)},
        "categories": CATEGORIES,
        "default_category": DEFAULT_CATEGORY[kind],
    }


# ----------------------------------------------------------------------------- clients (v2.46: the Marketing clients)

def client_out(c: MkClient, counts: dict | None = None) -> dict:
    counts = counts or {}
    return {"id": c.id, "name": c.name, "phone": c.phone, "note": c.note, "hidden": not c.is_active,
            "open_jobs": counts.get("open", 0), "done_jobs": counts.get("done", 0)}


def list_clients(db: Session, user: User, *, q: str | None = None, include_hidden: bool = False,
                 kind: str = "video") -> list[dict]:
    _require_tab(user, kind)
    stmt = select(MkClient)
    if not include_hidden:
        stmt = stmt.where(MkClient.is_active.is_(True))
    if q and q.strip():
        stmt = stmt.where(func.lower(MkClient.name).like(f"%{q.strip().lower()[:60]}%"))
    return [client_out(c) for c in db.scalars(stmt.order_by(func.lower(MkClient.name)).limit(500))]


def _clean_client(values: dict) -> dict:
    name = " ".join(str(values.get("name") or "").split())[:120]
    if len(name) < 2:
        raise ServiceError("Write the client's name.", field="name")
    phone = (values.get("phone") or "").strip()[:20] or None
    note = (values.get("note") or "").strip()[:300] or None
    return {"name": name, "phone": phone, "note": note}


def _name_free(db: Session, name: str, exclude: int | None = None) -> None:
    stmt = select(MkClient).where(func.lower(MkClient.name) == name.lower())
    if exclude:
        stmt = stmt.where(MkClient.id != exclude)
    other = db.scalars(stmt).first()
    if other is not None:
        raise ServiceError(f"\"{other.name}\" is already in the client list{' (stopped)' if not other.is_active else ''}.",
                           field="name")


def create_client(db: Session, user: User, values: dict, *, ip: str | None, kind: str = "video") -> MkClient:
    """Adds a Marketing client (no handlers yet — the Boss assigns them in Marketing)."""
    _require_tab(user, kind)
    v = _clean_client(values)
    _name_free(db, v["name"])
    c = MkClient(created_by_id=user.id, is_active=True, **v)
    db.add(c)
    db.flush()
    log_activity(db, actor_id=user.id, action="marketing.client_saved", entity_type="mk_client", entity_id=c.id,
                 details={"name": c.name, "from": f"{kind} jobs"}, ip_address=ip)
    return c


def update_client(db: Session, user: User, client_id: int, values: dict, *, ip: str | None, kind: str = "video") -> MkClient:
    _require_tab(user, kind)
    c = db.get(MkClient, client_id)
    if c is None:
        raise NotFoundError("Client not found.")
    if not (is_boss(user) or c.created_by_id == user.id):
        raise ForbiddenError("Only the person who added this client or the Boss can change it here. "
                             "Other changes are made in Marketing.")
    if "hidden" in values and values["hidden"] is not None:
        if not is_boss(user):
            raise ForbiddenError("Only the Boss can stop a client.")
        c.is_active = not values["hidden"]
    if values.get("name") is not None:
        v = _clean_client({**{"name": c.name, "phone": c.phone, "note": c.note}, **values})
        _name_free(db, v["name"], exclude=c.id)
        for k, val in v.items():
            setattr(c, k, val)
    from app.services import marketing_funds

    marketing_funds.sync_details(db, c)
    log_activity(db, actor_id=user.id, action="marketing.client_saved", entity_type="mk_client", entity_id=c.id,
                 details={"name": c.name, "active": c.is_active}, ip_address=ip)
    db.flush()
    return c


# ----------------------------------------------------------------------------- jobs: reading

def _visible(stmt, user: User):
    if is_boss(user):
        return stmt
    return stmt.where(or_(VideoJob.editor_id == user.id, VideoJob.giver_id == user.id, VideoJob.created_by_id == user.id))


def _job(db: Session, user: User, job_id: int) -> VideoJob:
    j = db.scalars(_visible(select(VideoJob).options(selectinload(VideoJob.mk_client), selectinload(VideoJob.editor),
                                                     selectinload(VideoJob.giver)).where(VideoJob.id == job_id), user)).first()
    if j is None:
        raise NotFoundError("Job not found.")
    return j


def _cname(j: VideoJob) -> str:
    return j.mk_client.name if j.mk_client else (j.client.name if j.client else "—")


def _who(j: VideoJob) -> str:
    return "digital designer" if j.kind == "graphic" else "video editor"


def _may_check(user: User, j: VideoJob) -> bool:
    return is_boss(user) or (j.giver_id == user.id and j.editor_id != user.id)


def _may_manage(user: User, j: VideoJob) -> bool:
    """Edit details, reassign, cancel: the Boss, the checker, or a giver who created it."""
    return is_boss(user) or j.giver_id == user.id or (j.created_by_id == user.id and is_giver(user))


def job_out(db: Session, j: VideoJob, user: User, *, files: dict[int, list[VideoJobFile]] | None = None) -> dict:
    fl = files.get(j.id, []) if files is not None else None
    out = {
        "id": j.id, "code": f"{'GJ' if j.kind == 'graphic' else 'VJ'}-{j.id:04d}", "title": j.title, "status": j.status,
        "status_label": STATUS[j.status], "kind": j.kind,
        "client": {"id": j.mk_client.id, "name": j.mk_client.name} if j.mk_client else None,
        "category": j.category, "category_label": CATEGORIES.get(j.category or "", ""),
        "job_date": j.job_date.isoformat() if j.job_date else None,
        "internal_rejections": j.internal_rejections, "client_rejections": j.client_rejections,
        "client_feedback": j.client_feedback,
        "posted_on": j.posted_on.isoformat() if j.posted_on else None, "posted_platform": j.posted_platform,
        "posted_link": j.posted_link,
        "editor": {"id": j.editor.id, "name": j.editor.full_name} if j.editor else None,
        "giver": {"id": j.giver.id, "name": j.giver.full_name} if j.giver else None,
        "self_created": j.created_by_id == j.editor_id,
        "due_date": j.due_date.isoformat() if j.due_date else None,
        "overdue": bool(j.due_date and j.status in OPEN and j.status not in CHECKING and j.due_date < date.today()),
        "created_at": j.created_at.isoformat(), "submitted_at": j.submitted_at.isoformat() if j.submitted_at else None,
        "verified_at": j.verified_at.isoformat() if j.verified_at else None, "return_note": j.return_note,
    }
    if fl is not None:
        out["output_count"] = sum(1 for f in fl if f.kind == "output")
        if j.kind == "graphic":  # v2.114
            out["graphics"] = j.graphics_count if j.graphics_count is not None else max(1, sum(file_graphics(f) for f in fl))
    return out


def list_jobs(db: Session, user: User, *, tab: str = "active", client_id: int | None = None, editor_id: int | None = None,
              q: str | None = None, kind: str = "video") -> dict:
    kind = _kind(kind)
    _require_tab(user, kind)
    stmt = _visible(select(VideoJob).options(selectinload(VideoJob.mk_client), selectinload(VideoJob.editor),
                                             selectinload(VideoJob.giver)), user).where(VideoJob.kind == kind)
    if tab == "completed":
        stmt = stmt.where(VideoJob.status == "verified")
    elif tab == "to_check":
        stmt = stmt.where(VideoJob.status.in_(CHECKING))
        if not is_boss(user):
            stmt = stmt.where(VideoJob.giver_id == user.id, VideoJob.editor_id != user.id)
    elif tab == "cancelled":
        stmt = stmt.where(VideoJob.status == "cancelled")
    else:
        stmt = stmt.where(VideoJob.status.in_(OPEN))
    if client_id:
        stmt = stmt.where(VideoJob.mk_client_id == client_id)
    if editor_id:
        stmt = stmt.where(VideoJob.editor_id == editor_id)
    if q and q.strip():
        like = f"%{q.strip().lower()[:60]}%"
        stmt = stmt.join(MkClient, MkClient.id == VideoJob.mk_client_id).where(
            or_(func.lower(MkClient.name).like(like), func.lower(VideoJob.title).like(like)))
    order = VideoJob.verified_at.desc() if tab == "completed" else VideoJob.id.desc()
    jobs = list(db.scalars(stmt.order_by(order).limit(500)))
    files: dict[int, list[VideoJobFile]] = {}
    if jobs:
        for f in db.scalars(select(VideoJobFile).where(VideoJobFile.job_id.in_([j.id for j in jobs]),
                                                       VideoJobFile.deleted_at.is_(None))):
            files.setdefault(f.job_id, []).append(f)
    counts = _tab_counts(db, user, kind)
    return {"jobs": [job_out(db, j, user, files=files) for j in jobs], "counts": counts, "storage": storage(db, user)}


def _tab_counts(db: Session, user: User, kind: str = "video") -> dict:
    base = _visible(select(func.count(VideoJob.id)), user).where(VideoJob.kind == kind)
    active = db.scalar(base.where(VideoJob.status.in_(OPEN))) or 0
    to_check = select(func.count(VideoJob.id)).where(VideoJob.status.in_(CHECKING), VideoJob.kind == kind)
    if not is_boss(user):
        to_check = to_check.where(VideoJob.giver_id == user.id, VideoJob.editor_id != user.id)
    return {"active": active, "to_check": db.scalar(to_check) or 0}


def storage(db: Session, user: User) -> dict | None:
    if not is_giver(user):
        return None
    used = db.scalar(select(func.coalesce(func.sum(VideoJobFile.size_bytes), 0)).where(VideoJobFile.deleted_at.is_(None))) or 0
    try:
        free = shutil.disk_usage(root()).free
    except OSError:
        free = None
    return {"used_bytes": int(used), "used": _gb(int(used)), "free": _gb(free) if free is not None else None,
            "warning": (f"Video Jobs files now take {_gb(int(used))}. Download finished jobs and remove old files "
                        "to keep space on the CRM disk.") if used >= WARN_TOTAL else None}


def file_out(f: VideoJobFile, job_id: int) -> dict:
    return {"id": f.id, "kind": f.kind, "name": f.name, "content_type": f.content_type, "size_bytes": f.size_bytes,
            "inline": f.content_type in INLINE, "uploaded_by": f.uploaded_by.full_name if f.uploaded_by else None,
            "uploaded_by_id": f.uploaded_by_id, "created_at": f.created_at.isoformat(),
            "page_count": f.page_count if _is_pdf(f) else None, "graphics": file_graphics(f),
            "url": f"/api/video-jobs/{job_id}/files/{f.id}"}


def detail(db: Session, user: User, job_id: int) -> dict:
    j = _job(db, user, job_id)
    _require_tab(user, j.kind)
    fl = list(db.scalars(select(VideoJobFile).options(selectinload(VideoJobFile.uploaded_by))
                         .where(VideoJobFile.job_id == j.id, VideoJobFile.deleted_at.is_(None)).order_by(VideoJobFile.id)))
    ev = list(db.scalars(select(VideoJobEvent).options(selectinload(VideoJobEvent.actor))
                         .where(VideoJobEvent.job_id == j.id).order_by(VideoJobEvent.id)))
    pending = list(db.scalars(select(VideoJobUpload).where(VideoJobUpload.job_id == j.id, VideoJobUpload.user_id == user.id)))
    mine = j.editor_id == user.id
    closed = j.status in ("verified", "cancelled")
    out = job_out(db, j, user)
    if j.kind == "graphic":  # v2.114: the designer's work counted in graphics
        _fill_page_counts(db, [f for f in fl if f.kind == "output"])
        from_files = max(1, sum(file_graphics(f) for f in fl))
        by = db.get(User, j.graphics_count_by_id) if j.graphics_count_by_id else None
        out["graphics_info"] = {
            "count": j.graphics_count if j.graphics_count is not None else from_files, "from_files": from_files,
            "corrected": j.graphics_count is not None, "by": by.full_name if by else None,
            "at": j.graphics_count_at.isoformat() if j.graphics_count_at else None,
        }
    out.update({
        "instructions": j.instructions,
        "files": [file_out(f, j.id) for f in fl],
        "events": [{"id": e.id, "action": e.action, "label": ACTIONS.get(e.action, e.action), "note": e.note,
                    "actor": e.actor.full_name if e.actor else "System", "created_at": e.created_at.isoformat()} for e in ev],
        "pending_uploads": [{"upload_id": p.id, "name": p.name, "kind": p.kind, "size_bytes": p.size_bytes,
                             "received_bytes": p.received_bytes} for p in pending],
        "can": {
            "start": mine and j.status in ("assigned", "returned"),
            "upload_output": (mine or is_boss(user)) and not closed and j.status not in CHECKING,
            "upload_reference": _may_manage(user, j) and not closed,
            "submit": mine and j.status in ("assigned", "in_progress", "returned"),
            "check": _may_check(user, j) and j.status == "submitted",
            "client_decide": _may_check(user, j) and j.status == "client_review",  # v2.46 level 2
            "manage": _may_manage(user, j) and not closed,
            "reopen": is_boss(user) and closed and not j.posted_on,
            "comment": True,
            "correct_graphics": is_boss(user) and j.kind == "graphic",
        },
        "chunk_size": CHUNK, "max_file_bytes": MAX_FILE, "categories": CATEGORIES,
    })
    return out


# ----------------------------------------------------------------------------- jobs: writing

def _clean_job(values: dict) -> dict:
    title = " ".join(str(values.get("title") or "").split())[:160]
    if len(title) < 2:
        raise ServiceError("Write what the job is (for example: 3 reels for December).", field="title")
    instr = (values.get("instructions") or "").strip()[:8000] or None
    due = values.get("due_date")
    if isinstance(due, str):
        due = date.fromisoformat(due) if due else None
    out = {"title": title, "instructions": instr, "due_date": due}
    if values.get("category") is not None:
        if values["category"] not in CATEGORIES:
            raise ServiceError("Choose the category.", field="category")
        out["category"] = values["category"]
    jd = values.get("job_date")
    if isinstance(jd, str):
        jd = date.fromisoformat(jd) if jd else None
    if jd is not None:
        from app.services.tasks import today

        if jd > today():
            raise ServiceError("The job date can't be in the future.", field="job_date")
        out["job_date"] = jd
    return out


def _client(db: Session, client_id: int) -> MkClient:
    c = db.get(MkClient, client_id)
    if c is None or not c.is_active:
        raise ServiceError("Choose a client from the list.", field="client_id")
    return c


def create_job(db: Session, user: User, values: dict, *, ip: str | None) -> VideoJob:
    kind = _kind(values.get("kind") or "video")
    _require_tab(user, kind)
    v = _clean_job(values)
    v.setdefault("category", DEFAULT_CATEGORY[kind])
    if "job_date" not in v:
        from app.services.tasks import today

        v["job_date"] = today()
    client = _client(db, int(values.get("client_id") or 0))
    editor_id = int(values.get("editor_id") or user.id)
    editor = db.get(User, editor_id)
    who = "digital designer" if kind == "graphic" else "video editor"
    if editor is None or not is_editor(editor, kind):
        raise ServiceError(f"Choose a {who}.", field="editor_id")
    if editor.id == user.id:
        # an editor's own job: he picks who checks it
        checker = db.get(User, int(values.get("giver_id") or 0))
        if checker is None or not checker.is_active or not is_giver(checker) or (checker.id == user.id and not is_boss(user)):
            raise ServiceError("Choose who will check this job.", field="giver_id")
        giver = checker
    else:
        if not is_giver(user) or not _can_give_to(db, user, editor):
            raise ForbiddenError(f"You can't give jobs to {editor.full_name}.")
        giver = user
    j = VideoJob(mk_client_id=client.id, kind=kind, editor_id=editor.id, giver_id=giver.id, created_by_id=user.id,
                 status="assigned", **v)
    db.add(j)
    db.flush()
    self_job = editor.id == user.id
    _event(db, j, user, "assigned_self" if self_job else "created",
           f"Checked by {giver.full_name}" if self_job else f"For {editor.full_name}")
    db.refresh(j)
    log_activity(db, actor_id=user.id, action=f"{kind}.job_created", entity_type="video_job", entity_id=j.id,
                 details={"client": client.name, "title": j.title, "editor": editor.full_name, "checker": giver.full_name},
                 ip_address=ip)
    if self_job:
        _notify(db, j, {giver.id}, f"{KIND_LABEL[kind]} job by {editor.full_name}",
                f"{client.name}: {j.title}. You'll check it when it's submitted.", user)
    else:
        _notify(db, j, {editor.id}, f"New {kind} job", f"{client.name}: {j.title}" + (
            f" · due {j.due_date.strftime('%d %b')}" if j.due_date else ""), user)
    return j


def update_job(db: Session, user: User, job_id: int, values: dict, *, ip: str | None) -> VideoJob:
    j = _job(db, user, job_id)
    if not _may_manage(user, j) and not (j.created_by_id == user.id and j.editor_id == user.id):
        raise ForbiddenError("Only the person who gave this job or the Boss can change it.")
    if j.status in ("verified", "cancelled"):
        raise ServiceError("This job is closed.")
    v = _clean_job({"title": j.title, "instructions": j.instructions, "due_date": j.due_date, **values})
    if values.get("client_id"):
        j.mk_client_id = _client(db, int(values["client_id"])).id
    for k, val in v.items():
        setattr(j, k, val)
    _event(db, j, user, "updated")
    db.flush()
    return j


def start(db: Session, user: User, job_id: int) -> VideoJob:
    j = _job(db, user, job_id)
    if j.editor_id != user.id:
        raise ForbiddenError(f"Only the {_who(j)} on this job can start it.")
    if j.status in ("assigned", "returned"):
        j.status = "in_progress"
        _event(db, j, user, "started")
        db.flush()
    return j


def submit(db: Session, user: User, job_id: int, note: str | None) -> VideoJob:
    j = _job(db, user, job_id)
    if j.editor_id != user.id:
        raise ForbiddenError(f"Only the {_who(j)} on this job can submit it.")
    if j.status not in ("assigned", "in_progress", "returned"):
        raise ServiceError("This job can't be submitted now.")
    n = db.scalar(select(func.count(VideoJobFile.id)).where(VideoJobFile.job_id == j.id, VideoJobFile.kind == "output",
                                                            VideoJobFile.deleted_at.is_(None))) or 0
    if n == 0:
        raise ServiceError("Upload your finished files first.")
    j.status, j.submitted_at = "submitted", utcnow()
    _event(db, j, user, "submitted", (note or "").strip()[:1000] or None)
    _notify(db, j, {j.giver_id}, f"{KIND_LABEL[j.kind]} job to check", f"{user.full_name}: {_cname(j)} — {j.title} ({n} file{'s' if n != 1 else ''})", user)
    db.flush()
    return j


def verify(db: Session, user: User, job_id: int, note: str | None, *, ip: str | None) -> VideoJob:
    """Level 1 (v2.46): the assignee approves the work; it goes to the client for approval."""
    j = _job(db, user, job_id)
    if not _may_check(user, j):
        raise ForbiddenError("Only the person checking this job or the Boss can approve it.")
    if j.status != "submitted":
        raise ServiceError("Only a submitted job can be approved.")
    j.status, j.level1_at, j.level1_by_id, j.return_note = "client_review", utcnow(), user.id, None
    _event(db, j, user, "level1_approved", (note or "").strip()[:1000] or None)
    log_activity(db, actor_id=user.id, action=f"{j.kind}.job_level1", entity_type="video_job", entity_id=j.id,
                 details={"client": _cname(j), "title": j.title, "editor": j.editor.full_name}, ip_address=ip)
    _notify(db, j, {j.editor_id}, f"{KIND_LABEL[j.kind]} job approved — sent to client",
            f"{_cname(j)}: {j.title} was approved by {user.full_name}. Waiting for the client.", user)
    db.flush()
    return j


def client_decision(db: Session, user: User, job_id: int, approved: bool, feedback: str | None, *,
                    ip: str | None) -> VideoJob:
    """Level 2 (v2.46): the assignee records the client's answer."""
    j = _job(db, user, job_id)
    if not _may_check(user, j):
        raise ForbiddenError("Only the person checking this job or the Boss records the client's answer.")
    if j.status != "client_review":
        raise ServiceError("This job isn't waiting for the client.")
    fb = (feedback or "").strip()[:1000] or None
    if approved:
        j.status, j.verified_at, j.verified_by_id, j.client_feedback = "verified", utcnow(), user.id, fb
        _event(db, j, user, "client_approved", fb)
        _notify(db, j, {j.editor_id}, f"Client approved ✓ {_cname(j)}", f"{j.title}" + (f" — {fb}" if fb else ""), user)
        if j.mk_client:  # the Posts & Reels handler posts it
            handlers = {h.user_id for h in j.mk_client.handlers if h.area == "social"}
            _notify(db, j, handlers, f"Ready to post: {_cname(j)}",
                    f"{CATEGORIES.get(j.category or '', '')}: {j.title}. Mark it posted on the client's Marketing page.", user)
    else:
        if not fb:
            raise ServiceError("Write what the client wants changed.", field="feedback")
        j.status, j.return_note, j.client_feedback = "returned", f"Client: {fb}", fb
        j.client_rejections = (j.client_rejections or 0) + 1
        j.level1_at = j.level1_by_id = None
        _event(db, j, user, "client_rejected", fb)
        _notify(db, j, {j.editor_id}, f"Client asked for changes: {_cname(j)}", f"{j.title} — {fb}", user)
    log_activity(db, actor_id=user.id, action=f"{j.kind}.job_client_{'approved' if approved else 'rejected'}",
                 entity_type="video_job", entity_id=j.id, details={"client": _cname(j), "title": j.title, "feedback": fb},
                 ip_address=ip)
    db.flush()
    return j


def send_back(db: Session, user: User, job_id: int, note: str) -> VideoJob:
    j = _job(db, user, job_id)
    if not _may_check(user, j):
        raise ForbiddenError("Only the person checking this job or the Boss can send it back.")
    if j.status != "submitted":
        raise ServiceError("Only a submitted job can be sent back.")
    note = (note or "").strip()[:1000]
    if len(note) < 3:
        raise ServiceError("Write what needs to change.", field="note")
    j.status, j.return_note = "returned", note
    j.internal_rejections = (j.internal_rejections or 0) + 1  # v2.46: counted
    _event(db, j, user, "returned", note)
    _notify(db, j, {j.editor_id}, f"{KIND_LABEL[j.kind]} job sent back", f"{_cname(j)}: {j.title} — {note}", user)
    db.flush()
    return j


def reassign(db: Session, user: User, job_id: int, editor_id: int, note: str | None, *, ip: str | None) -> VideoJob:
    j = _job(db, user, job_id)
    if not _may_manage(user, j):
        raise ForbiddenError("Only the person who gave this job or the Boss can move it.")
    if j.status in ("verified", "cancelled"):
        raise ServiceError("This job is closed.")
    new = db.get(User, editor_id)
    if new is None or not is_editor(new, j.kind):
        raise ServiceError(f"Choose a {_who(j)}.", field="editor_id")
    if new.id == j.editor_id:
        raise ServiceError(f"{new.full_name} already has this job.", field="editor_id")
    if not _can_give_to(db, user, new):
        raise ForbiddenError(f"You can't give jobs to {new.full_name}.")
    old = j.editor
    j.editor_id = new.id
    if j.status in CHECKING:
        j.status = "in_progress"
    db.flush()
    db.refresh(j)
    _event(db, j, user, "reassigned", f"From {old.full_name} to {new.full_name}" + (f" — {note.strip()[:500]}" if note and note.strip() else ""))
    log_activity(db, actor_id=user.id, action=f"{j.kind}.job_reassigned", entity_type="video_job", entity_id=j.id,
                 details={"from": old.full_name, "to": new.full_name}, ip_address=ip)
    _notify(db, j, {new.id}, f"{KIND_LABEL[j.kind]} job moved to you", f"{_cname(j)}: {j.title} (was with {old.full_name})", user)
    _notify(db, j, {old.id}, f"{KIND_LABEL[j.kind]} job moved", f"{_cname(j)}: {j.title} now goes to {new.full_name}", user)
    return j


def cancel(db: Session, user: User, job_id: int, note: str | None, *, ip: str | None) -> VideoJob:
    j = _job(db, user, job_id)
    if not _may_manage(user, j):
        raise ForbiddenError("Only the person who gave this job or the Boss can cancel it.")
    if j.status in ("verified", "cancelled"):
        raise ServiceError("This job is already closed.")
    j.status = "cancelled"
    _event(db, j, user, "cancelled", (note or "").strip()[:1000] or None)
    log_activity(db, actor_id=user.id, action=f"{j.kind}.job_cancelled", entity_type="video_job", entity_id=j.id,
                 details={"client": _cname(j), "title": j.title}, ip_address=ip)
    _notify(db, j, {j.editor_id}, f"{KIND_LABEL[j.kind]} job cancelled", f"{_cname(j)}: {j.title}", user)
    db.flush()
    return j


def reopen(db: Session, user: User, job_id: int) -> VideoJob:
    j = _job(db, user, job_id)
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can reopen a closed job.")
    if j.status not in ("verified", "cancelled"):
        raise ServiceError("This job is still open.")
    if j.posted_on:
        raise ServiceError("This job is marked posted. Undo posted on the client's Marketing page first.")
    j.status, j.verified_at, j.verified_by_id, j.level1_at, j.level1_by_id = "in_progress", None, None, None, None
    _event(db, j, user, "reopened")
    _notify(db, j, {j.editor_id}, f"{KIND_LABEL[j.kind]} job reopened", f"{_cname(j)}: {j.title}", user)
    db.flush()
    return j


def comment(db: Session, user: User, job_id: int, text: str) -> VideoJob:
    j = _job(db, user, job_id)
    text = (text or "").strip()[:2000]
    if not text:
        raise ServiceError("Write a comment.")
    _event(db, j, user, "comment", text)
    others = {j.editor_id, j.giver_id} - {user.id}
    _notify(db, j, others, f"Comment on {_cname(j)}: {j.title}", f"{user.full_name}: {text}", user)
    db.flush()
    return j


# ----------------------------------------------------------------------------- files (resumable, up to 5 GB)

def _check_upload_rights(user: User, j: VideoJob, kind: str) -> None:
    closed = j.status in ("verified", "cancelled")
    if closed:
        raise ServiceError("This job is closed.")
    if kind == "output":
        if not (j.editor_id == user.id or is_boss(user)):
            raise ForbiddenError(f"Only the {_who(j)} on this job uploads the finished files.")
        if j.status in CHECKING:
            raise ServiceError("The job is being checked. Wait for it to be approved or sent back.")
    elif kind == "reference":
        if not _may_manage(user, j) and j.editor_id != user.id:
            raise ForbiddenError("You can't add files to this job.")
    else:
        raise ServiceError("Unknown file type.")


def start_upload(db: Session, user: User, job_id: int, *, name: str, size: int, kind: str) -> dict:
    j = _job(db, user, job_id)
    _check_upload_rights(user, j, kind)
    name = " ".join((name or "").replace("/", "_").replace("\\", "_").split())[:255]
    if not name:
        raise ServiceError("The file has no name.", field="file")
    if _ext(name) in BLOCKED:
        raise ServiceError(f"Program files (.{_ext(name)}) can't be uploaded, for safety. Put it in a ZIP.", field="file")
    if size <= 0:
        raise ServiceError("The file is empty.", field="file")
    if size > MAX_FILE:
        raise ServiceError(f"The file is {_gb(size)}. The limit is 5 GB a file — export it smaller or split it.", field="file")
    try:
        free = shutil.disk_usage(root()).free
    except OSError:
        free = None
    if free is not None and size + DISK_MARGIN > free:
        raise ServiceError(f"Not enough space on the CRM disk ({_gb(free)} free). Ask the Boss to clear old files.",
                           field="file")
    _cleanup_stale(db)
    up = VideoJobUpload(id=secrets.token_hex(16), job_id=j.id, user_id=user.id, kind=kind, name=name, size_bytes=size,
                        received_bytes=0)
    db.add(up)
    db.flush()
    _part(up.id).write_bytes(b"")
    if kind == "output" and j.editor_id == user.id and j.status in ("assigned", "returned"):
        j.status = "in_progress"
        _event(db, j, user, "started")
    return {"upload_id": up.id, "received_bytes": 0, "chunk_size": CHUNK}


def _upload(db: Session, user: User, job_id: int, upload_id: str) -> VideoJobUpload:
    up = db.get(VideoJobUpload, upload_id)
    if up is None or up.user_id != user.id or up.job_id != job_id:
        raise NotFoundError("Upload not found. Start it again.")
    return up


def upload_status(db: Session, user: User, job_id: int, upload_id: str) -> dict:
    up = _upload(db, user, job_id, upload_id)
    return {"upload_id": up.id, "received_bytes": up.received_bytes, "size_bytes": up.size_bytes}


def upload_chunk(db: Session, user: User, job_id: int, upload_id: str, offset: int, data: bytes) -> dict:
    up = _upload(db, user, job_id, upload_id)
    if offset != up.received_bytes:
        return {"upload_id": up.id, "received_bytes": up.received_bytes, "done": False, "resync": True}
    if len(data) > CHUNK or up.received_bytes + len(data) > up.size_bytes:
        raise ServiceError("This piece doesn't fit the file. Start the upload again.")
    part = _part(up.id)
    with part.open("r+b" if part.exists() else "wb") as fh:
        fh.seek(offset)
        fh.write(data)
        fh.truncate()
    up.received_bytes += len(data)
    up.updated_at = utcnow()
    if up.received_bytes < up.size_bytes:
        db.flush()
        return {"upload_id": up.id, "received_bytes": up.received_bytes, "done": False}
    f = _finish(db, user, up)
    return {"upload_id": upload_id, "received_bytes": f.size_bytes, "done": True, "file_id": f.id}


def _finish(db: Session, user: User, up: VideoJobUpload) -> VideoJobFile:
    part = _part(up.id)
    size = part.stat().st_size
    if size != up.size_bytes:
        raise ServiceError("The upload is incomplete. Start it again.")
    j = db.get(VideoJob, up.job_id)
    h = hashlib.sha256()
    with part.open("rb") as fh:
        for block in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            h.update(block)
    ext = _ext(up.name)
    stored = secrets.token_hex(16) + (f".{ext}" if ext and len(ext) <= 10 else "")
    shutil.move(str(part), str(job_dir(up.job_id) / stored))
    f = VideoJobFile(job_id=up.job_id, kind=up.kind, name=up.name, stored_filename=stored,
                     content_type=mimetypes.guess_type(up.name)[0] or "application/octet-stream", size_bytes=size,
                     sha256=h.hexdigest(), uploaded_by_id=user.id)
    if up.kind == "output" and _is_pdf(f):  # v2.114: each page of a finished PDF is one graphic
        f.page_count = pdf_pages(job_dir(up.job_id) / stored) or 0
    db.add(f)
    db.delete(up)
    if j is not None:
        pages = f" · {f.page_count} page{'s' if f.page_count != 1 else ''}" if f.page_count else ""
        _event(db, j, user, "file_added", f"{up.name} ({_gb(size)}{pages}){' — reference' if up.kind == 'reference' else ''}")
    db.flush()
    return f


def cancel_upload(db: Session, user: User, job_id: int, upload_id: str) -> None:
    up = db.get(VideoJobUpload, upload_id)
    if up is not None and up.user_id == user.id and up.job_id == job_id:
        _part(up.id).unlink(missing_ok=True)
        db.delete(up)


def _cleanup_stale(db: Session) -> None:
    """Uploads left unfinished for 3 days are removed."""
    for up in db.scalars(select(VideoJobUpload).where(VideoJobUpload.updated_at < utcnow() - timedelta(days=3))).all():
        _part(up.id).unlink(missing_ok=True)
        db.delete(up)


def remove_file(db: Session, user: User, job_id: int, file_id: int, *, ip: str | None) -> None:
    j = _job(db, user, job_id)
    f = db.get(VideoJobFile, file_id)
    if f is None or f.job_id != j.id or f.deleted_at is not None:
        raise NotFoundError("File not found.")
    closed = j.status in ("verified", "cancelled")
    if not is_boss(user):
        if f.uploaded_by_id != user.id:
            raise ForbiddenError("You can only remove files you uploaded.")
        if closed or j.status in CHECKING:
            raise ServiceError("Files can't be removed while the job is being checked or after it's closed.")
    f.deleted_at = utcnow()
    (job_dir(j.id) / f.stored_filename).unlink(missing_ok=True)  # free the disk space now
    _event(db, j, user, "file_removed", f.name)
    log_activity(db, actor_id=user.id, action="video.file_removed", entity_type="video_job", entity_id=j.id,
                 details={"file": f.name, "size": f.size_bytes}, ip_address=ip)
    db.flush()


def file_path(db: Session, user: User, job_id: int, file_id: int, *, download: bool, ip: str | None) -> tuple[Path, VideoJobFile]:
    j = _job(db, user, job_id)
    f = db.get(VideoJobFile, file_id)
    if f is None or f.job_id != j.id or f.deleted_at is not None:
        raise NotFoundError("File not found.")
    path = job_dir(j.id) / f.stored_filename
    if not path.exists():
        raise NotFoundError("The file is missing on the server.")
    if download:
        log_activity(db, actor_id=user.id, action="video.file_downloaded", entity_type="video_job", entity_id=j.id,
                     details={"file": f.name, "file_id": f.id}, ip_address=ip)
    return path, f


# ----------------------------------------------------------------------------- posting (v2.46, from Marketing)

def _social_ok(user: User, c: MkClient) -> bool:
    return is_boss(user) or any(h.user_id == user.id and h.area == "social" for h in c.handlers)


def mark_posted(db: Session, user: User, job_id: int, *, posted_on: date, platform: str | None, link: str | None,
                ip: str | None, client_id: int | None = None) -> VideoJob:
    """The client's Posts & Reels handler (or the Boss) records that a client-approved design / video went live.
    It also records a 'work done' entry so the monthly plan counts it."""
    from app.models import MkItem
    from app.services.tasks import today

    j = db.get(VideoJob, job_id)
    if j is None or j.mk_client is None or (client_id is not None and j.mk_client_id != client_id):
        raise NotFoundError("Job not found.")
    if not _social_ok(user, j.mk_client):
        raise ForbiddenError("Only the client's Posts & Reels handler or the Boss marks it posted.")
    if j.status != "verified":
        raise ServiceError("Only client-approved work can be posted.")
    if j.posted_on:
        raise ServiceError("It is already marked posted.")
    if posted_on > today():
        raise ServiceError("The posting date can't be in the future.", field="posted_on")
    link = (link or "").strip()[:500] or None
    if link and not link.lower().startswith(("http://", "https://")):
        link = "https://" + link
    j.posted_on, j.posted_platform, j.posted_link = posted_on, (platform or "").strip()[:30] or None, link
    j.posted_by_id, j.posted_at = user.id, utcnow()
    item_kind = "reel" if (j.kind == "video" or j.category == "reel") else "post"
    n = posts_of(j, slide_counts(db, [j.id]))  # v2.57: a carousel of 8 slides = 8 posts in the monthly plan
    code = f"{'GJ' if j.kind == 'graphic' else 'VJ'}-{j.id:04d}"
    for i in range(1, n + 1):
        title = j.title if n == 1 else f"{j.title} — slide {i} of {n}"
        db.add(MkItem(client_id=j.mk_client_id, month=posted_on.replace(day=1), kind=item_kind, done_on=posted_on,
                      platform=j.posted_platform, title=title[:200], link=link, note=code, done_by_id=user.id, job_id=j.id))
    _event(db, j, user, "posted", " · ".join(x for x in (j.posted_platform, posted_on.strftime("%d %b %Y"), link) if x))
    log_activity(db, actor_id=user.id, action=f"{j.kind}.job_posted", entity_type="video_job", entity_id=j.id,
                 details={"client": _cname(j), "title": j.title, "platform": j.posted_platform}, ip_address=ip)
    db.flush()
    return j


def unpost(db: Session, user: User, job_id: int, *, ip: str | None, client_id: int | None = None) -> VideoJob:
    from app.models import MkItem

    j = db.get(VideoJob, job_id)
    if j is None or j.mk_client is None or (client_id is not None and j.mk_client_id != client_id):
        raise NotFoundError("Job not found.")
    if not _social_ok(user, j.mk_client):
        raise ForbiddenError("Only the client's Posts & Reels handler or the Boss can change this.")
    if not j.posted_on:
        raise ServiceError("It isn't marked posted.")
    for it in db.scalars(select(MkItem).where(MkItem.job_id == j.id)).all():
        db.delete(it)
    j.posted_on = j.posted_platform = j.posted_link = j.posted_by_id = j.posted_at = None
    _event(db, j, user, "unposted")
    log_activity(db, actor_id=user.id, action=f"{j.kind}.job_unposted", entity_type="video_job", entity_id=j.id,
                 details={"client": _cname(j), "title": j.title}, ip_address=ip)
    db.flush()
    return j


def slide_counts(db: Session, job_ids: list[int]) -> dict[int, int]:
    """v2.57: the number of finished images on each job (a carousel's slides)."""
    if not job_ids:
        return {}
    rows = db.execute(select(VideoJobFile.job_id, func.count(VideoJobFile.id))
                      .where(VideoJobFile.job_id.in_(job_ids), VideoJobFile.kind == "output",
                             VideoJobFile.deleted_at.is_(None), VideoJobFile.content_type.like("image/%"))
                      .group_by(VideoJobFile.job_id)).all()
    return {jid: n for jid, n in rows}


def posts_of(j: VideoJob, slides: dict[int, int]) -> int:
    """v2.57 (Boss, 10 Dec 2026): every slide of a carousel counts as one post — a carousel of 8 slides = 8 posts.
    Slides are the finished images uploaded on the job; any other design or video counts as 1."""
    return max(1, slides.get(j.id, 0)) if j.category == "carousel" else 1


# ----------------------------------------------------------------------------- v2.114: graphics count (designer's work)
# Boss (1 Jan 2027): designers upload finished graphics as PDFs and one PDF can hold several graphics, so a designer's work
# counts every graphic: each finished image = 1, each finished PDF = its number of pages. Other files (PSD, ZIP, video)
# don't add to it; a graphic job always counts at least 1. The Boss can correct a job's count. Only the designer's work
# (Design Analytics) uses this — the client's monthly plan and client page keep counting posts as before.

PDF_TYPE = "application/pdf"


def _is_pdf(f: VideoJobFile) -> bool:
    return f.content_type == PDF_TYPE or (f.name or "").lower().endswith(".pdf")


def pdf_pages(path: Path) -> int | None:
    """Number of pages in a PDF, or None if it can't be read."""
    try:
        from pypdf import PdfReader  # type: ignore
        return len(PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001 — not installed or unreadable: try pdfplumber
        pass
    try:
        import pdfplumber  # type: ignore
        with pdfplumber.open(str(path)) as pdf:
            return len(pdf.pages)
    except Exception:  # noqa: BLE001
        return None


def file_graphics(f: VideoJobFile) -> int:
    """How many graphics one finished file is: an image = 1, a PDF = its pages (1 if unknown), anything else = 0."""
    if f.kind != "output" or f.deleted_at is not None:
        return 0
    if _is_pdf(f):
        return max(1, f.page_count or 1)
    return 1 if (f.content_type or "").startswith("image/") else 0


def _fill_page_counts(db: Session, files: list[VideoJobFile], limit: int = 300) -> None:
    """PDFs uploaded before v2.114 have no page count yet: read them once and save it (in a session of its own, so the
    caller's objects aren't expired). A PDF that can't be read is saved as 0 = counts as 1."""
    todo = [f for f in files if _is_pdf(f) and f.page_count is None][:limit]
    if not todo:
        return
    found: dict[int, int] = {}
    for f in todo:
        path = root() / str(int(f.job_id)) / f.stored_filename
        n = pdf_pages(path) if path.exists() else None
        found[f.id] = n or 0
        f.page_count = n or 0
    from sqlalchemy import update
    with Session(bind=db.get_bind()) as s:
        for fid, n in found.items():
            s.execute(update(VideoJobFile).where(VideoJobFile.id == fid).values(page_count=n))
        s.commit()
    for f in todo:  # the caller's copies already carry the value; don't let a later flush write them again
        try:
            from sqlalchemy.orm.attributes import set_committed_value
            set_committed_value(f, "page_count", f.page_count)
        except Exception:  # noqa: BLE001
            pass


def graphics_counts(db: Session, job_ids: list[int]) -> dict[int, int]:
    """v2.114: graphics counted from the finished files of each job."""
    if not job_ids:
        return {}
    files = list(db.scalars(select(VideoJobFile).where(VideoJobFile.job_id.in_(job_ids), VideoJobFile.kind == "output",
                                                      VideoJobFile.deleted_at.is_(None))))
    _fill_page_counts(db, files)
    out: dict[int, int] = {}
    for f in files:
        out[f.job_id] = out.get(f.job_id, 0) + file_graphics(f)
    return out


def graphics_of(j: VideoJob, counts: dict[int, int]) -> int:
    """A designer's work for one job: the Boss's correction if set, else the graphics in its files (at least 1).
    Videos count 1 each."""
    if j.kind != "graphic":
        return 1
    if j.graphics_count is not None:
        return j.graphics_count
    return max(1, counts.get(j.id, 0))


def set_graphics_count(db: Session, user: User, job_id: int, count: int | None) -> None:
    """The Boss corrects how many graphics a job counts as (None = count from the files again)."""
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can correct the graphics count.")
    j = _job(db, user, job_id)
    if j.kind != "graphic":
        raise ServiceError("Only graphic jobs have a graphics count.")
    if count is not None and not (1 <= int(count) <= 500):
        raise ServiceError("Write a number from 1 to 500.", field="count")
    auto = graphics_of(j, graphics_counts(db, [j.id])) if j.graphics_count is None else None
    before = j.graphics_count if j.graphics_count is not None else auto
    if count is None:
        j.graphics_count = j.graphics_count_by_id = j.graphics_count_at = None
        _event(db, j, user, "graphics_count", f"went back to counting from the files (was {before})")
    else:
        j.graphics_count = int(count)
        j.graphics_count_by_id = user.id
        j.graphics_count_at = utcnow()
        _event(db, j, user, "graphics_count", f"set the count to {int(count)} graphic{'s' if int(count) != 1 else ''}"
                                              f" (was {before})")
    db.flush()


def client_jobs(db: Session, user: User, client_id: int) -> dict:
    """For the Marketing client page: client-approved designs / videos (ready to post and posted) and the pipeline."""
    from app.services import marketing as mk

    c = mk._client(db, user, client_id)
    jobs = list(db.scalars(select(VideoJob).options(selectinload(VideoJob.editor))
                           .where(VideoJob.mk_client_id == c.id, VideoJob.status != "cancelled")
                           .order_by(VideoJob.job_date.desc(), VideoJob.id.desc()).limit(500)))
    files: dict[int, list[VideoJobFile]] = {}
    if jobs:
        for f in db.scalars(select(VideoJobFile).where(VideoJobFile.job_id.in_([j.id for j in jobs]),
                                                       VideoJobFile.kind == "output", VideoJobFile.deleted_at.is_(None))
                            .order_by(VideoJobFile.id)):
            files.setdefault(f.job_id, []).append(f)

    slides = slide_counts(db, [j.id for j in jobs])  # v2.57: a carousel counts one post per slide
    w = lambda j: posts_of(j, slides)  # noqa: E731

    def row(j: VideoJob) -> dict:
        return {"id": j.id, "code": f"{'GJ' if j.kind == 'graphic' else 'VJ'}-{j.id:04d}", "kind": j.kind,
                "posts": w(j),
                "title": j.title, "category": j.category, "category_label": CATEGORIES.get(j.category or "", ""),
                "job_date": j.job_date.isoformat(), "status": j.status, "status_label": STATUS[j.status],
                "editor": j.editor.full_name if j.editor else None,
                "internal_rejections": j.internal_rejections, "client_rejections": j.client_rejections,
                "posted_on": j.posted_on.isoformat() if j.posted_on else None, "posted_platform": j.posted_platform,
                "posted_link": j.posted_link,
                "files": [{"id": f.id, "name": f.name, "content_type": f.content_type, "inline": f.content_type in INLINE,
                           "url": f"/api/marketing/clients/{c.id}/jobs/{j.id}/files/{f.id}"} for f in files.get(j.id, [])]}

    approved = [j for j in jobs if j.status == "verified"]
    return {"ready": [row(j) for j in approved if not j.posted_on],
            "posted": [row(j) for j in approved if j.posted_on],
            "in_progress": [row(j) for j in jobs if j.status in OPEN],
            "counts": {"approved": sum(w(j) for j in approved), "posted": sum(w(j) for j in approved if j.posted_on),
                       "left": sum(w(j) for j in approved if not j.posted_on),
                       "in_progress": sum(w(j) for j in jobs if j.status in OPEN)},
            "can_post": _social_ok(user, c), "platforms": ["Instagram", "Facebook", "YouTube", "LinkedIn", "GMB",
                                                           "Website", "X (Twitter)", "Pinterest", "WhatsApp"]}


def client_job_file(db: Session, user: User, client_id: int, job_id: int, file_id: int) -> tuple[Path, VideoJobFile]:
    from app.services import marketing as mk

    c = mk._client(db, user, client_id)
    j = db.get(VideoJob, job_id)
    f = db.get(VideoJobFile, file_id)
    if j is None or j.mk_client_id != c.id or f is None or f.job_id != j.id or f.deleted_at is not None or f.kind != "output":
        raise NotFoundError("File not found.")
    path = job_dir(j.id) / f.stored_filename
    if not path.exists():
        raise NotFoundError("The file is missing on the server.")
    return path, f
