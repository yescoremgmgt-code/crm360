"""v2.42: the product dropdown list. Everyone reads it; only the Boss changes it."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ProductOption, User
from app.services.activity import log_activity
from app.services.errors import NotFoundError, ServiceError


def out(p: ProductOption) -> dict:
    return {"id": p.id, "name": p.name, "position": p.position, "is_active": p.is_active}


def listing(db: Session, *, all_: bool = False) -> list[dict]:
    stmt = select(ProductOption).order_by(ProductOption.position, ProductOption.id)
    if not all_:
        stmt = stmt.where(ProductOption.is_active.is_(True))
    return [out(p) for p in db.scalars(stmt)]


def _name(db: Session, v: str, own_id: int | None) -> str:
    name = " ".join((v or "").split())[:80]
    if len(name) < 2:
        raise ServiceError("Write the product name.", field="name")
    clash = db.scalars(select(ProductOption).where(func.lower(ProductOption.name) == name.lower(),
                                                   ProductOption.id != (own_id or 0))).first()
    if clash:
        raise ServiceError(f"\"{clash.name}\" is already in the list" + ("" if clash.is_active else " (hidden — show it again)") + ".",
                           field="name")
    return name


def add(db: Session, admin: User, name: str, *, ip: str | None) -> ProductOption:
    top = db.scalar(select(func.max(ProductOption.position))) or 0
    p = ProductOption(name=_name(db, name, None), position=top + 1, is_active=True)
    db.add(p)
    db.flush()
    log_activity(db, actor_id=admin.id, action="product_list.added", entity_type="product_list", entity_id=p.id,
                 details={"name": p.name}, ip_address=ip)
    return p


def edit(db: Session, admin: User, pid: int, v: dict, *, ip: str | None) -> ProductOption:
    p = db.get(ProductOption, pid)
    if p is None:
        raise NotFoundError("Product not found.")
    before = out(p)
    if v.get("name") is not None:
        p.name = _name(db, v["name"], p.id)
    if v.get("is_active") is not None:
        p.is_active = bool(v["is_active"])
    db.flush()
    log_activity(db, actor_id=admin.id, action="product_list.changed", entity_type="product_list", entity_id=p.id,
                 details={"before": before, "after": out(p)}, ip_address=ip)
    return p


def reorder(db: Session, admin: User, ids: list[int], *, ip: str | None) -> None:
    rows = {p.id: p for p in db.scalars(select(ProductOption))}
    pos = 1
    for i in ids:
        if i in rows:
            rows[i].position = pos
            pos += 1
    for p in sorted((p for i, p in rows.items() if i not in ids), key=lambda p: (p.position, p.id)):
        p.position = pos
        pos += 1
    db.flush()
