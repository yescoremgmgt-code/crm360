"""v2.108 (Boss, 31 Dec 2026): product-wise work.

An order with several products no longer waits for every design: once some products' designs are approved,
the designer (or the Designer In-charge) sends them on to Sales review. They go as a PART of the order —
SO-0341-1, SO-0341-2 … — a normal job card holding copies of those products, so everything after design
(sales review, final copy, plate e-mail, pairing, production, packaging) works on it unchanged. The main order
keeps the other products and moves on itself when they are approved.

The customer, the money and the bill stay on the MAIN order:
- payments are always kept on the main order and every part uses them (2nd payment before plate is checked
  against the whole order); the bill is made on the main order;
- parts never count in money reports, analytics, ledgers or payment lists.

At the end it is ONE order again: when a part's packaging is completed it waits "with the main order"
(stage dispatch, hidden from dispatch). The main order can be approved for dispatch only when every part is
packed, then it is dispatched as one; the parts complete with it.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, object_session

from app.models import OrderItem, OrderItemDesign, SalesOrder, User
from app.services import orders as base
from app.services.errors import ForbiddenError, ServiceError

JOINED = "with_main_order"  # a part's stage_status once packed: waits for the main order at dispatch
DONE = ("completed", "cancelled")

# fields a part copies from its main order (and keeps in step when the main order is changed)
SHARED = (
    "priority", "salesperson_id", "customer_name", "customer_company", "customer_phone", "customer_alt_phone",
    "customer_email", "billing_address", "shipping_address", "city", "state", "pincode", "gstin",
    "design_type", "design_requirements", "reference_order_code", "delivery_date", "delivery_mode",
    "delivery_charges", "delivery_instructions", "special_instructions", "is_old", "pay_later", "pay_later_reason",
    "old_order_date", "order_type", "tax_mode",  # (old_order_no is unique: only on the main order)
)
# fields copied once when the part is made (history of the order up to design)
COPIED_ONCE = (
    "created_by_id", "submitted_at", "submit_count", "reviewed_by_id", "reviewed_at", "review_remarks",
    "designer_id", "designer_assigned_at", "call_status", "first_call_at", "last_call_at",
)
ITEM_COPY = ("product", "product_details", "finished_size", "quantity", "unit", "paper_type", "gsm", "paper_size",
             "printing_colours", "printing_sides", "lamination", "lamination_sides", "finishing", "file_options",
             "rate", "amount", "gst_rate", "taxable", "gst", "line_total")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_part(o: SalesOrder) -> bool:
    return o.parent_id is not None


def root(o: SalesOrder, db: Session | None = None) -> SalesOrder:
    """The main order (the order itself when it isn't a part)."""
    if o.parent_id is None:
        return o
    db = db or object_session(o)
    r = db.get(SalesOrder, o.parent_id) if db is not None else None
    return r or o


def parts(db: Session, o: SalesOrder) -> list[SalesOrder]:
    r = root(o, db)
    return list(db.scalars(select(SalesOrder).where(SalesOrder.parent_id == r.id).order_by(SalesOrder.part_no)))


def main_only():
    """Filter for money / report queries: main orders only (parts never count twice)."""
    return SalesOrder.parent_id.is_(None)


def work_items(o: SalesOrder) -> list[OrderItem]:
    """The products this job card still works on (a main order's products that went on in a part are left out)."""
    return sorted([it for it in (o.items or []) if it.part_order_id is None], key=lambda it: it.position)


# ----------------------------------------------------------------------------- split: approved products → part

def can_split(user: User, o: SalesOrder) -> bool:
    designer = o.designer_id == user.id or base.is_design_incharge(user)
    return designer and o.stage == "designing"


def send_to_review(db: Session, user: User, o: SalesOrder, item_ids: list[int], *, ip: str | None) -> SalesOrder:
    """The designer sends the chosen APPROVED products on to Sales review. All of the order's remaining products
    → the order itself moves on; some of them → a new part. Returns the order that went to Sales review."""
    from app.services import order_design as design

    if not can_split(user, o):
        raise ForbiddenError("Only the order's designer or the Designer In-charge can send products to sales review, "
                             "while the order is in design.")
    its = work_items(o)
    chosen = [it for it in its if it.id in set(item_ids or [])]
    if not chosen:
        raise ServiceError("Choose the approved product(s) to send.", field="item_ids")
    not_ok = [design.item_label(it) for it in chosen if it.design is None or it.design.status != "approved"]
    if not_ok:
        raise ServiceError("Only products whose design the customer approved can go on: " + ", ".join(not_ok) + ".")
    if len(chosen) == len(its):  # everything left: the order itself goes on, as before
        if not design.advance_if_all_approved(db, user, o, why="Designer sent the approved products to sales review"):
            raise ServiceError("This order can't move on now.")
        return o

    p = _make_part(db, o, chosen, stage=("sales_review", "pending_review"))
    r = root(o, db)
    db.refresh(o)
    design._refresh(o)
    # the main order's "approved design" is now one of the products it still has (not the part's)
    mine = [it.design.approved_version_id for it in work_items(o)
            if it.design is not None and it.design.status == "approved" and it.design.approved_version_id]
    o.approved_version_id = mine[-1] if mine else None
    names = ", ".join(design.item_label(it) for it in chosen)
    left = ", ".join(design.item_label(it) for it in work_items(o))
    base._event(db, p, user, "order.part_created", ip=ip, frm=("designing", o.stage_status),
                details={"main_order": r.order_code, "products": names})
    base._event(db, o, user, "order.part_sent", ip=ip,
                details={"part": p.order_code, "products": names, "still_in_design": left})
    if p.salesperson_id:
        base._notify(db, [p.salesperson_id], type="order.customer_approved",
                     title=f"Design approved — {p.order_code} ({names}) is ready for your review",
                     body=f"Part of {r.order_code} · {r.customer_name}. Other products are still in design: {left}.",
                     order=p, actor=user)
    return p


def _make_part(db: Session, o: SalesOrder, chosen: list[OrderItem], *, stage: tuple[str, str]) -> SalesOrder:
    """A new part of o's main order holding copies of the chosen products (with their approved designs)."""
    r = root(o, db)
    now = utcnow()
    n = (db.scalar(select(func.max(SalesOrder.part_no)).where(SalesOrder.parent_id == r.id)) or 0) + 1
    p = SalesOrder(order_number=r.order_number, parent_id=r.id, part_no=n)
    for f in SHARED + COPIED_ONCE:
        setattr(p, f, getattr(o, f))
    p.stage, p.stage_status = stage
    p.design_approved_at = o.design_approved_at or now
    p.product, p.quantity, p.unit = o.product, o.quantity, o.unit  # replaced by the part's own summary below
    # money stays on the main order
    p.amount_total = p.advance = p.rate = p.taxable_total = p.gst_total = None
    db.add(p)
    db.flush()
    versions: list[int] = []
    for pos, it in enumerate(chosen, start=1):
        c = OrderItem(order_id=p.id, position=pos, source_item_id=it.id)
        for f in ITEM_COPY:
            if hasattr(it, f):
                v = getattr(it, f)
                setattr(c, f, list(v or []) if f == "file_options" else v)
        p.items.append(c)
        db.flush()
        d = it.design
        if d is not None:
            db.add(OrderItemDesign(order_id=p.id, item_id=c.id, status=d.status, rejections=d.rejections or 0,
                                   extra_granted=d.extra_granted or 0, extra_used=d.extra_used or 0,
                                   approved_version_id=d.approved_version_id, approved_at=d.approved_at))
            if d.approved_version_id and d.approved_version_id not in versions:
                versions.append(d.approved_version_id)
        it.part_order_id = p.id
    p.approved_version_id = versions[-1] if versions else (o.approved_version_id if not o.items else None)
    _summary(p)
    db.flush()
    return p


# ----------------------------------------------------------------------------- v2.108.1: one card per product at Plate
# (Boss, 31 Dec 2026) Pairing works on single-product jobs, so an order reaching Plate with several products is
# split automatically: the main order keeps product 1, every other product becomes a part. Only while the final
# copy is still needed and none is uploaded (an uploaded / approved proof is never disturbed).

def plate_splittable(db: Session, o: SalesOrder, *, force: bool = False) -> bool:
    """force (v2.110): moved back to Plate — split even when an old final copy is on the order."""
    from app.models import OrderFile

    if o.stage != "plate" or o.stage_status != "final_copy_needed" or o.order_type == "digital":
        return False
    if len(work_items(o)) < 2:
        return False
    if o.plate_pair_id or o.print_group_id:
        return False
    if force:
        return True
    has_final = db.scalar(select(func.count()).select_from(OrderFile).where(
        OrderFile.order_id == o.id, OrderFile.category == "final_copy", OrderFile.deleted_at.is_(None))) or 0
    if not has_final:
        return True
    # v2.111.2: an old final copy that Lallan Sir sent back doesn't count — the order waits for a new one
    from app.models import OrderEvent

    last = db.scalar(select(OrderEvent.action).where(
        OrderEvent.order_id == o.id,
        OrderEvent.action.in_(("order.final_copy_uploaded", "order.final_copy_sent_back", "order.stage_set",
                               "order.stage_moved_back")))
        .order_by(OrderEvent.id.desc()).limit(1))
    return last in ("order.final_copy_sent_back", "order.stage_set", "order.stage_moved_back")


def split_at_plate(db: Session, user, o: SalesOrder, *, ip: str | None = None, force: bool = False) -> list[SalesOrder]:
    """One card per product at Plate. Returns the new parts (empty when the order isn't splittable)."""
    from app.services import order_design as design

    if not plate_splittable(db, o, force=force):
        return []
    its = work_items(o)
    made = []
    for it in its[1:]:
        p = _make_part(db, o, [it], stage=("plate", "final_copy_needed"))
        p.sales_reviewed_by_id, p.sales_reviewed_at = o.sales_reviewed_by_id, o.sales_reviewed_at
        p.sales_review_remarks = o.sales_review_remarks
        p.plate_status = "pending"
        p.plate_designer_id = o.plate_designer_id
        p.no_plate = o.no_plate  # v2.110: a No-plates job stays on No plates
        made.append(p)
    db.flush()
    db.refresh(o)
    left = work_items(o)
    mine = [x.design.approved_version_id for x in left
            if x.design is not None and x.design.status == "approved" and x.design.approved_version_id]
    o.approved_version_id = mine[-1] if mine else o.approved_version_id
    codes = ", ".join(f"{p.order_code} ({design.item_label(p.items[0])})" for p in made)
    base._event(db, o, user, "order.plate_split", ip=ip,
                details={"kept": ", ".join(design.item_label(x) for x in left), "parts": codes})
    for p in made:
        base._event(db, p, user, "order.part_created", ip=ip, frm=("plate", "final_copy_needed"),
                    details={"main_order": root(o, db).order_code, "products": design.item_label(p.items[0]),
                             "why": "One card per product at Plate"})
    if o.plate_designer_id:
        base._notify(db, [o.plate_designer_id], type="order.plate",
                     title=f"{o.order_code} is now {len(made) + 1} plate cards — one per product",
                     body=f"{design.item_label(left[0]) if left else o.product} stays on {o.order_code}; {codes}. "
                          "Upload a final copy for each (or pair them).", order=o, actor=user)
    return made


def split_waiting_at_plate(db: Session) -> int:
    """Every minute: multi-product orders waiting at 'Final copy needed' become one card per product."""
    from types import SimpleNamespace

    system = SimpleNamespace(id=0, full_name="System")
    n = 0
    for o in list(db.scalars(select(SalesOrder).where(SalesOrder.stage == "plate",
                                                      SalesOrder.stage_status == "final_copy_needed"))):
        if plate_splittable(db, o):
            try:
                with db.begin_nested():  # one bad order never stops the others
                    split_at_plate(db, system, o)
                n += 1
            except Exception:  # noqa: BLE001
                import logging

                logging.getLogger(__name__).exception("Plate split failed for %s", o.order_code)
    return n


def _summary(p: SalesOrder) -> None:
    """The part's own product / quantity summary (from its products)."""
    from app.services import order_items as oi

    its = sorted(p.items or [], key=lambda x: x.position)
    if not its:
        return
    s = oi.order_summary([oi.item_dict(it) for it in its])
    for k in ("product", "quantity", "unit", "file_options", *oi.SPEC_FIELDS):
        if k in s:
            setattr(p, k, s[k])


# ----------------------------------------------------------------------------- keep parts in step with the main order

def sync_parts(db: Session, r: SalesOrder) -> None:
    """After the main order is changed: customer / delivery details and the products' specifications."""
    if r.parent_id is not None:
        return
    ps = parts(db, r)
    if not ps:
        return
    src = {it.id: it for it in r.items or []}
    for p in ps:
        if p.stage in DONE:
            continue
        for f in SHARED:
            setattr(p, f, getattr(r, f))
        for c in p.items or []:
            it = src.get(c.source_item_id or 0)
            if it is None:
                continue
            for f in ITEM_COPY:
                if hasattr(it, f):
                    v = getattr(it, f)
                    setattr(c, f, list(v or []) if f == "file_options" else v)
        _summary(p)


def check_main_items_edit(o: SalesOrder, items: list[dict] | None) -> None:
    """A main order with parts: products can be changed but not added, removed or re-ordered."""
    if items is None or o.parent_id is not None:
        return
    if any(it.part_order_id for it in o.items or []) and len(items) != len(o.items or []):
        raise ServiceError("Some products of this order already went on as a part. Products can be changed here, "
                           "but not added or removed.", field="items")


# ----------------------------------------------------------------------------- end: one order again at dispatch

def join_main(db: Session, user: User, p: SalesOrder, *, ip: str | None) -> None:
    """A part's packaging is completed: it waits with the main order (not shown in dispatch)."""
    r = root(p, db)
    before = (p.stage, p.stage_status)
    p.stage, p.stage_status = "dispatch", JOINED
    base._event(db, p, user, "order.part_packed", frm=before, ip=ip, details={"main_order": r.order_code})
    waiting = [x.order_code for x in parts_not_packed(db, r)]
    if r.stage == "packaging" and r.dispatch_approval == "pending" and not waiting:
        base._notify(db, base.people_with_role(db, "packaging_incharge"), type="order.dispatch_approval",
                     title=f"All parts packed — {r.order_code} can be approved for dispatch",
                     body=f"{r.customer_name}", order=r, actor=user)


def parts_not_packed(db: Session, r: SalesOrder) -> list[SalesOrder]:
    return [p for p in parts(db, r) if p.stage not in DONE and p.stage_status != JOINED]


def require_parts_packed(db: Session, r: SalesOrder) -> None:
    waiting = parts_not_packed(db, r)
    if waiting:
        raise ServiceError("The whole order goes together. Still to be packed: "
                           + ", ".join(f"{p.order_code} ({base.STAGES.get(p.stage, p.stage)})" for p in waiting) + ".")


def follow_main(db: Session, user: User, r: SalesOrder, *, ip: str | None) -> None:
    """The main order was dispatched / delivered / cancelled: its parts follow it."""
    for p in parts(db, r):
        if p.stage in DONE:
            continue
        before = (p.stage, p.stage_status)
        if r.stage == "cancelled":
            p.stage, p.stage_status = "cancelled", "cancelled"
            p.cancelled_at = utcnow()
            p.cancel_reason = f"Main order {r.order_code} cancelled"
            from app.services import paper_stock as ps

            ps.release_order(db, user, p)
        elif r.stage == "completed":
            p.stage, p.stage_status = "completed", "completed"
            p.dispatched_at = p.dispatched_at or r.dispatched_at
            p.delivered_at = p.completed_at = utcnow()
            p.delivered_on = r.delivered_on
        elif r.stage_status in ("dispatched", "in_transit"):
            p.dispatched_at = p.dispatched_at or r.dispatched_at
            continue
        else:
            continue
        base._event(db, p, user, "order.part_followed", frm=before, ip=ip,
                    details={"main_order": r.order_code, "to": base.STAGES.get(p.stage, p.stage)})


# ----------------------------------------------------------------------------- shown on the order page

def info(db: Session, o: SalesOrder) -> dict | None:
    from app.services import order_design as design

    r = root(o, db)
    ps = parts(db, r)
    if not ps and o.parent_id is None:
        return None
    jobs = [{"id": x.id, "order_code": x.order_code, "is_main": x.parent_id is None,
             "products": ", ".join(design.item_label(it) for it in work_items(x)) or x.product,
             "stage": x.stage, "stage_label": base.STAGES.get(x.stage, x.stage),
             "status_label": base.status_label(x.stage, x.stage_status)} for x in [r, *ps]]
    return {"main_id": r.id, "main_code": r.order_code, "is_part": o.parent_id is not None, "part_no": o.part_no,
            "count": len(ps), "jobs": jobs,
            "main_items": ([{"label": design.item_label(it),
                             "part_code": next((x.order_code for x in ps if x.id == it.part_order_id), None)}
                            for it in sorted(r.items or [], key=lambda x: x.position)])}


def can_view_via_parts(db: Session, user: User, order_id: int) -> bool:
    """Someone who works on a part may open the main order's design files (the approved proofs live there)."""
    return any(base.can_view(user, p) for p in db.scalars(select(SalesOrder).where(SalesOrder.parent_id == order_id)))


def job_product(o: SalesOrder) -> str:
    """What this job card makes: a main order with parts shows only the products it still works on."""
    its = (o.items or [])
    if not any(it.part_order_id for it in its):
        return o.product
    from app.services import order_items as oi

    left = work_items(o)
    return oi.summary_name([{"product": it.product} for it in left]) if left else o.product


def job_quantity(o: SalesOrder):
    if not any(it.part_order_id for it in (o.items or [])):
        return o.quantity
    return sum((it.quantity or 0) for it in work_items(o)) or o.quantity


# ----------------------------------------------------------------------------- v2.113: client wants a change
# (Boss, 1 Jan 2027) The client approved a design, it went on to sales review / plate, then the client asks for a
# change. The order's designer or the Designer In-charge sends THAT product back to design; the client approves the
# new proof again. Other products of the order carry on (the changed product goes back as its own part).

CHANGE_PLATE_STATUSES = ("final_copy_needed", "final_copy_review", "ready_to_send")


def can_client_change(user: User, o: SalesOrder) -> bool:
    who = o.designer_id == user.id or base.is_design_incharge(user) or base.is_admin(user)
    at = o.stage == "sales_review" or (o.stage == "plate" and o.stage_status in CHANGE_PLATE_STATUSES
                                       and o.plate_status != "sent")
    return who and at


def client_change(db: Session, user: User, o: SalesOrder, item_id: int, reason: str, *, ip: str | None) -> SalesOrder:
    from app.services import order_design as design
    from app.services.order_stage_jump import move_back

    if not can_client_change(user, o):
        raise ForbiddenError("Only the order's designer or the Designer In-charge can do this, at Sales review or at "
                             "Plate before the plate is sent.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ServiceError("Write what the client wants changed.", field="reason")
    its = work_items(o)
    it = next((x for x in its if x.id == item_id), None)
    if it is None:
        raise ServiceError("Choose the product.", field="item_id")
    if o.plate_pair_id or o.print_group_id:
        raise ServiceError("This job is paired / grouped on the Plates board. Unpair or ungroup it first.")
    label = design.item_label(it)
    if len(its) > 1:  # only this product goes back — as its own part
        target = _make_part(db, o, [it], stage=("designing", "revision_required"))
        target.no_plate = o.no_plate
        db.flush()
        titem = target.items[0]
        base._event(db, o, user, "order.client_change", remarks=reason, ip=ip,
                    details={"product": label, "part": target.order_code})
        base._event(db, target, user, "order.client_change", remarks=reason, ip=ip, frm=(o.stage, o.stage_status),
                    details={"product": label, "from": o.order_code})
    else:
        move_back(db, user, o, "designing", designer_id=None,
                  remarks=f"Client wants a change ({label}): {reason}".ljust(12, "."), ip=ip)
        target, titem = o, it
        base._event(db, o, user, "order.client_change", remarks=reason, ip=ip, details={"product": label})
    d = titem.design
    if d is not None:
        d.status = "changes"
        d.approved_version_id = None
        d.approved_at = None
    target.approved_version_id = None
    target.design_approved_at = None
    target.stage, target.stage_status = "designing", "revision_required"
    db.flush()
    design._refresh(target)
    to = {target.salesperson_id, target.plate_designer_id, target.designer_id} - {None, user.id}
    if to:
        base._notify(db, list(to), type="order.design",
                     title=f"Client wants a change — {target.order_code} ({label}) back to design",
                     body=f"{target.customer_name}: {reason}. The client approves the new proof again.",
                     order=target, actor=user)
    return target
