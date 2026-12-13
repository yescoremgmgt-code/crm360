"""v2.54: Digital Marketing services on sales orders (agreed with the Boss, 9 Dec 2026).

- Only the Boss, Satish and Lalan (management) make Digital Marketing orders; nobody else sees these services.
- An order is either Printing or Digital Marketing, never both. A Digital Marketing line is a service name, a
  description / period, an amount and GST — no printing fields (size, paper, GSM, colours, file options …).
- Services: Meta Ads, Google Ads, a Package (names and optional default prices kept on the Products page),
  Reel Shoot, or a name typed in by hand (Manual entry).
- After submitting there are no approval steps: payments are added and the bill is made (YCE Network). The order
  is marked Completed once it has a bill and the verified payments cover its amount.
- Kept separate from Marketing Funds.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SalesOrder, User
from app.models.product_list import DmPackage
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

FIXED = ("Meta Ads", "Google Ads", "Reel Shoot")
PRINTING_FIELDS = ("finished_size", "paper_type", "gsm", "paper_size", "printing_colours", "printing_sides",
                   "lamination", "finishing", "rate")
DM_UNIT = "service"


def can_use(user: User) -> bool:
    from app.services import orders as base

    return base.has_role(user, "management")


def is_boss(user: User) -> bool:
    from app.services import orders as base

    return base.is_admin(user)


# ----------------------------------------------------------------------------- order lines

def prepare(values: dict) -> None:
    """Make every line of a Digital Marketing order a service line: quantity 1, no printing fields."""
    items = values.get("items")
    if items is None:
        return
    for it in items:
        name = " ".join(str(it.get("product") or "").split())
        if not name:
            raise ServiceError("Choose the service on every line (or type it for a manual entry).", field="items")
        it["product"] = name[:160]
        it["quantity"], it["unit"], it["file_options"] = 1, DM_UNIT, []
        for k in PRINTING_FIELDS:
            it[k] = None
    for k in ("design_type", "design_requirements", "reference_order_code", "delivery_mode", "delivery_instructions",
              "file_options"):
        values.pop(k, None)


def maybe_complete(db: Session, user: User, o: SalesOrder) -> bool:
    """Completed once the order has a bill and verified payments cover its amount."""
    if o.order_type != "digital" or o.stage != "billing" or o.amount_total is None:
        return False
    from app.models import Invoice
    from app.services import order_payments
    from app.services import orders as base

    billed = db.scalar(select(Invoice.id).where(Invoice.order_id == o.id, Invoice.status == "issued"))
    if not billed:
        return False
    if order_payments.summary(db, o)["verified"] < o.amount_total:
        return False
    before = (o.stage, o.stage_status)
    o.stage, o.stage_status = "completed", "completed"
    if hasattr(o, "completed_at"):
        o.completed_at = datetime.now(timezone.utc)
    base._event(db, o, user, "order.completed", frm=before, details={"why": "billed and fully paid"})
    return True


def sweep(db: Session) -> int:
    """Payments verified by a bank statement don't pass through `check` — complete those orders here."""
    from app.services.order_design import _SYSTEM

    n = 0
    for o in db.scalars(select(SalesOrder).where(SalesOrder.order_type == "digital", SalesOrder.stage == "billing")):
        n += maybe_complete(db, _SYSTEM, o)
    return n


# ----------------------------------------------------------------------------- packages (Products page)

def package_out(p: DmPackage) -> dict:
    return {"id": p.id, "name": p.name, "default_price": p.default_price, "position": p.position,
            "is_active": p.is_active}


def services(db: Session, user: User) -> dict:
    """What the Digital Marketing order form offers (management only)."""
    if not can_use(user):
        raise ForbiddenError("Only the Boss, Satish Sir and Lalan Sir use Digital Marketing services.")
    rows = db.scalars(select(DmPackage).where(DmPackage.is_active.is_(True))
                      .order_by(DmPackage.position, DmPackage.id))
    return {"fixed": list(FIXED), "packages": [package_out(p) for p in rows]}


def packages(db: Session, user: User) -> list[dict]:
    if not (is_boss(user) or can_use(user)):
        raise ForbiddenError("Not allowed.")
    return [package_out(p) for p in db.scalars(select(DmPackage).order_by(DmPackage.position, DmPackage.id))]


def _name(db: Session, v: str | None, own_id: int | None) -> str:
    name = " ".join((v or "").split())[:80]
    if len(name) < 2:
        raise ServiceError("Write the package name.", field="name")
    if name.lower() in (x.lower() for x in FIXED):
        raise ServiceError(f"\"{name}\" is already a service.", field="name")
    clash = db.scalars(select(DmPackage).where(func.lower(DmPackage.name) == name.lower(),
                                               DmPackage.id != (own_id or 0))).first()
    if clash:
        raise ServiceError(f"\"{clash.name}\" is already in the list" + ("" if clash.is_active else " (hidden — show it again)")
                           + ".", field="name")
    return name


def _price(v) -> Decimal | None:
    if v in (None, ""):
        return None
    try:
        d = Decimal(str(v)).quantize(Decimal("0.01"))
    except Exception as e:  # noqa: BLE001
        raise ServiceError("The price must be a number.", field="default_price") from e
    if d < 0:
        raise ServiceError("The price can't be negative.", field="default_price")
    return d


def add_package(db: Session, user: User, data: dict, *, ip: str | None) -> DmPackage:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss changes the package list.")
    top = db.scalar(select(func.max(DmPackage.position))) or 0
    p = DmPackage(name=_name(db, data.get("name"), None), default_price=_price(data.get("default_price")),
                  position=top + 1, is_active=True)
    db.add(p)
    db.flush()
    log_activity(db, actor_id=user.id, action="dm_package.added", entity_type="dm_package", entity_id=p.id,
                 details={"name": p.name, "price": str(p.default_price) if p.default_price is not None else None},
                 ip_address=ip)
    return p


def edit_package(db: Session, user: User, pid: int, data: dict, *, ip: str | None) -> DmPackage:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss changes the package list.")
    p = db.get(DmPackage, pid)
    if p is None:
        raise NotFoundError("Package not found.")
    before = {k: str(v) for k, v in package_out(p).items()}
    if data.get("name") is not None:
        p.name = _name(db, data["name"], p.id)
    if "default_price" in data:
        p.default_price = _price(data["default_price"])
    if data.get("is_active") is not None:
        p.is_active = bool(data["is_active"])
    db.flush()
    log_activity(db, actor_id=user.id, action="dm_package.changed", entity_type="dm_package", entity_id=p.id,
                 details={"before": before, "after": {k: str(v) for k, v in package_out(p).items()}}, ip_address=ip)
    return p


def reorder_packages(db: Session, user: User, ids: list[int]) -> None:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss changes the package list.")
    rows = {p.id: p for p in db.scalars(select(DmPackage))}
    pos = 1
    for i in ids:
        if i in rows:
            rows[i].position = pos
            pos += 1
    for p in sorted((p for i, p in rows.items() if i not in ids), key=lambda p: (p.position, p.id)):
        p.position = pos
        pos += 1
    db.flush()
