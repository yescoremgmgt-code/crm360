"""v2.117: WhatsApp Leads (phase 1) — MSG91's inbound webhook (public, checked by a secret header) and the leads page."""
import logging
from datetime import date

from fastapi import APIRouter, BackgroundTasks, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, JSONResponse, Response

from app.api.deps import CurrentUser, DbDep, client_ip
from app.core.config import get_settings
from pydantic import BaseModel, Field

from app.services import wa_leads as svc
from app.services import wa_marking as wm

router = APIRouter(tags=["wa-leads"])
logger = logging.getLogger("coreteam360.wa_leads")


@router.post("/webhooks/msg91/whatsapp", include_in_schema=False)
async def msg91_inbound(request: Request, background: BackgroundTasks, db: DbDep):
    """MSG91 "On Inbound Request Received". Save raw, answer 200 at once, process after the answer.
    MSG91 pauses a webhook after a 4XX (except 429), so a real MSG91 request always gets 200 — even one we can't read
    (it is saved as an error for review). Only a request without the right secret header gets 401."""
    s = get_settings()
    if not svc.secret_ok(request.headers.get(s.msg91_webhook_header)):
        logger.warning("WhatsApp webhook: request without the right secret header from %s", client_ip(request))
        return JSONResponse(status_code=401, content={"error": {"code": "unauthorized", "message": "Not allowed."}})
    body = await request.body()
    ids = svc.save_raw(db, body, request.headers.get("content-type"), client_ip(request))
    db.commit()  # if saving fails the error handler answers 500 -> MSG91 tries again
    background.add_task(svc.process_events, ids)
    return {"ok": True}


def _f(search, status, number, ad, date_from, date_to) -> dict:
    return {"search": search, "status": status, "number": number, "ad": ad,
            "date_from": date_from.isoformat() if date_from else None, "date_to": date_to.isoformat() if date_to else None}


@router.get("/wa-leads")
def leads(user: CurrentUser, db: DbDep, search: str | None = None, status: str | None = None, number: str | None = None,
          ad: str | None = None, date_from: date | None = None, date_to: date | None = None, page: int = 1) -> dict:
    return jsonable_encoder(svc.list_leads(db, user, page=page, **_f(search, status, number, ad, date_from, date_to)))


@router.get("/wa-leads/export")
def export(user: CurrentUser, db: DbDep, search: str | None = None, status: str | None = None, number: str | None = None,
           ad: str | None = None, date_from: date | None = None, date_to: date | None = None):
    body = svc.to_xlsx(db, user, **_f(search, status, number, ad, date_from, date_to))
    return Response(content=body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="whatsapp-leads-{date.today():%Y%m%d}.xlsx"',
                             "Cache-Control": "no-store"})


@router.get("/wa-leads/events")
def events(user: CurrentUser, db: DbDep, status: str | None = None, page: int = 1) -> dict:
    return jsonable_encoder(svc.list_events(db, user, status=status, page=page))


@router.post("/wa-leads/events/{event_id}/reprocess")
def reprocess(event_id: int, user: CurrentUser, db: DbDep, background: BackgroundTasks) -> dict:
    out = svc.reprocess(db, user, event_id)
    db.commit()
    if out.get("media_message_id"):
        background.add_task(svc.save_media, out["media_message_id"])
    return out


class MarkIn(BaseModel):  # v2.118
    lead_ids: list[int] = Field(min_length=1, max_length=500)
    status: str = Field(pattern=r"^(doctor|printer|other)$")
    note: str | None = Field(default=None, max_length=300)


@router.post("/wa-leads/mark")
def mark(payload: MarkIn, user: CurrentUser, db: DbDep) -> dict:
    """Doctor / Printer / Other for one or many leads. Nothing goes to Meta here (v2.120) — only "Send to Meta" sends."""
    queued = wm.mark(db, user, payload.lead_ids, payload.status, payload.note)
    db.commit()
    return {"ok": True, "queued": len(queued)}


class SendIn(BaseModel):  # v2.120
    lead_ids: list[int] | None = Field(default=None, max_length=500)


@router.post("/wa-leads/meta-send")
def meta_send(payload: SendIn, user: CurrentUser, db: DbDep) -> dict:
    """v2.120: "Send to Meta" — sends the marked leads' calls that haven't gone yet (all, or only the chosen leads)."""
    out = wm.send_now(db, user, payload.lead_ids)
    db.commit()
    return out


@router.get("/wa-leads/meta-log")
def meta_log(user: CurrentUser, db: DbDep, status: str | None = None, page: int = 1) -> dict:
    return jsonable_encoder(wm.list_jobs(db, user, status=status, page=page))


@router.post("/wa-leads/meta-log/{job_id}/retry")
def meta_retry(job_id: int, user: CurrentUser, db: DbDep) -> dict:
    out = wm.retry(db, user, job_id)
    db.commit()
    return out


@router.get("/wa-leads/messages/{message_id}/file")
def message_file(message_id: int, user: CurrentUser, db: DbDep):
    path, name, ctype = svc.media_path(db, user, message_id)
    inline = ctype.startswith(("image/", "audio/", "video/"))
    return FileResponse(path, media_type=ctype, filename=name, content_disposition_type="inline" if inline else "attachment",
                        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@router.get("/wa-leads/{lead_id}")
def lead(lead_id: int, user: CurrentUser, db: DbDep) -> dict:
    return jsonable_encoder(svc.lead_detail(db, user, lead_id))
