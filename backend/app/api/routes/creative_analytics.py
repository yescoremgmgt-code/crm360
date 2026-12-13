"""v2.46: Design Analytics (graphic + video jobs)."""
from urllib.parse import quote

from fastapi import APIRouter, Query
from fastapi.responses import Response

from app.api.deps import CurrentUser, DbDep
from app.services import creative_analytics as svc

router = APIRouter(tags=["design-analytics"])


def _f(start, end, kind, client_id, category, status, person_id) -> dict:
    return svc.parse_filters({"start": start, "end": end, "kind": kind, "client_id": client_id, "category": category,
                              "status": status, "person_id": person_id})


Q = dict(default=None, max_length=20)


@router.get("/design-analytics")
def dashboard(user: CurrentUser, db: DbDep, start: str | None = Query(**Q), end: str | None = Query(**Q),
              kind: str | None = Query(**Q), client_id: int | None = None, category: str | None = Query(**Q),
              status: str | None = Query(**Q), person_id: int | None = None) -> dict:
    return svc.dashboard(db, user, _f(start, end, kind, client_id, category, status, person_id))


@router.get("/design-analytics/access")
def access(user: CurrentUser, db: DbDep) -> dict:
    return {"allowed": svc.can_open(db, user)}


def _file(body: bytes, name: str, media: str) -> Response:
    return Response(body, media_type=media, headers={
        "Content-Disposition": f"attachment; filename=\"report\"; filename*=UTF-8''{quote(name)}",
        "Cache-Control": "private, no-store"})


@router.get("/design-analytics/report.xlsx")
def excel(user: CurrentUser, db: DbDep, start: str | None = Query(**Q), end: str | None = Query(**Q),
          kind: str | None = Query(**Q), client_id: int | None = None, category: str | None = Query(**Q),
          status: str | None = Query(**Q), person_id: int | None = None):
    body, name = svc.excel(db, user, _f(start, end, kind, client_id, category, status, person_id))
    return _file(body, name, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/design-analytics/report.pdf")
def pdf(user: CurrentUser, db: DbDep, start: str | None = Query(**Q), end: str | None = Query(**Q),
        kind: str | None = Query(**Q), client_id: int | None = None, category: str | None = Query(**Q),
        status: str | None = Query(**Q), person_id: int | None = None):
    body, name = svc.pdf(db, user, _f(start, end, kind, client_id, category, status, person_id))
    return _file(body, name, "application/pdf")
