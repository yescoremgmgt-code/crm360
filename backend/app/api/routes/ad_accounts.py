"""v2.18: Ad Accounts — clients whose ads we run (ad spend, payments received, our fee)."""
from datetime import date

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import ad_accounts as svc

router = APIRouter(tags=["ad-accounts"])


@router.get("/ads/me")
def ads_me(user: CurrentUser) -> dict:
    return {"allowed": svc.can_use(user), "is_boss": svc.is_boss(user)}


@router.get("/ads/options")
def ads_options(user: CurrentUser, db: DbDep) -> dict:
    return svc.options(db, user)


@router.get("/ads/summary")
def ads_summary(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None) -> dict:
    return svc.summary(db, user, start=start, end=end)


class ClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    business_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=80)
    business_type: str | None = Field(default=None, max_length=80)
    handled_by_id: int | None = None
    opening_balance: str | None = Field(default=None, max_length=20)
    default_fee: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=4000)
    is_active: bool | None = None


@router.get("/ads/clients")
def ads_clients(user: CurrentUser, db: DbDep, q: str | None = Query(default=None, max_length=100),
                include_inactive: bool = False) -> list[dict]:
    return svc.list_clients(db, user, q=q, include_inactive=include_inactive)


@router.post("/ads/clients")
def ads_client_create(payload: ClientIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    c = svc.create_client(db, user, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return {"id": c.id}


@router.put("/ads/clients/{client_id}")
def ads_client_update(client_id: int, payload: ClientIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    c = svc.update_client(db, user, client_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return {"id": c.id}


@router.get("/ads/clients/{client_id}")
def ads_client_statement(client_id: int, user: CurrentUser, db: DbDep, start: date | None = None,
                         end: date | None = None, platform: str | None = Query(default=None, max_length=20),
                         kind: str | None = Query(default=None, max_length=10)) -> dict:
    return svc.statement(db, user, client_id, start=start, end=end, platform=platform or None, kind=kind or None)


@router.get("/ads/clients/{client_id}/statement.pdf")
def ads_client_pdf(client_id: int, user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None,
                   download: bool = True):
    body, name = svc.statement_pdf(db, user, client_id, start=start, end=end)
    kind = "attachment" if download else "inline"
    return Response(content=body, media_type="application/pdf",
                    headers={"Content-Disposition": f'{kind}; filename="{name}"', "Cache-Control": "no-store"})


def _form(kind, entry_date, amount, platform, period_to, campaign, mode, reference, description, note) -> dict:
    return {"kind": kind, "entry_date": entry_date, "amount": amount, "platform": platform or None,
            "period_to": period_to or None, "campaign": campaign, "mode": mode or None, "reference": reference,
            "description": description, "note": note}


@router.post("/ads/clients/{client_id}/entries")
async def ads_add_entry(
    client_id: int, request: Request, user: CurrentUser, db: DbDep,
    kind: str = Form(..., max_length=10), entry_date: str = Form(..., max_length=10), amount: str = Form(..., max_length=20),
    platform: str | None = Form(default=None, max_length=20), period_to: str | None = Form(default=None, max_length=10),
    campaign: str | None = Form(default=None, max_length=200), mode: str | None = Form(default=None, max_length=10),
    reference: str | None = Form(default=None, max_length=80), description: str | None = Form(default=None, max_length=200),
    note: str | None = Form(default=None, max_length=2000), file: UploadFile | None = File(default=None),
) -> dict:
    e = await svc.add_entry(db, user, client_id,
                            _form(kind, entry_date, amount, platform, period_to, campaign, mode, reference, description, note),
                            file if file is not None and file.filename else None, ip=client_ip(request))
    db.commit()
    return {"id": e.id}


@router.post("/ads/entries/{entry_id}/edit")
async def ads_edit_entry(
    entry_id: int, request: Request, user: CurrentUser, db: DbDep,
    kind: str = Form(..., max_length=10), entry_date: str = Form(..., max_length=10), amount: str = Form(..., max_length=20),
    platform: str | None = Form(default=None, max_length=20), period_to: str | None = Form(default=None, max_length=10),
    campaign: str | None = Form(default=""), mode: str | None = Form(default=None, max_length=10),
    reference: str | None = Form(default=""), description: str | None = Form(default=""),
    note: str | None = Form(default=""), remove_file: bool = Form(default=False),
    file: UploadFile | None = File(default=None),
) -> dict:
    e = await svc.edit_entry(db, user, entry_id,
                             _form(kind, entry_date, amount, platform, period_to or "", campaign, mode, reference,
                                   description, note),
                             file if file is not None and file.filename else None, remove_file=remove_file,
                             ip=client_ip(request))
    db.commit()
    return {"id": e.id}


class DeleteIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/ads/entries/{entry_id}/delete")
def ads_delete_entry(entry_id: int, payload: DeleteIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.delete_entry(db, user, entry_id, payload.reason, ip=client_ip(request))
    db.commit()
    return {"deleted": True}


@router.get("/ads/entries/{entry_id}/file")
def ads_entry_file(entry_id: int, user: CurrentUser, db: DbDep):
    path, e = svc.entry_file(db, user, entry_id)
    return FileResponse(path, media_type=e.content_type or "application/octet-stream", filename=e.original_filename,
                        content_disposition_type="inline",
                        headers={"Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'",
                                 "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
