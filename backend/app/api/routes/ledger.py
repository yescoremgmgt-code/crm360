"""v2.54: client ledger and GST reports (the Boss, Satish, Lalan; Accounts can also see ledgers)."""
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import Response

from app.api.deps import CurrentUser, DbDep
from app.services import client_ledger as led
from app.services import gst_reports as gst

router = APIRouter(tags=["ledger"])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _file(body: bytes, name: str, media: str, fallback: str) -> Response:
    return Response(body, media_type=media,
                    headers={"Content-Disposition": f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name)}",
                             "Cache-Control": "private, no-store"})


@router.get("/ledger/clients")
def ledger_clients(user: CurrentUser, db: DbDep, q: str = Query(default="", max_length=100)) -> list[dict]:
    return jsonable_encoder(led.search(db, user, q))


@router.get("/ledger")
def ledger(user: CurrentUser, db: DbDep, phone: str = Query(max_length=40)) -> dict:
    return jsonable_encoder(led.ledger(db, user, phone))


@router.get("/ledger.xlsx")
def ledger_xlsx(user: CurrentUser, db: DbDep, phone: str = Query(max_length=40)):
    body, name = led.excel(db, user, phone)
    return _file(body, name, XLSX, "ledger.xlsx")


@router.get("/ledger.pdf")
def ledger_pdf(user: CurrentUser, db: DbDep, phone: str = Query(max_length=40)):
    body, name = led.pdf(db, user, phone)
    return _file(body, name, "application/pdf", "ledger.pdf")


# ----------------------------------------------------------------------------- GST reports

@router.get("/gst-reports/options")
def gst_options(user: CurrentUser, db: DbDep) -> dict:
    return jsonable_encoder(gst.options(db, user))


@router.get("/gst-reports/summary")
def gst_summary(user: CurrentUser, db: DbDep, business: str, start: date, end: date) -> dict:
    return jsonable_encoder(gst.summary(db, user, business, start, end))


@router.get("/gst-reports/download")
def gst_download(user: CurrentUser, db: DbDep, business: str, start: date, end: date,
                 report: str = Query(pattern="^[a-z0-9_]{2,30}$")):
    body, name, media = gst.download(db, user, business, start, end, report)
    return _file(body, name, media, name.encode("ascii", "ignore").decode() or "gst-report")
