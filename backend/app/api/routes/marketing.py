"""v2.39: digital marketing deliverables (YCE Network)."""
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import marketing as svc

router = APIRouter(tags=["marketing"])


class ClientIn(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=20)
    business: str | None = Field(default=None, max_length=160)
    city: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)
    handlers: dict[str, int | None] | None = None  # v2.40: area -> person
    is_active: bool | None = None


class PlanIn(BaseModel):
    effective_from: str = Field(max_length=10)
    posts: int = Field(default=0, ge=0, le=10000)
    reels: int = Field(default=0, ge=0, le=10000)
    blogs: int = Field(default=0, ge=0, le=10000)
    shoots: int = Field(default=0, ge=0, le=10000)
    platforms: list[str] = Field(default_factory=list, max_length=20)
    seo_scope: str = Field(default="none", pattern="^(none|gmb|website|both)$")
    keywords: list[str] = Field(default_factory=list, max_length=200)
    ads_platforms: list[str] = Field(default_factory=list, max_length=5)
    note: str | None = Field(default=None, max_length=1000)


class ItemIn(BaseModel):
    kind: str | None = Field(default=None, pattern="^(post|reel|blog|shoot|seo)$")
    done_on: date | None = None
    platform: str | None = Field(default=None, max_length=30)
    title: str | None = Field(default=None, max_length=200)
    link: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=1000)


class MetricIn(BaseModel):
    id: int | None = None
    metric: str = Field(max_length=60)
    target: str | float | None = None
    achieved: str | float | None = None


class CampaignIn(BaseModel):
    month: str | None = Field(default=None, max_length=10)
    platform: str = Field(pattern="^(meta|google)$")
    name: str = Field(min_length=2, max_length=160)
    objective: str | None = Field(default=None, max_length=160)
    budget: str | float | None = None
    spent: str | float | None = None
    start_date: str | None = Field(default=None, max_length=10)
    end_date: str | None = Field(default=None, max_length=10)
    note: str | None = Field(default=None, max_length=1000)
    metrics: list[MetricIn] = Field(default_factory=list, max_length=20)


@router.get("/marketing")
def dashboard(user: CurrentUser, db: DbDep, month: str | None = Query(default=None, max_length=10),
              person: int | None = None, q: str | None = Query(default=None, max_length=60),
              low_funds: bool = False) -> dict:
    return jsonable_encoder(svc.dashboard(db, user, svc.parse_month(month), person=person, q=q, low_funds=low_funds))


@router.get("/marketing/team")
def team(user: CurrentUser, db: DbDep) -> list[dict]:
    return svc.team(db, user)


@router.get("/marketing/ad-clients")
def ad_clients(user: CurrentUser, db: DbDep) -> list[dict]:
    return svc.ad_clients(db, user)


