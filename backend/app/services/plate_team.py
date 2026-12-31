"""v2.97 (Boss, 28 Dec 2026): plate designers, paired plate proofs and edits after design approval.

* Work role "plate_designer": only these people get plate-stage orders. A new plate order goes to its own designer
  if they are a plate designer, otherwise to the plate designer with the fewest open plate orders.
* Plate designers see every Plates board, can move an order to another plate designer, and can send the plate
  e-mail after Lallan Sir's approval.
* One plate proof holds 2 products: two orders can be LINKED into one plate set - one final copy for both, one
  approval, one plate e-mail.
* An order changed after design approval (Sales review / plate) carries a warning for the plate designer until
  they confirm they checked it.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import SalesOrder, User
from app.services import orders as base
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

ROLE = "plate_designer"
OPEN_PAIRABLE = ("final_copy_needed",)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def is_plate_designer(user: User) -> bool:
    return ROLE in (user.work_roles or []) and user.is_active


def plate_designers(db: Session) -> list[User]:
    return [u for u in base.people_with_role(db, ROLE) if not base.is_admin(u)]


def owner_id(o: SalesOrder) -> int | None:
    return o.plate_designer_id or o.designer_id


def can_manage(user: User) -> bool:
    """Move / link / see every board."""
    return is_plate_designer(user) or base.is_design_incharge(user) or base.is_admin(user)


def choose(db: Session, o: SalesOrder) -> int | None:
    pds = plate_designers(db)
    if not pds:
        return o.designer_id
    ids = {u.id for u in pds}
    if o.designer_id in ids:
        return o.designer_id
    load = dict(db.execute(select(SalesOrder.plate_designer_id, func.count()).where(
        SalesOrder.stage == "plate", SalesOrder.plate_designer_id.in_(ids)).group_by(SalesOrder.plate_designer_id)).all())
    return min(pds, key=lambda u: (load.get(u.id, 0), u.full_name.lower())).id


def partner(db: Session, o: SalesOrder) -> SalesOrder | None:
    if not o.plate_pair_id:
        return None
    p = db.get(SalesOrder, o.plate_pair_id)
    return p if p is not None and p.plate_pair_id == o.id and p.stage == "plate" else None


def mates(db: Session, o: SalesOrder) -> list[SalesOrder]:
    """v2.109: the orders sharing o's final copy — its print group (direct print), else its linked plate partner."""
    if o.print_group_id:
        return list(db.scalars(select(SalesOrder).where(SalesOrder.print_group_id == o.print_group_id,
                                                        SalesOrder.id != o.id, SalesOrder.stage == "plate")
                               .order_by(SalesOrder.id)))
    p = partner(db, o)
    return [p] if p is not None else []


def record_edit(o: SalesOrder, changes: list[dict], user: User) -> None:
    """Called when an order is changed after design approval (Sales review or plate stage)."""
    if o.stage not in ("sales_review", "plate") or not changes:
        return
    keep = list(o.plate_edit_changes or []) if o.plate_edit_ack_at is None else []
    for c in changes:
        keep.append({"label": c.get("label"), "old": c.get("old"), "new": c.get("new"), "by": user.full_name,
                     "at": _now().isoformat()})
    o.plate_edit_changes = keep[-40:]
    o.plate_edit_at = _now()
    o.plate_edit_ack_at = o.plate_edit_ack_by_id = None


def ack_edit(db: Session, user: User, o: SalesOrder, *, ip: str | None) -> None:
    if not (owner_id(o) == user.id or can_manage(user)):
        raise ForbiddenError("Only the plate designer can confirm this.")
    if not o.plate_edit_changes or o.plate_edit_ack_at is not None:
        raise ServiceError("There is nothing to confirm.")
    o.plate_edit_ack_at, o.plate_edit_ack_by_id = _now(), user.id
    base._event(db, o, user, "order.plate_edit_checked", ip=ip,
                remarks=f"Checked {len(o.plate_edit_changes)} change(s) made after design approval.")


