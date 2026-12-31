"""v2.109 (Boss, 31 Dec 2026): products that need no plate.

At the Plate stage (Final copy needed) the plate designer, the Designer In-charge, Lallan Sir or the Boss can mark a
job "No plate — direct print". It moves to the No plates board and follows the same steps — final copy, Lallan Sir's
approval — but the e-mail with the print files goes straight to the PRINTER, and the job then starts production
with no plate.

Print groups: on the No plates board any number of jobs (even from different orders) can be grouped as ONE print
job — one final copy, one approval, one e-mail, like a plate pair but for more than two.
"""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import OrderFile, SalesOrder, User
from app.services import orders as base
from app.services import order_production as prod
from app.services import plate_team
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

MAX_GROUP = 20


def can_mark(user: User) -> bool:
    """Plate designers, the Designer In-charge, the Boss — and Lallan Sir."""
    lallan = base.has_role(user, "plate") and not any(r in (user.work_roles or []) for r in prod.DESIGN_ROLES)
    return plate_team.can_manage(user) or lallan


def _has_final(db: Session, o: SalesOrder) -> bool:
    return bool(db.scalar(select(func.count()).select_from(OrderFile).where(
        OrderFile.order_id == o.id, OrderFile.category == "final_copy", OrderFile.deleted_at.is_(None))))


def mark(db: Session, user: User, o: SalesOrder, on: bool, *, ip: str | None) -> SalesOrder:
    if not can_mark(user):
        raise ForbiddenError("Only plate designers, the Designer In-charge, Lallan Sir or the Boss can do this.")
    if o.stage != "plate" or o.stage_status != prod.FINAL_NEEDED:
        raise ServiceError("Only a job still at 'Final copy needed' can be moved between Plates and No plates.")
    if bool(o.no_plate) == on:
        return o
    if on and o.plate_pair_id and plate_team.partner(db, o) is not None:
        raise ServiceError(f"{o.order_code} is paired on a plate. Unpair it first.")
    if not on and o.print_group_id:
        raise ServiceError(f"{o.order_code} is in a print group. Ungroup it first.")
    o.no_plate = on
    if on:
        o.plate_pair_id = None
    base._event(db, o, user, "order.no_plate" if on else "order.needs_plate", ip=ip,
                changes=[{"field": "no_plate", "label": "Plate", "old": "Plate needed" if on else "No plate (direct print)",
                          "new": "No plate (direct print)" if on else "Plate needed"}])
    return o


def group(db: Session, user: User, order_ids: list[int], *, ip: str | None) -> list[SalesOrder]:
    """Group jobs as ONE print job. Jobs already in a group can be added to: the group keeps its first order."""
    if not can_mark(user):
        raise ForbiddenError("Only plate designers, the Designer In-charge, Lallan Sir or the Boss can group jobs.")
    ids = list(dict.fromkeys(order_ids or []))
    rows = {o.id: o for o in db.scalars(select(SalesOrder).where(SalesOrder.id.in_(ids)))}
    # whole existing groups come along
    leads = {o.print_group_id for o in rows.values() if o.print_group_id}
    if len(leads) > 1:
        raise ServiceError("Two different groups were chosen. Ungroup one of them first.")
    if leads:
        for o in db.scalars(select(SalesOrder).where(SalesOrder.print_group_id.in_(leads))):
            rows.setdefault(o.id, o)
    if len(rows) < 2:
        raise ServiceError("Choose at least two jobs to group.")
    if len(rows) > MAX_GROUP:
        raise ServiceError(f"Up to {MAX_GROUP} jobs in one group.")
    for o in rows.values():
        if o.stage != "plate" or not o.no_plate:
            raise ServiceError(f"{o.order_code} isn't on the No plates board.")
        if o.stage_status != prod.FINAL_NEEDED:  # v2.111.2: sent back (old final copy) is fine too
            raise ServiceError(f"{o.order_code} already has a final copy waiting or approved. "
                               "Only jobs still waiting for theirs can be grouped.")
    lead_id = next(iter(leads)) if leads else min(rows)
    lead = rows[lead_id]
    owner = plate_team.owner_id(lead)
    added = []
    for o in sorted(rows.values(), key=lambda x: x.id):
        if o.print_group_id == lead_id:
            continue
        o.print_group_id = lead_id
        added.append(o)
        if owner and plate_team.owner_id(o) != owner:
            o.plate_designer_id = owner  # one designer makes the group's final copy
    codes = ", ".join(x.order_code for x in sorted(rows.values(), key=lambda x: x.id))
    for o in added:
        base._event(db, o, user, "order.print_grouped", ip=ip, remarks=f"One print job: {codes}")
    if owner and owner != user.id:
        base._notify(db, [owner], type="order.plate", title=f"Print group: {codes}",
                     body="One final copy for the whole group, then Lallan Sir's approval and one e-mail to the printer.",
                     order=lead, actor=user)
    return list(rows.values())


def ungroup(db: Session, user: User, o: SalesOrder, *, ip: str | None) -> None:
    if not can_mark(user):
        raise ForbiddenError("Only plate designers, the Designer In-charge, Lallan Sir or the Boss can ungroup jobs.")
    if not o.print_group_id:
        raise ServiceError(f"{o.order_code} isn't in a group.")
    members = list(db.scalars(select(SalesOrder).where(SalesOrder.print_group_id == o.print_group_id)))
    if any(m.stage == "plate" and m.stage_status not in (prod.FINAL_NEEDED,) for m in members):
        raise ServiceError("The group's final copy is already uploaded or approved. It can't be ungrouped now.")
    for m in members:
        m.print_group_id = None
        base._event(db, m, user, "order.print_ungrouped", ip=ip)


def group_out(db: Session, o: SalesOrder) -> dict | None:
    if not o.print_group_id:
        return None
    members = list(db.scalars(select(SalesOrder).where(SalesOrder.print_group_id == o.print_group_id)
                              .order_by(SalesOrder.id)))
    return {"lead_id": o.print_group_id,
            "members": [{"id": m.id, "order_code": m.order_code, "customer_name": m.customer_name,
                         "product": m.product, "quantity": m.quantity, "unit": m.unit} for m in members]}


def get(db: Session, user: User, order_id: int) -> SalesOrder:
    o = db.get(SalesOrder, order_id)
    if o is None:
        raise NotFoundError("Order not found.")
    return o
