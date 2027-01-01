"""v2.31: Video Jobs (Video Editor work role)."""
from datetime import date

from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import video_jobs as svc

router = APIRouter(tags=["video-jobs"])


@router.get("/video-jobs/people")
def people(user: CurrentUser, db: DbDep, kind: str = Query(default="video", pattern="^(video|graphic)$")) -> dict:
    return svc.people(db, user, kind)


# --------------------------------------------------------------------------- clients

class ClientIn(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=300)
    hidden: bool | None = None


@router.get("/video-clients")
def clients(user: CurrentUser, db: DbDep, q: str | None = Query(default=None, max_length=60),
            include_hidden: bool = False, kind: str = Query(default="video", pattern="^(video|graphic)$")) -> list[dict]:
    return svc.list_clients(db, user, q=q, include_hidden=include_hidden, kind=kind)


@router.post("/video-clients", status_code=201)
def create_client(payload: ClientIn, request: Request, user: CurrentUser, db: DbDep, kind: str = Query(default="video", pattern="^(video|graphic)$")) -> dict:
    c = svc.create_client(db, user, payload.model_dump(), ip=client_ip(request), kind=kind)
    db.commit()
    return svc.client_out(c)


@router.patch("/video-clients/{client_id}")
def update_client(client_id: int, payload: ClientIn, request: Request, user: CurrentUser, db: DbDep, kind: str = Query(default="video", pattern="^(video|graphic)$")) -> dict:
    c = svc.update_client(db, user, client_id, payload.model_dump(exclude_unset=True), ip=client_ip(request), kind=kind)
    db.commit()
    return svc.client_out(c)


# --------------------------------------------------------------------------- jobs

class JobIn(BaseModel):
    client_id: int | None = None
    title: str | None = Field(default=None, max_length=160)
    instructions: str | None = Field(default=None, max_length=8000)
    due_date: date | None = None
    editor_id: int | None = None
    giver_id: int | None = None
    kind: str | None = Field(default=None, pattern="^(video|graphic)$")  # v2.46
    category: str | None = Field(default=None, max_length=20)
    job_date: date | None = None


class NoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class ReassignIn(BaseModel):
    editor_id: int
    note: str | None = Field(default=None, max_length=500)


@router.get("/video-jobs")
def jobs(user: CurrentUser, db: DbDep, tab: str = Query(default="active", pattern="^(active|to_check|completed|cancelled)$"),
         client_id: int | None = None, editor_id: int | None = None,
         q: str | None = Query(default=None, max_length=60), kind: str = Query(default="video", pattern="^(video|graphic)$")) -> dict:
    return svc.list_jobs(db, user, tab=tab, client_id=client_id, editor_id=editor_id, q=q, kind=kind)


