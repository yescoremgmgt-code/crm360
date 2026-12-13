"""v2.42: product dropdown list — everyone reads, the Boss changes."""
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip
from app.services import product_list as svc

router = APIRouter(tags=["product-list"])


class ProductIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    is_active: bool | None = None


class OrderIn(BaseModel):
    ids: list[int] = Field(max_length=500)


@router.get("/product-list")
def listing(user: CurrentUser, db: DbDep, all: bool = False) -> list[dict]:
    from app.services.marketing import is_boss

    return svc.listing(db, all_=all and is_boss(user))


@router.post("/product-list", status_code=201)
def add(payload: ProductIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    p = svc.add(db, admin, payload.name or "", ip=client_ip(request))
    db.commit()
    return svc.out(p)


@router.patch("/product-list/{pid}")
def edit(pid: int, payload: ProductIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    p = svc.edit(db, admin, pid, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return svc.out(p)


@router.put("/product-list/order")
def reorder(payload: OrderIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    svc.reorder(db, admin, payload.ids, ip=client_ip(request))
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------------------- v2.54: Digital Marketing services

class PackageIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    default_price: float | None = Field(default=None, ge=0, le=100_000_000)
    is_active: bool | None = None


@router.get("/dm-services")
def dm_services_list(user: CurrentUser, db: DbDep) -> dict:
    """The services a Digital Marketing order can use (the Boss, Satish and Lalan only)."""
    from fastapi.encoders import jsonable_encoder

    from app.services import dm_services

    return jsonable_encoder(dm_services.services(db, user))


@router.get("/dm-packages")
def dm_packages(user: CurrentUser, db: DbDep) -> list[dict]:
    from fastapi.encoders import jsonable_encoder

    from app.services import dm_services

    return jsonable_encoder(dm_services.packages(db, user))


@router.post("/dm-packages", status_code=201)
def dm_package_add(payload: PackageIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    from fastapi.encoders import jsonable_encoder

    from app.services import dm_services

    p = dm_services.add_package(db, admin, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(dm_services.package_out(p))


@router.put("/dm-packages/order")
def dm_package_order(payload: OrderIn, admin: AdminUser, db: DbDep) -> dict:
    from app.services import dm_services

    dm_services.reorder_packages(db, admin, payload.ids)
    db.commit()
    return {"ok": True}


@router.patch("/dm-packages/{pid}")
def dm_package_edit(pid: int, payload: PackageIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    from fastapi.encoders import jsonable_encoder

    from app.services import dm_services

    p = dm_services.edit_package(db, admin, pid, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return jsonable_encoder(dm_services.package_out(p))
