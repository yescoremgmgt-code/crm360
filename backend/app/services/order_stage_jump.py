"""v2.43: the Boss puts an order straight onto the stage it is really at (agreed 3 Dec 2026).

- Boss only, any order, forward only. Every stage in between counts as done (the stage tracker shows them complete)
  and one timeline entry records the jump with the Boss's name and remark.
- Silent: nobody is notified. The stage clock starts now; skipped stages get no delay warnings.
- Payments are not touched and payment checks are not applied to the jump. Payments are added later as usual; the
  Boss chooses whether each one is the advance, 2nd or final payment.
- From the new stage on, everything works as normal for everyone.

v2.51 (Boss, 8 Dec 2026): the stage can also be moved BACK when required (a reason of at least 10 characters).
The work recorded for the stages after the new one is reopened (approvals, plate, packaging, dispatch, completion);
production steps, design proofs, payments and bills are kept. The order's designer is told when a job comes back
to design; everything else stays silent like the forward jump.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.models import SalesOrder, User
from app.services import orders as base
from app.services.errors import ForbiddenError, ServiceError

FLOW = ["sales", "management", "design", "designing", "sales_review", "plate", "production", "packaging", "dispatch",
        "completed"]
TARGETS = {
    "management": "Management review",
    "design": "Design — designer assigned (call pending)",
    "designing": "Designing",
    "sales_review": "Sales review (customer approved the design)",
    "plate": "Plate",
    "production": "Production / printing",
    "packaging": "Packaging",
    "dispatch": "Dispatch (approved, ready to send)",
    "completed": "Delivered / completed",
}
NEEDS_DESIGNER = ("design", "designing")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


BACK_REASON_MIN = 10


def options(o: SalesOrder) -> list[dict]:
    """Stages the order can be moved to: forward (v2.43) and back (v2.51)."""
    if o.stage == "cancelled" or o.stage not in FLOW:
        return []
    at = FLOW.index(o.stage)
    return [{"stage": k, "label": PART_LABELS.get(k, v) if o.parent_id else v, "needs_designer": k in NEEDS_DESIGNER,
             "direction": "forward" if FLOW.index(k) > at else "back"}
            for k, v in TARGETS.items() if FLOW.index(k) != at and _part_ok(o, k)]


# v2.111 (Boss, 31 Dec 2026): each product (part) is moved on its own after plates — up to "packed", where it
# waits for the main order, which is dispatched as one
PART_TARGETS = ("designing", "sales_review", "plate", "production", "packaging", "dispatch")
PART_LABELS = {"dispatch": "Packed — goes with the main order"}


def _part_ok(o: SalesOrder, target: str) -> bool:
    """v2.108: a part only moves between design and packaging; it is dispatched with its main order."""
    return o.parent_id is None or target in PART_TARGETS


def move_back(db: Session, user: User, o: SalesOrder, target: str, *, designer_id: int | None,
              remarks: str | None, ip: str | None) -> SalesOrder:
    """v2.51: put the order back on an earlier stage; the later stages' work is reopened."""
    reason = (remarks or "").strip()
    if len(reason) < BACK_REASON_MIN:
        raise ServiceError(f"Write why the order is going back (at least {BACK_REASON_MIN} characters).",
                           field="remarks")
    designer = None
    if designer_id:
        designer = db.get(User, designer_id)
        if designer is None or not designer.is_active or "designer" not in (designer.work_roles or []):
            raise ServiceError("Choose an active designer.", field="designer_id")
    if target in NEEDS_DESIGNER and designer is None and o.designer_id is None:
        raise ServiceError("Choose the designer who will work on this order.", field="designer_id")
    now = utcnow()
    before = (o.stage, o.stage_status)
    reopened = [TARGETS[s] for s in FLOW[FLOW.index(target) + 1:FLOW.index(o.stage) + 1] if s in TARGETS]
    before_ = lambda s: FLOW.index(target) < FLOW.index(s)  # noqa: E731 — "the order is now before stage s"

    if designer is not None and o.designer_id != designer.id:
        o.designer_id, o.designer_assigned_at = designer.id, now
    if before_("design"):  # back to management review
        o.reviewed_by_id = o.reviewed_at = None
        o.call_due_at = None
    if before_("sales_review"):  # the design is open again
        o.design_approved_at = None
        o.approved_version_id = None
    if before_("plate"):
        o.sales_reviewed_by_id = o.sales_reviewed_at = None
        o.plate_status = None
        o.plate_started_at = o.plate_sent_at = None
    elif target == "plate":
        o.plate_status = "pending"
        o.plate_sent_at = None
    if before_("production"):
        o.production_started_at = None
    if before_("packaging"):
        o.production_completed_at = None
        o.packaging_status = None
        o.packaging_completed_at = None
    elif target == "packaging":
        o.packaging_status = "pending"
        o.packaging_completed_at = None
    if before_("dispatch"):
        o.dispatch_approval = None
        o.dispatch_approved_by_id = o.dispatch_approved_at = None
        o.dispatch_status = None
    elif target == "dispatch":
        o.dispatch_status = "ready"
    if before_("completed"):
        o.dispatched_at = o.delivered_at = o.completed_at = None
        o.delivered_on = None
    if target == "production":
        from app.services import order_production as prod

        prod._start_production(db, user, o, notify=False)  # keeps the existing steps

    o.stage, o.stage_status = {
        "management": ("management", "pending"),
        "design": ("design", "designer_assigned"),
        "designing": ("designing", "matter_received"),
        "sales_review": ("sales_review", "pending_review"),
        "plate": ("plate", "final_copy_needed"),  # v2.104.2: the final copy still needs Lallan Sir's approval
        "production": ("production", "in_progress"),
        "packaging": ("packaging", "pending"),
        "dispatch": ("dispatch", "ready_for_dispatch"),
    }[target]
    o.delay_alerted_at = None
    if target == "plate":
        _to_plate(db, user, o)
    base._event(db, o, user, "order.stage_moved_back", remarks=reason, frm=before, ip=ip,
                details={"to": TARGETS[target], "reopened": reopened,
                         "designer": designer.full_name if designer else None})
    if target in NEEDS_DESIGNER and o.designer_id and o.designer_id != user.id:
        base._notify(db, [o.designer_id], type="order.stage_moved_back",
                     title=f"Order back in design: {o.order_code}",
                     body=f"{o.customer_name} — {reason} (by {user.full_name})", order=o, actor=user)
    return o