@router.post("/video-jobs", status_code=201)
def create_job(payload: JobIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    j = svc.create_job(db, user, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return {"id": j.id}


@router.get("/video-jobs/{job_id}")
def job(job_id: int, user: CurrentUser, db: DbDep) -> dict:
    return svc.detail(db, user, job_id)


@router.patch("/video-jobs/{job_id}")
def update_job(job_id: int, payload: JobIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.update_job(db, user, job_id, payload.model_dump(exclude_unset=True, exclude={"editor_id", "giver_id", "kind"}),
                   ip=client_ip(request))
    db.commit()
    return svc.detail(db, user, job_id)


def _done(db, user, job_id: int) -> dict:
    db.commit()
    return svc.detail(db, user, job_id)


@router.post("/video-jobs/{job_id}/start")
def start(job_id: int, user: CurrentUser, db: DbDep) -> dict:
    svc.start(db, user, job_id)
    return _done(db, user, job_id)


@router.post("/video-jobs/{job_id}/submit")
def submit(job_id: int, payload: NoteIn, user: CurrentUser, db: DbDep) -> dict:
    svc.submit(db, user, job_id, payload.note)
    return _done(db, user, job_id)


@router.post("/video-jobs/{job_id}/verify")
def verify(job_id: int, payload: NoteIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.verify(db, user, job_id, payload.note, ip=client_ip(request))
    return _done(db, user, job_id)


class ClientDecisionIn(BaseModel):
    approved: bool
    feedback: str | None = Field(default=None, max_length=1000)


@router.post("/video-jobs/{job_id}/client-decision")
def client_decision(job_id: int, payload: ClientDecisionIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    """v2.46 level 2: the assignee records the client's answer."""
    svc.client_decision(db, user, job_id, payload.approved, payload.feedback, ip=client_ip(request))
    return _done(db, user, job_id)


@router.post("/video-jobs/{job_id}/send-back")
def send_back(job_id: int, payload: NoteIn, user: CurrentUser, db: DbDep) -> dict:
    svc.send_back(db, user, job_id, payload.note or "")
    return _done(db, user, job_id)


@router.post("/video-jobs/{job_id}/reassign")
def reassign(job_id: int, payload: ReassignIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.reassign(db, user, job_id, payload.editor_id, payload.note, ip=client_ip(request))
    return _done(db, user, job_id)


@router.post("/video-jobs/{job_id}/cancel")
def cancel(job_id: int, payload: NoteIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.cancel(db, user, job_id, payload.note, ip=client_ip(request))
    return _done(db, user, job_id)


@router.post("/video-jobs/{job_id}/reopen")
def reopen(job_id: int, user: CurrentUser, db: DbDep) -> dict:
    svc.reopen(db, user, job_id)
    return _done(db, user, job_id)


class GraphicsCountIn(BaseModel):
    count: int | None = Field(default=None, ge=1, le=500)


@router.put("/video-jobs/{job_id}/graphics-count")
def graphics_count(job_id: int, payload: GraphicsCountIn, user: CurrentUser, db: DbDep) -> dict:
    """v2.114: the Boss corrects how many graphics a job counts as (count null = count from the files again)."""
    svc.set_graphics_count(db, user, job_id, payload.count)
    return _done(db, user, job_id)


@router.post("/video-jobs/{job_id}/comments")
def comment(job_id: int, payload: NoteIn, user: CurrentUser, db: DbDep) -> dict:
    svc.comment(db, user, job_id, payload.note or "")
    return _done(db, user, job_id)


# --------------------------------------------------------------------------- files (resumable)

class UploadStart(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0)
    kind: str = Field(pattern="^(reference|output)$")


@router.post("/video-jobs/{job_id}/uploads")
def upload_start(job_id: int, payload: UploadStart, user: CurrentUser, db: DbDep) -> dict:
    out = svc.start_upload(db, user, job_id, name=payload.name, size=payload.size, kind=payload.kind)
    db.commit()
    return out


@router.get("/video-jobs/{job_id}/uploads/{upload_id}")
def upload_status(job_id: int, upload_id: str, user: CurrentUser, db: DbDep) -> dict:
    return svc.upload_status(db, user, job_id, upload_id)


@router.put("/video-jobs/{job_id}/uploads/{upload_id}")
async def upload_chunk(job_id: int, upload_id: str, request: Request, user: CurrentUser, db: DbDep,
                       offset: int = Query(ge=0)) -> dict:
    """One piece of the file, as the raw request body (application/octet-stream)."""
    data = await request.body()
    out = svc.upload_chunk(db, user, job_id, upload_id, offset, data)
    db.commit()
    return out


@router.delete("/video-jobs/{job_id}/uploads/{upload_id}")
def upload_cancel(job_id: int, upload_id: str, user: CurrentUser, db: DbDep) -> dict:
    svc.cancel_upload(db, user, job_id, upload_id)
    db.commit()
    return {"ok": True}


@router.delete("/video-jobs/{job_id}/files/{file_id}")
def remove_file(job_id: int, file_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.remove_file(db, user, job_id, file_id, ip=client_ip(request))
    return _done(db, user, job_id)


@router.get("/video-jobs/{job_id}/files/{file_id}")
def get_file(job_id: int, file_id: int, request: Request, user: CurrentUser, db: DbDep, download: bool = False):
    path, f = svc.file_path(db, user, job_id, file_id, download=download, ip=client_ip(request))
    db.commit()
    show = not download and f.content_type in svc.INLINE
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if show:
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; media-src 'self'"
    # FileResponse supports Range requests, so big videos play and seek without downloading everything first
    return FileResponse(path, media_type=f.content_type if show else "application/octet-stream", filename=f.name,
                        content_disposition_type="inline" if show else "attachment", headers=headers)



# --------------------------------------------------------------------------- v2.46: from the Marketing client page

class PostedIn(BaseModel):
    posted_on: date
    platform: str | None = Field(default=None, max_length=30)
    link: str | None = Field(default=None, max_length=500)


@router.get("/marketing/clients/{client_id}/jobs")
def client_jobs(client_id: int, user: CurrentUser, db: DbDep) -> dict:
    return svc.client_jobs(db, user, client_id)


@router.post("/marketing/clients/{client_id}/jobs/{job_id}/posted")
def mark_posted(client_id: int, job_id: int, payload: PostedIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.client_jobs(db, user, client_id)  # access check
    svc.mark_posted(db, user, job_id, posted_on=payload.posted_on, platform=payload.platform, link=payload.link,
                    ip=client_ip(request), client_id=client_id)
    db.commit()
    return svc.client_jobs(db, user, client_id)


@router.post("/marketing/clients/{client_id}/jobs/{job_id}/unpost")
def unpost(client_id: int, job_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.client_jobs(db, user, client_id)
    svc.unpost(db, user, job_id, ip=client_ip(request), client_id=client_id)
    db.commit()
    return svc.client_jobs(db, user, client_id)


@router.get("/marketing/clients/{client_id}/jobs/{job_id}/files/{file_id}")
def client_job_file(client_id: int, job_id: int, file_id: int, user: CurrentUser, db: DbDep):
    path, f = svc.client_job_file(db, user, client_id, job_id, file_id)
    show = f.content_type in svc.INLINE
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    if show:
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; media-src 'self'"
    return FileResponse(path, media_type=f.content_type if show else "application/octet-stream", filename=f.name,
                        content_disposition_type="inline" if show else "attachment", headers=headers)
