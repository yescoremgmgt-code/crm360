"""v2.33: paper stock held at vendors."""
from datetime import date, timedelta

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import paper_stock as svc
from app.services.errors import NotFoundError

router = APIRouter(tags=["paper-stock"])


class TypeIn(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None


class MoveIn(BaseModel):
    kind: str | None = Field(default=None, pattern="^(in|return|adjust)$")
    vendor_id: int | None = None
    paper_type_id: int | None = None
    qty: str | float | None = None
    moved_on: date | None = None
    note: str | None = Field(default=None, max_length=500)


@router.get("/paper-types")
def paper_types(user: CurrentUser, db: DbDep, include_inactive: bool = False) -> list[dict]:
    """Anyone can read the list (the Paper Arrangement step uses it)."""
    return svc.list_types(db, include_inactive=include_inactive and svc.can_manage(user))


@router.post("/paper-types", status_code=201)
def add_type(payload: TypeIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    t = svc.save_type(db, user, None, payload.name, None, ip=client_ip(request))
    db.commit()
    return svc.type_out(t)


@router.patch("/paper-types/{type_id}")
def edit_type(type_id: int, payload: TypeIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    t = svc.save_type(db, user, type_id, payload.name, payload.is_active, ip=client_ip(request))
    db.commit()
    return svc.type_out(t)


@router.get("/paper-stock")
def overview(user: CurrentUser, db: DbDep) -> dict:
    return svc.overview(db, user)


@router.get("/paper-stock/vendors/{vendor_id}")
def ledger(vendor_id: int, user: CurrentUser, db: DbDep, paper_type_id: int | None = None) -> dict:
    return svc.ledger(db, user, vendor_id, paper_type_id=paper_type_id)


@router.get("/paper-stock/usage")
def usage(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None,
          vendor_id: int | None = None, paper_type_id: int | None = None) -> dict:
    end = end or svc._today()
    start = start or (end - timedelta(days=30))
    return svc.usage(db, user, start=start, end=end, vendor_id=vendor_id, paper_type_id=paper_type_id)


@router.get("/paper-stock/available")
def available(user: CurrentUser, db: DbDep, vendor_id: int, paper_type_id: int, order_id: int | None = None) -> dict:
    """For the Paper Arrangement step: how much of this paper the vendor holds (not counting this order)."""
    from app.models import SalesOrder

    o = db.get(SalesOrder, order_id) if order_id else None
    if order_id and o is None:
        raise NotFoundError("Order not found.")
    bal = svc.balance(db, vendor_id, paper_type_id, exclude_order_id=o.id if o else None)
    return {"available": float(bal), "available_text": svc.fmt(bal)}


@router.post("/paper-stock/moves", status_code=201)
def add_move(payload: MoveIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    m = svc.add_move(db, user, payload.model_dump(), ip=client_ip(request))
    db.commit()
    db.refresh(m)
    return svc.move_out(m)


@router.patch("/paper-stock/moves/{move_id}")
def edit_move(move_id: int, payload: MoveIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    m = svc.edit_move(db, user, move_id, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    db.refresh(m)
    return svc.move_out(m)


@router.delete("/paper-stock/moves/{move_id}")
def delete_move(move_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.delete_move(db, user, move_id, ip=client_ip(request))
    db.commit()
    return {"ok": True}