def set_stage(db: Session, user: User, o: SalesOrder, target: str, *, designer_id: int | None,
              dispatch_date: date | None, remarks: str | None, ip: str | None) -> SalesOrder:
    if not base.has_role(user, "management"):  # v2.45.1: the Boss, Satish and Lalan
        raise ForbiddenError("Only the Boss, Satish Sir or Lalan Sir can set an order's stage directly.")
    if o.stage == "cancelled":
        raise ServiceError("This order is cancelled.")
    if target not in TARGETS or not _part_ok(o, target):
        raise ServiceError("Choose the stage the order is at now." if target not in TARGETS else
                           "A part goes no further than packaging — it is dispatched with its main order.", field="stage")
    if o.stage not in FLOW or FLOW.index(target) == FLOW.index(o.stage):
        raise ServiceError("The order is already at this stage.", field="stage")
    if o.parent_id is not None and target == "dispatch":  # v2.111: a part is "packed — goes with the main order"
        if o.stage != "packaging":
            set_stage(db, user, o, "packaging", designer_id=designer_id, dispatch_date=None, remarks=remarks, ip=ip)
        o.packaging_status = "completed"
        o.packaging_completed_at = o.packaging_completed_at or utcnow()
        from app.services.order_parts import join_main

        join_main(db, user, o, ip=ip)
        return o
    if FLOW.index(target) < FLOW.index(o.stage):  # v2.51: backwards
        return move_back(db, user, o, target, designer_id=designer_id, remarks=remarks, ip=ip)

    designer = None
    if designer_id:
        designer = db.get(User, designer_id)
        if designer is None or not designer.is_active or "designer" not in (designer.work_roles or []):
            raise ServiceError("Choose an active designer.", field="designer_id")
    if target in NEEDS_DESIGNER and designer is None and o.designer_id is None:
        raise ServiceError("Choose the designer working on this order.", field="designer_id")
    from app.services.tasks import today

    if dispatch_date and dispatch_date > today():
        raise ServiceError("The dispatch date can't be in the future.", field="dispatch_date")

    if o.parent_id is None and FLOW.index(target) >= FLOW.index("dispatch"):
        from app.services.order_parts import require_parts_packed

        require_parts_packed(db, o)  # v2.108: the whole order goes together
    now = utcnow()
    before = (o.stage, o.stage_status)
    at = lambda s: FLOW.index(target) >= FLOW.index(s)  # noqa: E731 — "the order has reached stage s"
    skipped = [TARGETS[s] for s in FLOW[FLOW.index(o.stage) + 1:FLOW.index(target)] if s in TARGETS]

    # submitted (a draft or returned order jumping forward)
    if o.submitted_at is None:
        o.submitted_at = now
        o.submit_count = (o.submit_count or 0) + 1
    # management review done
    if at("design") and o.reviewed_at is None:
        o.reviewed_by_id, o.reviewed_at = user.id, now
        o.review_remarks = o.review_remarks or f"Stage set directly by {user.full_name}."
    # designer (silent: no call timer, no message)
    if designer is not None and o.designer_id != designer.id:
        o.designer_id, o.designer_assigned_at = designer.id, o.designer_assigned_at or now
    if at("design"):
        o.call_due_at = None
        if o.designer_id and o.designer_assigned_at is None:
            o.designer_assigned_at = now
    if at("designing") and o.designer_id and o.first_call_at is None:
        o.first_call_at = now  # the designer can work on it straight away
    # design approved by the customer and reviewed by sales
    if at("sales_review") and o.design_approved_at is None:
        o.design_approved_at = now
    if at("plate") and o.sales_reviewed_at is None:
        o.sales_reviewed_by_id, o.sales_reviewed_at = user.id, now
        o.sales_review_remarks = o.sales_review_remarks or f"Stage set directly by {user.full_name}."
    # production steps exist from production onwards (the production team updates them as usual)
    if at("production"):
        from app.services import order_production as prod

        prod._start_production(db, user, o, notify=False)
        o.production_started_at = o.production_started_at or now
    if at("packaging"):
        o.production_completed_at = o.production_completed_at or now
        o.packaging_status = "pending" if target == "packaging" else "completed"
    if at("dispatch"):
        o.dispatch_approval, o.dispatch_approved_by_id = "approved", user.id
        o.dispatch_approved_at = o.dispatch_approved_at or now
        o.dispatch_status = o.dispatch_status or "ready"
        o.delivery_address = o.delivery_address or o.shipping_address or o.billing_address
        o.dispatch_quantity = o.dispatch_quantity or o.packed_quantity
        o.dispatch_packages = o.dispatch_packages or o.packages_count
    if dispatch_date:
        o.dispatch_date = dispatch_date

    o.stage, o.stage_status = {
        "management": ("management", "pending"),
        "design": ("design", "designer_assigned"),
        "designing": ("designing", "matter_received"),
        "sales_review": ("sales_review", "pending_review"),
        "plate": ("plate", "final_copy_needed"),  # v2.104.2: the final copy still needs Lallan Sir's approval
        "production": ("production", "in_progress"),
        "packaging": ("packaging", "pending"),
        "dispatch": ("dispatch", "ready_for_dispatch"),
        "completed": ("completed", "completed"),
    }[target]
    if target == "completed":
        o.dispatch_status = "delivered"
        o.dispatched_at = o.dispatched_at or now
        o.delivered_at = o.delivered_at or now
        o.completed_at = o.completed_at or now
    if target == "plate":
        _to_plate(db, user, o)
    base._event(db, o, user, "order.stage_set", remarks=(remarks or "").strip() or None, frm=before, ip=ip,
                details={"to": TARGETS[target], "skipped": skipped,
                         "designer": designer.full_name if designer else None,
                         "dispatch_date": dispatch_date.isoformat() if dispatch_date else None})
    if o.parent_id is None and target == "completed":
        from app.services.order_parts import follow_main

        follow_main(db, user, o, ip=ip)  # v2.108
    return o


def _to_plate(db: Session, user: User, o: SalesOrder) -> None:
    """v2.104.2 (Boss, 29 Dec 2026): an order put at Plate by Set stage / Move back starts at "Final copy needed" —
    the plate designer uploads the final copy and Lallan Sir approves it before "Ready to send plate"."""
    from app.services import plate_team

    o.plate_status = "pending"
    o.plate_sent_at = None
    o.plate_pair_id = None
    o.plate_designer_id = plate_team.choose(db, o)
    if o.plate_designer_id and o.plate_designer_id != user.id:
        base._notify(db, [o.plate_designer_id], type="order.plate", title=f"Final copy needed: {o.order_code}",
                     body=f"{o.customer_name} — stage set to Plate by {user.full_name}", order=o, actor=user)
    # v2.110 (Boss, 31 Dec 2026): an order put back at Plate splits into one card per product, even with an old
    # final copy — every card needs a new final copy and Lallan Sir's approval
    from app.services.order_parts import split_at_plate

    db.flush()
    split_at_plate(db, user, o, force=True)
