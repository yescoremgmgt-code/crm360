"""v2.29: designers mark themselves present; orders go to present designers automatically."""
from datetime import date

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import designer_assign as svc

router = APIRouter(tags=["designer-attendance"])


class MarkIn(BaseModel):
    present: bool
    user_id: int | None = None  # the Boss / management marking someone else


@router.get("/designers/attendance")
def attendance(user: CurrentUser, db: DbDep) -> dict:
    return svc.board(db, user)


@router.post("/designers/attendance")
def mark(payload: MarkIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    out = svc.mark(db, user, present=payload.present, user_id=payload.user_id, ip=client_ip(request))
    db.commit()
    return out



@router.get("/designers/attendance/register")
def register(user: CurrentUser, db: DbDep, start: date, end: date) -> dict:
    """v2.50: the attendance record (Boss and management)."""
    return svc.register(db, user, start, end)


@router.get("/designers/attendance/register.xlsx")
def register_xlsx(user: CurrentUser, db: DbDep, start: date, end: date):
    from urllib.parse import quote

    from fastapi.responses import Response

    body, name = svc.register_excel(db, user, start, end)
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=\"attendance.xlsx\"; filename*=UTF-8''{quote(name)}",
                             "Cache-Control": "private, no-store"})
