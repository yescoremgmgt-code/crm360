"""v2.12: estimates (quotations). Fixed paths come before /estimates/{estimate_id}."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.api.deps import CurrentUser, DbDep, client_ip
from app.schemas.orders import OrderItemIn
from app.services import estimates as svc

router = APIRouter(tags=["estimates"])


class EstimateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    salesperson_id: int | None = None
    customer_name: str | None = Field(default=None, max_length=160)
    customer_company: str | None = Field(default=None, max_length=160)
    customer_phone: str | None = Field(default=None, max_length=32)
    customer_email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)
    estimate_date: date | None = None
    valid_until: date | None = None
    valid_days: int | None = Field(default=None, ge=1, le=365)
    discount: Decimal | None = Field(default=None, ge=0, le=1_000_000_000, decimal_places=2)
    tax_mode: str | None = Field(default=None, pattern="^(inclusive|exclusive)$")  # v2.55
    gstin: str | None = Field(default=None, max_length=20)  # v2.55
    terms: str | None = Field(default=None, max_length=4000)
    notes: str | None = Field(default=None, max_length=2000)
    items: list[OrderItemIn] | None = Field(default=None, max_length=30)

    @field_validator("customer_email", mode="before")
    @classmethod
    def _blank_email(cls, v):
        return (v.strip() or None) if isinstance(v, str) else v


class StatusIn(BaseModel):
    status: str = Field(pattern="^(draft|sent|accepted|rejected)$")
    reason: str | None = Field(default=None, max_length=1000)


@router.get("/estimates/meta")
def meta(user: CurrentUser, db: DbDep) -> dict:
    return svc.defaults(db, user)


@router.get("/estimates")
def list_estimates(user: CurrentUser, db: DbDep, q: str | None = None, status: str | None = None,
                   salesperson_id: int | None = None, page: int = 1, page_size: int = 25) -> dict:
    return svc.list_estimates(db, user, q=q, status=status, salesperson_id=salesperson_id, page=page,
                              page_size=page_size)


@router.post("/estimates")
def create(payload: EstimateIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = svc.create(db, user, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return svc.out(user, e)


@router.get("/estimates/{estimate_id}")
def get_one(estimate_id: int, user: CurrentUser, db: DbDep) -> dict:
    return svc.out(user, svc.get(db, user, estimate_id))


@router.patch("/estimates/{estimate_id}")
def update(estimate_id: int, payload: EstimateIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = svc.get(db, user, estimate_id)
    svc.update(db, user, e, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return svc.out(user, e)


@router.post("/estimates/{estimate_id}/status")
def set_status(estimate_id: int, payload: StatusIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = svc.get(db, user, estimate_id)
    svc.set_status(db, user, e, payload.status, payload.reason, ip=client_ip(request))
    db.commit()
    db.refresh(e)
    return svc.out(user, e)


@router.post("/estimates/{estimate_id}/convert")
def convert(estimate_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = svc.get(db, user, estimate_id)
    o = svc.convert(db, user, e, ip=client_ip(request))
    db.commit()
    return {"order_id": o.id, "order_code": o.order_code}


@router.delete("/estimates/{estimate_id}")
def delete(estimate_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    e = svc.get(db, user, estimate_id)
    svc.delete(db, user, e, ip=client_ip(request))
    db.commit()
    return {"deleted": True}


@router.get("/estimates/{estimate_id}/pdf")
def pdf(estimate_id: int, user: CurrentUser, db: DbDep, download: bool = True):
    e = svc.get(db, user, estimate_id)
    body = svc.pdf(db, e)
    safe = "".join(c for c in e.customer_name if c.isalnum() or c in " -_").strip().replace(" ", "-")[:40]
    name = f"{e.estimate_code}{'-' + safe if safe else ''}.pdf"
    kind = "attachment" if download else "inline"
    return Response(content=body, media_type="application/pdf",
                    headers={"Content-Disposition": f'{kind}; filename="{name}"', "Cache-Control": "no-store"})