def move(db: Session, user: User, o: SalesOrder, to_id: int, reason: str, *, ip: str | None,
         with_partner: bool = True, silent: bool = False) -> None:
    if not can_manage(user):
        raise ForbiddenError("Only plate designers, the Designer In-charge or the Boss can move plate orders.")
    if o.stage != "plate":
        raise ServiceError("Only orders in the plate stage can be moved.")
    to = db.get(User, to_id)
    if to is None or not to.is_active or not (is_plate_designer(to) or base.is_admin(to)):
        raise ServiceError("Choose a plate designer.", field="to_id")
    reason = (reason or "").strip()
    if len(reason) < 3 and not silent:
        raise ServiceError("Write why it is moved.", field="reason")
    orders = [o] + ([p] if with_partner and (p := partner(db, o)) is not None else [])
    for x in orders:
        if x.plate_designer_id == to.id:
            continue
        old = db.get(User, owner_id(x)) if owner_id(x) else None
        x.plate_designer_id = to.id
        base._event(db, x, user, "order.plate_moved", ip=ip, remarks=reason or None,
                    details={"from": old.full_name if old else None, "to": to.full_name})
    if to.id != user.id:
        base._notify(db, [to.id], type="order.plate",
                     title=f"Plate order moved to you — {', '.join(x.order_code for x in orders)}",
                     body=f"From {user.full_name}" + (f": {reason}" if reason else ""), order=o, actor=user)


def link(db: Session, user: User, a: SalesOrder, b: SalesOrder, *, ip: str | None) -> None:
    """Two orders on one plate proof. The second order moves to the first one's plate designer."""
    if not can_manage(user):
        raise ForbiddenError("Only plate designers, the Designer In-charge or the Boss can link plate orders.")
    if a.id == b.id:
        raise ServiceError("Choose a different order.")
    for x in (a, b):
        if x.no_plate:  # v2.109
            raise ServiceError(f"{x.order_code} has no plate (direct print). Use Group on the No plates board.")
        if x.stage != "plate" or x.stage_status not in OPEN_PAIRABLE:
            raise ServiceError(f"{x.order_code} must be at 'Final copy needed' to be linked.")
        if x.plate_pair_id and partner(db, x) is not None:
            raise ServiceError(f"{x.order_code} is already linked with another order. Unlink it first.")
    if owner_id(b) != owner_id(a) and owner_id(a):
        move(db, user, b, owner_id(a), f"Linked with {a.order_code} on one plate proof", ip=ip, with_partner=False,
             silent=True)
    a.plate_pair_id, b.plate_pair_id = b.id, a.id
    for x, y in ((a, b), (b, a)):
        base._event(db, x, user, "order.plate_linked", ip=ip,
                    remarks=f"One plate proof with {y.order_code} ({y.customer_name})")


def unlink(db: Session, user: User, o: SalesOrder, *, ip: str | None) -> None:
    if not can_manage(user):
        raise ForbiddenError("Only plate designers, the Designer In-charge or the Boss can unlink plate orders.")
    p = partner(db, o)
    if p is None:
        o.plate_pair_id = None
        return
    if o.stage_status not in OPEN_PAIRABLE or p.stage_status not in OPEN_PAIRABLE:
        raise ServiceError("Only while the final copy hasn't been sent can the two orders be separated.")
    o.plate_pair_id = p.plate_pair_id = None
    for x, y in ((o, p), (p, o)):
        base._event(db, x, user, "order.plate_unlinked", ip=ip, remarks=f"Separated from {y.order_code}")


def products_hint(o: SalesOrder) -> dict:
    from app.services.order_parts import work_items

    n = max(1, len(work_items(o))) if hasattr(o, "items") else 1  # v2.108
    return {"products": n, "proofs": (n + 1) // 2, "left_to_pair": n % 2}


def info(db: Session, user: User, o: SalesOrder) -> dict | None:
    if o.stage not in ("sales_review", "plate", "production") and not o.plate_edit_changes:
        return None
    p = partner(db, o)
    oid = owner_id(o)
    owner = db.get(User, oid) if oid else None
    pending_edit = bool(o.plate_edit_changes) and o.plate_edit_ack_at is None
    return {
        "plate_designer_id": oid, "plate_designer": owner.full_name if owner else None,
        "pair": {"id": p.id, "order_code": p.order_code, "customer_name": p.customer_name} if p else None,
        "edited": pending_edit, "edit_changes": o.plate_edit_changes if pending_edit else [],
        "edit_at": o.plate_edit_at, **products_hint(o),
        "can_manage": can_manage(user) and o.stage == "plate",
        "can_ack": pending_edit and (oid == user.id or can_manage(user)),
    }


def get_plate_order(db: Session, oid: int) -> SalesOrder:
    o = db.get(SalesOrder, oid)
    if o is None:
        raise NotFoundError("Order not found.")
    return o