@router.post("/marketing/clients", status_code=201)
def add_client(payload: ClientIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    c = svc.save_client(db, user, None, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return svc.client_out(c)


@router.patch("/marketing/clients/{client_id}")
def edit_client(client_id: int, payload: ClientIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    c = svc.save_client(db, user, client_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return svc.client_out(c)


@router.get("/marketing/clients/{client_id}")
def client_month(client_id: int, user: CurrentUser, db: DbDep, month: str | None = Query(default=None, max_length=10)) -> dict:
    return jsonable_encoder(svc.client_month(db, user, client_id, svc.parse_month(month)))


@router.put("/marketing/clients/{client_id}/plan")
def save_plan(client_id: int, payload: PlanIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.save_plan(db, user, client_id, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/marketing/clients/{client_id}/items", status_code=201)
def add_item(client_id: int, payload: ItemIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    i = svc.save_item(db, user, client_id, None, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.item_out(i))


@router.patch("/marketing/clients/{client_id}/items/{item_id}")
def edit_item(client_id: int, item_id: int, payload: ItemIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    i = svc.save_item(db, user, client_id, item_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.item_out(i))


@router.delete("/marketing/clients/{client_id}/items/{item_id}")
def delete_item(client_id: int, item_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.delete_item(db, user, client_id, item_id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/marketing/clients/{client_id}/campaigns", status_code=201)
def add_campaign(client_id: int, payload: CampaignIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    k = svc.save_campaign(db, user, client_id, None, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.campaign_out(k))


@router.put("/marketing/clients/{client_id}/campaigns/{campaign_id}")
def edit_campaign(client_id: int, campaign_id: int, payload: CampaignIn, request: Request, user: CurrentUser,
                  db: DbDep) -> dict:
    k = svc.save_campaign(db, user, client_id, campaign_id, payload.model_dump(), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(svc.campaign_out(k))


@router.delete("/marketing/clients/{client_id}/campaigns/{campaign_id}")
def delete_campaign(client_id: int, campaign_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.delete_campaign(db, user, client_id, campaign_id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------------------- v2.66: all clients, chosen dates

def _dates(start: str, end: str) -> tuple[date, date]:
    from app.services.errors import ServiceError

    try:
        return date.fromisoformat(start), date.fromisoformat(end)
    except ValueError as e:
        raise ServiceError("Choose valid From and To dates.", field="start") from e


@router.get("/marketing/all-report")
def all_report(user: CurrentUser, db: DbDep, start: str = Query(max_length=10), end: str = Query(max_length=10)) -> dict:
    from app.services import marketing_all_report as rep

    return rep.build(db, user, *_dates(start, end))


@router.get("/marketing/all-report.{fmt}")
def all_report_file(fmt: str, user: CurrentUser, db: DbDep, start: str = Query(max_length=10),
                    end: str = Query(max_length=10)):
    from app.services import marketing_all_report as rep
    from app.services.errors import NotFoundError

    if fmt == "xlsx":
        data, name = rep.excel(db, user, *_dates(start, end))
        media = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "pdf":
        data, name = rep.pdf(db, user, *_dates(start, end))
        media = "application/pdf"
    else:
        raise NotFoundError("Unknown format.")
    return Response(data, media_type=media, headers={
        "Content-Disposition": f"attachment; filename=\"report.{fmt}\"; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "private, no-store"})


@router.get("/marketing/clients/{client_id}/report.pdf")
def report(client_id: int, user: CurrentUser, db: DbDep, month: str | None = Query(default=None, max_length=10),
           start: str | None = Query(default=None, max_length=10), end: str | None = Query(default=None, max_length=10),
           download: bool = False):
    import calendar
    from datetime import date as _date

    from app.services.errors import ServiceError

    if start and end:  # v2.101: any dates
        try:
            s, e = _date.fromisoformat(start), _date.fromisoformat(end)
        except ValueError:
            raise ServiceError("Choose valid dates.") from None
        if (e - s).days > 731:
            raise ServiceError("Choose at most 2 years.")
    else:
        s = svc.parse_month(month)
        e = _date(s.year, s.month, calendar.monthrange(s.year, s.month)[1])
    data, name = svc.report_pdf(db, user, client_id, s, e)
    disp = "attachment" if download else "inline"
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"{disp}; filename=\"report.pdf\"; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "private, no-store"})


# ----------------------------------------------------------------------------- v2.44: funds (merged Ad Accounts)

def _entry_form(kind, entry_date, amount, platform, period_to, campaign, mode, reference, description, note) -> dict:
    return {"kind": kind, "entry_date": entry_date, "amount": amount, "platform": platform or None,
            "period_to": period_to or None, "campaign": campaign, "mode": mode or None, "reference": reference,
            "description": description, "note": note}


@router.get("/marketing/clients/{client_id}/funds")
def funds(client_id: int, user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None) -> dict:
    from app.services import marketing_funds as fsvc

    data = fsvc.funds(db, user, client_id, start=start, end=end)
    db.commit()  # the funds account may have just been made
    return jsonable_encoder(data)


class FundsSettingsIn(BaseModel):
    opening_balance: str | None = Field(default=None, max_length=20)
    alert_below: str | None = Field(default=None, max_length=20)
    default_fee: str | None = Field(default=None, max_length=20)


@router.put("/marketing/clients/{client_id}/funds/settings")
def funds_settings(client_id: int, payload: FundsSettingsIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import marketing_funds as fsvc

    out = fsvc.save_settings(db, user, client_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return out


@router.post("/marketing/clients/{client_id}/funds/entries")
async def funds_add(
    client_id: int, request: Request, user: CurrentUser, db: DbDep,
    kind: str = Form(..., max_length=10), entry_date: str = Form(..., max_length=10), amount: str = Form(..., max_length=20),
    mode: str | None = Form(default=None, max_length=10), reference: str | None = Form(default=None, max_length=80),
    description: str | None = Form(default=None, max_length=200), note: str | None = Form(default=None, max_length=2000),
    file: UploadFile | None = File(default=None),
) -> dict:
    from app.services import marketing_funds as fsvc

    e = await fsvc.add_entry(db, user, client_id,
                             _entry_form(kind, entry_date, amount, None, None, None, mode, reference, description, note),
                             file if file is not None and file.filename else None, ip=client_ip(request))
    db.commit()
    return {"id": e.id}


@router.post("/marketing/clients/{client_id}/funds/entries/{entry_id}/edit")
async def funds_edit(
    client_id: int, entry_id: int, request: Request, user: CurrentUser, db: DbDep,
    kind: str = Form(..., max_length=10), entry_date: str = Form(..., max_length=10), amount: str = Form(..., max_length=20),
    platform: str | None = Form(default=None, max_length=20), period_to: str | None = Form(default=None, max_length=10),
    campaign: str | None = Form(default=""), mode: str | None = Form(default=None, max_length=10),
    reference: str | None = Form(default=""), description: str | None = Form(default=""),
    note: str | None = Form(default=""), remove_file: bool = Form(default=False),
    file: UploadFile | None = File(default=None),
) -> dict:
    from app.services import marketing_funds as fsvc

    e = await fsvc.edit_entry(db, user, client_id, entry_id,
                              _entry_form(kind, entry_date, amount, platform, period_to or "", campaign, mode, reference,
                                          description, note),
                              file if file is not None and file.filename else None, remove_file=remove_file,
                              ip=client_ip(request))
    db.commit()
    return {"id": e.id}


class FundsDeleteIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/marketing/clients/{client_id}/funds/entries/{entry_id}/delete")
def funds_delete(client_id: int, entry_id: int, payload: FundsDeleteIn, request: Request, user: CurrentUser,
                 db: DbDep) -> dict:
    from app.services import marketing_funds as fsvc

    fsvc.delete_entry(db, user, client_id, entry_id, payload.reason, ip=client_ip(request))
    db.commit()
    return {"deleted": True}


@router.get("/marketing/clients/{client_id}/funds/entries/{entry_id}/file")
def funds_file(client_id: int, entry_id: int, user: CurrentUser, db: DbDep):
    from app.services import marketing_funds as fsvc

    path, e = fsvc.entry_file(db, user, client_id, entry_id)
    return FileResponse(path, media_type=e.content_type or "application/octet-stream", filename=e.original_filename,
                        content_disposition_type="inline",
                        headers={"Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'",
                                 "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.get("/marketing/clients/{client_id}/funds/statement.pdf")
def funds_pdf(client_id: int, user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None,
              download: bool = False):
    from app.services import marketing_funds as fsvc

    body, name = fsvc.statement_pdf(db, user, client_id, start=start, end=end)
    db.commit()
    kind = "attachment" if download else "inline"
    return Response(content=body, media_type="application/pdf",
                    headers={"Content-Disposition": f"{kind}; filename=\"statement.pdf\"; filename*=UTF-8''{quote(name)}",
                             "Cache-Control": "no-store"})


@router.get("/marketing/by-ad-client/{ad_client_id}")
def by_ad_client(ad_client_id: int, user: CurrentUser, db: DbDep) -> dict:
    """Old Ad Accounts links open the matching marketing client."""
    from app.models import AdClient

    a = db.get(AdClient, ad_client_id)
    return {"client_id": a.mk_client_id if a else None}
