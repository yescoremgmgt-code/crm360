"""Sales orders Phase O4 — blueprint stages 11–12.

Stage 11  Packaging In-charge: Pending → Packaging In Progress → Quantity Verification → Bill Matching →
          Packaging Completed. Checks: specifications, quantity, packaging condition, shortage / excess /
          damaged material, bill number + date + billed quantity, and the quantity must match the bill.
          Dispatch approval gate: approve only when everything above is done; a rejection needs a reason
          and sends the order back to packaging for correction.
Stage 12  Dispatch team (sees only dispatch-approved orders): Ready → Dispatched → In Transit → Delivered,
          with date, transporter / courier, vehicle number, LR / tracking number, packages, quantity,
          delivery address. Delivered → "Order Completed".
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.models import SalesOrder, User, Vendor
from app.services import orders as base
from app.services.errors import ForbiddenError, ServiceError

PACKAGING_STATUSES = {
    "pending": "Pending",
    "in_progress": "Packaging In Progress",
    "quantity_verification": "Quantity Verification",
    "bill_matching": "Final check",  # v2.16: bills are separate records; no bill needed here
    "completed": "Packaging Completed",
}
DISPATCH_STATUSES = {
    "ready": "Ready for Dispatch",
    "dispatched": "Dispatched",
    "in_transit": "In Transit",
    "delivered": "Delivered",
}
APPROVAL_LABELS = {
    "pending": "Pending Approval",
    "approved": "Approved for Dispatch",
    "rejected": "Rejected – Correction Required",
}
# stage_status shown in lists while in packaging / dispatch
STAGE_STATUS_FOR_PACKAGING = {
    "pending": "pending",
    "in_progress": "packing",
    "quantity_verification": "quantity_verification",
    "bill_matching": "bill_matching",
}
PACK_FIELDS = {
    "packed_quantity": "Packed quantity",
    "shortage_quantity": "Shortage",
    "excess_quantity": "Excess",
    "damaged_quantity": "Damaged",
    "packages_count": "Packages / cartons",
    "spec_check_ok": "Specifications checked",
    "condition_ok": "Packaging condition OK",
    "bill_number": "Bill number",
    "bill_date": "Bill date",
    "billed_quantity": "Billed quantity",
    "packaging_remarks": "Remarks",
}
DISPATCH_FIELDS = {
    "dispatch_date": "Dispatch date",
    "transporter": "Transporter / courier",
    "vehicle_number": "Vehicle number",
    "lr_number": "LR / tracking number",
    "dispatch_packages": "Packages",
    "dispatch_quantity": "Dispatch quantity",
    "delivery_address": "Delivery address",
    "dispatch_remarks": "Remarks",
    "delivered_on": "Delivered on",
    "received_by": "Received by",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> date:
    from app.services.tasks import today

    return today()


def _fmt(v) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, date):
        return v.strftime("%d %b %Y")
    return str(v)


# ----------------------------------------------------------------------------- permissions / visibility

def is_packaging(user: User) -> bool:
    return "packaging_incharge" in (user.work_roles or [])


def is_dispatch(user: User) -> bool:
    return "dispatch" in (user.work_roles or [])


def fulfilment_can_view(user: User, o: SalesOrder) -> bool:
    if is_packaging(user) and o.stage in ("packaging", "dispatch", "completed"):
        return True
    # The dispatch team sees only orders the Packaging In-charge approved.
    return is_dispatch(user) and o.stage in ("dispatch", "completed") and o.dispatch_approval == "approved"


def fulfilment_permissions(user: User, o: SalesOrder) -> dict[str, bool]:
    packer = base.has_role(user, "packaging_incharge")
    awaiting = o.stage == "packaging" and o.dispatch_approval == "pending"
    return {
        "packaging": packer and o.stage == "packaging" and not awaiting,
        "approve_dispatch": packer and awaiting,
        "dispatch": base.has_role(user, "dispatch") and o.stage == "dispatch" and o.parent_id is None,  # v2.108
    }


def bill_matches(o: SalesOrder) -> bool:
    return (
        o.packed_quantity is not None
        and o.billed_quantity is not None
        and bool(o.bill_number)
        and o.bill_date is not None
        and o.packed_quantity == o.billed_quantity
    )


def readiness(o: SalesOrder) -> list[str]:
    """What is still missing before dispatch can be approved (empty = ready)."""
    missing = []
    if o.packaging_status != "completed":
        missing.append("Packaging is not marked completed")
    if o.quantity_verified_at is None or o.packed_quantity is None:
        missing.append("Quantity is not verified")
    if not o.spec_check_ok:
        missing.append("Specifications are not checked")
    if not o.condition_ok:
        missing.append("Packaging condition is not confirmed")
    from sqlalchemy.orm import object_session

    db = object_session(o)
    if db is not None and o.parent_id is None:  # v2.108: the whole order goes together
        from app.services.order_parts import parts_not_packed

        waiting = parts_not_packed(db, o)
        if waiting:
            missing.append("Parts still to be packed: " + ", ".join(p.order_code for p in waiting))
    return missing  # v2.16: the bill is a separate record and is not needed for dispatch


def expected_quantity(db: Session, o: SalesOrder) -> int | None:
    """Quantity coming out of the last production step (for reference while packing)."""
    from app.services.order_production import processes

    for p in reversed(processes(db, o)):
        if p.status == "not_required":
            continue
        if p.quantity_done is not None:
            return max(0, p.quantity_done - (p.quantity_rejected or 0))
        if p.quantity_received is not None:
            return p.quantity_received
        return None
    return None


# ----------------------------------------------------------------------------- stage 11: packaging

def update_packaging(db: Session, user: User, o: SalesOrder, data: dict, *, ip: str | None) -> SalesOrder:
    if not fulfilment_permissions(user, o)["packaging"]:
        if o.stage == "packaging" and o.dispatch_approval == "pending":
            raise ServiceError("Packaging is waiting for dispatch approval. Approve or reject it first.")
        raise ForbiddenError("Only the Packaging In-charge can update packaging, while the order is in packaging.")
    order = list(PACKAGING_STATUSES)
    current = o.packaging_status or "pending"
    status = data.get("status") or current
    if status not in PACKAGING_STATUSES:
        raise ServiceError("Unknown packaging status.", field="status")
    if order.index(status) < order.index(current):
        raise ServiceError("The packaging status can't go backwards. Add a remark instead.", field="status")

    values = {k: data[k] for k in PACK_FIELDS if k in data}
    for k, v in list(values.items()):
        if isinstance(v, str):
            values[k] = v.strip() or None
    merged = {k: values.get(k, getattr(o, k)) for k in PACK_FIELDS}

    # What each status needs.
    idx = order.index(status)
    if idx >= order.index("quantity_verification") and merged["packed_quantity"] is None:
        raise ServiceError("Enter the packed quantity for quantity verification.", field="packed_quantity")
    if status == "completed":
        if not merged["spec_check_ok"] or not merged["condition_ok"]:
            raise ServiceError("Confirm the specifications check and the packaging condition before completing.")
        if not merged["packages_count"]:
            raise ServiceError("Enter the number of packages / cartons.", field="packages_count")
    if any(merged[f] is not None and merged[f] < 0 for f in ("packed_quantity", "shortage_quantity", "excess_quantity",
                                                             "damaged_quantity", "packages_count", "billed_quantity")):
        raise ServiceError("Quantities can't be negative.")

    changes = []
    if status != current or o.packaging_status is None:
        changes.append({"field": "packaging_status", "label": "Packaging status",
                        "old": PACKAGING_STATUSES.get(o.packaging_status or "", None), "new": PACKAGING_STATUSES[status]})
    for k, new in values.items():
        old = getattr(o, k)
        if old != new:
            changes.append({"field": k, "label": PACK_FIELDS[k], "old": _fmt(old), "new": _fmt(new)})
            setattr(o, k, new)
    if not changes:
        raise ServiceError("Nothing was changed.")

    now = utcnow()
    o.packaging_status = status
    o.packaging_by_id = user.id
    if status != "pending" and o.packing_started_at is None:
        o.packing_started_at = now
    if idx >= order.index("quantity_verification") and (o.quantity_verified_at is None or "packed_quantity" in values):
        o.quantity_verified_at, o.quantity_verified_by_id = now, user.id
    if idx >= order.index("bill_matching"):
        o.bill_matched_at = now if bill_matches(o) else None

    before = (o.stage, o.stage_status)
    if status == "completed" and o.parent_id is not None:  # v2.108: a part waits with its main order
        o.packaging_completed_at = now
        base._event(db, o, user, "order.packaging", changes=changes, ip=ip, details={"status": PACKAGING_STATUSES[status]})
        from app.services.order_parts import join_main

        join_main(db, user, o, ip=ip)
        return o
    if status == "completed":
        o.packaging_completed_at = now
        o.dispatch_approval = "pending"
        o.stage_status = "awaiting_dispatch_approval"
        o.dispatch_rejection_reason = None
    else:
        # After a rejection the order stays flagged until packaging is completed again.
        o.stage_status = "correction_required" if o.dispatch_approval == "rejected" else STAGE_STATUS_FOR_PACKAGING[status]
    base._event(db, o, user, "order.packaging", changes=changes, ip=ip,
                frm=before if before[1] != o.stage_status else None,
                details={"status": PACKAGING_STATUSES[status]})
    if status == "completed":
        from app.services import order_payments as pay

        pay.after_packaging_completed(db, user, o)  # v2.9: ask the salesperson for the final payment
        base._notify(db, base.people_with_role(db, "packaging_incharge"), type="order.dispatch_approval",
                     title=f"Dispatch approval needed — {o.order_code}",
                     body=f"Packed {o.packed_quantity} in {o.packages_count} packages · Bill {o.bill_number}", order=o, actor=user)
    return o


def decide_dispatch(db: Session, user: User, o: SalesOrder, *, approve: bool, reason: str | None,
                    ip: str | None) -> SalesOrder:
    if not fulfilment_permissions(user, o)["approve_dispatch"]:
        raise ForbiddenError("Only the Packaging In-charge can approve dispatch, after packaging is completed.")
    before = (o.stage, o.stage_status)
    now = utcnow()
    if approve:
        missing = readiness(o)
        if missing:
            raise ServiceError("Dispatch can't be approved yet: " + "; ".join(missing) + ".")
        from app.services import order_payments as pay

        pay.require_verified_final(db, o)  # v2.9: final payment verified before dispatch
        from app.services.order_parts import parts, require_parts_packed

        require_parts_packed(db, o)  # v2.108: the whole order goes together
        o.dispatch_approval, o.dispatch_approved_by_id, o.dispatch_approved_at = "approved", user.id, now
        o.stage, o.stage_status = "dispatch", "ready_for_dispatch"
        o.dispatch_status = "ready"
        o.delivery_address = o.delivery_address or o.shipping_address or o.billing_address
        o.dispatch_quantity = o.dispatch_quantity or ((o.packed_quantity or 0) + sum(
            (p.packed_quantity or 0) for p in parts(db, o) if p.stage != "cancelled") or None)  # v2.108: + its parts
        o.dispatch_packages = o.dispatch_packages or ((o.packages_count or 0) + sum(
            (p.packages_count or 0) for p in parts(db, o) if p.stage != "cancelled") or None)  # v2.108: + its parts
        base._event(db, o, user, "order.dispatch_approved", frm=before, ip=ip,
                    remarks=(reason or "").strip() or None)
        base._notify(db, base.people_with_role(db, "dispatch"), type="order.dispatch",
                     title=f"Approved for dispatch — {o.order_code}: {o.customer_name}",
                     body=f"{o.packed_quantity} {o.unit} in {o.packages_count} packages to {o.city or 'customer'}",
                     order=o, actor=user)
    else:
        reason = (reason or "").strip()
        if len(reason) < 5:
            raise ServiceError("A reason is required to reject dispatch readiness.", field="reason")
        o.dispatch_approval, o.dispatch_rejection_reason = "rejected", reason
        o.dispatch_rejections += 1
        o.packaging_status = "in_progress"
        o.packaging_completed_at = None
        o.stage_status = "correction_required"
        base._event(db, o, user, "order.dispatch_rejected", remarks=reason, frm=before, ip=ip,
                    details={"rejections": o.dispatch_rejections})
        if o.packaging_by_id and o.packaging_by_id != user.id:
            base._notify(db, [o.packaging_by_id], type="order.dispatch_rejected",
                         title=f"Packaging correction needed — {o.order_code}", body=reason, order=o, actor=user)
    return o


# ----------------------------------------------------------------------------- stage 12: dispatch & delivery

def update_dispatch(db: Session, user: User, o: SalesOrder, data: dict, *, ip: str | None) -> SalesOrder:
    if not fulfilment_permissions(user, o)["dispatch"]:
        raise ForbiddenError("Only the dispatch team can update dispatch, for orders approved for dispatch.")
    if o.dispatch_approval != "approved":
        raise ForbiddenError("Dispatch can't start until the Packaging In-charge has approved it.")
    order = list(DISPATCH_STATUSES)
    current = o.dispatch_status or "ready"
    status = data.get("status") or current
    # v2.96: transport / courier charges — compulsory when the order is marked dispatched
    from app.services import freight as fr

    f_amt, f_by, f_dc = data.pop("freight_amount", None), data.pop("freight_paid_by", None), data.pop("delivery_charges", None)
    freight_changed = False
    if f_amt is not None:
        freight_changed = fr.apply_freight(db, user, o, amount=f_amt, paid_by=f_by, dc=f_dc, ip=ip, check_perm=False)
    if (status in DISPATCH_STATUSES and order.index(status) >= order.index("dispatched")
            and order.index(current) < order.index("dispatched") and o.freight_amount is None and o.order_type != "digital"):
        raise ServiceError("Enter the transport / courier charges (₹, 0 for self pickup) to mark it dispatched.",
                           field="freight_amount")
    if status not in DISPATCH_STATUSES:
        raise ServiceError("Unknown dispatch status.", field="status")
    if order.index(status) < order.index(current):
        raise ServiceError("The dispatch status can't go backwards. Add a remark instead.", field="status")

    values = {k: data[k] for k in DISPATCH_FIELDS if k in data}
    for k, v in list(values.items()):
        if isinstance(v, str):
            values[k] = v.strip() or None
    if "transporter_vendor_id" in data:
        vid = data.get("transporter_vendor_id")
        if vid:
            v = db.get(Vendor, vid)
            if v is None or not v.is_active:
                raise ServiceError("Choose an active transporter.", field="transporter_vendor_id")
            o.transporter_vendor_id = v.id
            values.setdefault("transporter", v.name)
        else:
            o.transporter_vendor_id = None
    merged = {k: values.get(k, getattr(o, k)) for k in DISPATCH_FIELDS}

    idx = order.index(status)
    if idx >= order.index("dispatched"):
        for f, label in (("transporter", "transporter / courier name"), ("lr_number", "LR / tracking number"),
                         ("dispatch_packages", "number of packages"), ("dispatch_quantity", "dispatch quantity"),
                         ("delivery_address", "delivery address")):
            if merged[f] in (None, ""):
                raise ServiceError(f"Enter the {label} to mark it dispatched.", field=f)
        from app.services.order_parts import parts as _parts

        packed = None if o.packed_quantity is None else o.packed_quantity + sum(  # v2.108: + its parts
            (p.packed_quantity or 0) for p in _parts(db, o) if p.stage != "cancelled")
        if merged["dispatch_quantity"] is not None and packed is not None and merged["dispatch_quantity"] > packed:
            raise ServiceError("Dispatch quantity can't be more than the packed quantity.", field="dispatch_quantity")
        if merged["dispatch_date"] is None:
            values["dispatch_date"] = merged["dispatch_date"] = _today()
    if status == "delivered":
        if merged["delivered_on"] is None:
            values["delivered_on"] = merged["delivered_on"] = _today()
        if not merged["received_by"]:
            raise ServiceError("Enter who received the material.", field="received_by")
        if merged["delivered_on"] and merged["dispatch_date"] and merged["delivered_on"] < merged["dispatch_date"]:
            raise ServiceError("Delivery date can't be before the dispatch date.", field="delivered_on")

    changes = []
    if status != current:
        changes.append({"field": "dispatch_status", "label": "Dispatch status",
                        "old": DISPATCH_STATUSES[current], "new": DISPATCH_STATUSES[status]})
    for k, new in values.items():
        old = getattr(o, k)
        if old != new:
            changes.append({"field": k, "label": DISPATCH_FIELDS[k], "old": _fmt(old), "new": _fmt(new)})
            setattr(o, k, new)
    if not changes:
        if freight_changed:
            return o
        raise ServiceError("Nothing was changed.")

    now = utcnow()
    before = (o.stage, o.stage_status)
    o.dispatch_status, o.dispatch_by_id = status, user.id
    became_dispatched = status in ("dispatched", "in_transit", "delivered") and o.dispatched_at is None
    if became_dispatched:
        o.dispatched_at = now
    if status == "delivered":
        o.delivered_at = o.completed_at = now
        o.stage, o.stage_status = "completed", "completed"
    else:
        o.stage_status = {"ready": "ready_for_dispatch", "dispatched": "dispatched", "in_transit": "in_transit"}[status]
    base._event(db, o, user, "order.dispatch_update", changes=changes, ip=ip,
                frm=before if before != (o.stage, o.stage_status) else None,
                details={"status": DISPATCH_STATUSES[status]})
    from app.services.order_parts import follow_main

    follow_main(db, user, o, ip=ip)  # v2.108: its parts are dispatched / completed with it

    people = [o.salesperson_id] + [u.id for u in base.people_with_role(db, "management")]
    if became_dispatched:
        base._notify(db, people, type="order.dispatched",
                     title=f"Dispatched — {o.order_code}: {o.customer_name}",
                     body=f"{o.transporter} · LR {o.lr_number} · {o.dispatch_packages} packages", order=o, actor=user)
    if status == "delivered":
        base._notify(db, people, type="order.delivered",
                     title=f"Delivered — {o.order_code} completed",
                     body=f"Received by {o.received_by} on {_fmt(o.delivered_on)}", order=o, actor=user)
    return o
