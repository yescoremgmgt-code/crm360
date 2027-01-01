"""Sales Order to Dispatch: Phase O1 (order entry and management review).

Every stage move is guarded here, on the server: a person can only do what their work
roles allow, whatever the screen shows. Every action writes an append-only timeline
entry with who, when, remarks and old/new values.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy import and_, event, func, inspect, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import OrderEvent, OrderFile, OrderItem, SalesOrder, User, Vendor
from app.models.enums import UserRole
from app.services import order_items
from app.services.attachments import store_validated_upload
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import notify

# ----------------------------------------------------------------------------- vocabulary

WORK_ROLES: dict[str, str] = {
    "salesperson": "Salesperson",
    "management": "Management approver",
    "design_escalation": "Design escalation approver",
    "designer": "Designer",
    # v2.52: reassigns design jobs, marks designers present, inactive orders, attendance record
    "designer_incharge": "Designer In-charge",
    "plate_designer": "Plate designer (Plates board, plate proofs)",  # v2.97
    "plate": "Plate processing",
    "printing": "Printing",
    "paper": "Paper arrangement",
    "lamination": "Lamination",
    "creasing_diecut": "Creasing & die cutting",
    "pocklet_clipping": "Pocklet & clipping",
    "packaging_incharge": "Packaging In-charge",
    "dispatch": "Dispatch",
    "accounts": "Accounts (verifies payment proofs)",
    "bank_statements": "Uploads bank statements",
    # not Sales Orders: fills the daily lead report (v2.5)
    "lead_reporter": "Daily lead report",
    # not Sales Orders: video editing jobs (v2.31)
    "video_editor": "Video Editor",
    # not Sales Orders: graphic design jobs for marketing clients (v2.46)
    "graphic_designer": "Digital Designer",  # v2.52: renamed from "Graphic Designer"
    # not Sales Orders: sees the order Analytics page (v2.83, Boss 21 Dec 2026: Lalan Sir)
    "analytics": "Sees order Analytics",
    # not Sales Orders: lead reports (v2.106)
    "ad_sets_manager": "Creates and edits ad sets",
    "lead_quality": "Daily lead quality report",
}

VENDOR_SERVICES: dict[str, str] = {
    "plate": "Plate",
    "printing": "Printing",
    "paper": "Paper supply",
    "lamination": "Lamination",
    "creasing": "Creasing",
    "die_cutting": "Die cutting",
    "pocklet_clipping": "Pocklet & clipping",
    "transport": "Transport / courier",
    "other": "Other",
}

STAGES: dict[str, str] = {
    "sales": "Sales Submission",
    "management": "Management Review",
    "design": "Design Assignment & Call",
    "designing": "Designing",
    "sales_review": "Sales Review",
    "plate": "Plate",
    "production": "Production",
    "packaging": "Packaging",
    "dispatch": "Dispatch",
    "billing": "Digital Marketing · Billing",  # v2.54: Digital Marketing orders (no printing stages)
    "completed": "Order Completed",
    "cancelled": "Cancelled",
}

# v2.34.2: the advance stays compulsory. Payments can now be deleted to fix mistakes; if an order's advance was
# deleted after it had moved on, it can't move forward again until an advance is added. (Only orders that had a
# payment deleted are checked here, so older orders are never stopped by this.)
@event.listens_for(Session, "before_flush")
def _advance_still_needed(session: Session, _ctx, _instances) -> None:
    order = list(STAGES)
    for obj in list(session.dirty):
        if not isinstance(obj, SalesOrder) or obj.is_old or obj.pay_later:
            continue
        h = inspect(obj).attrs.stage.history
        if not (h.added and h.deleted):
            continue
        old, new = h.deleted[0], h.added[0]
        if new == "cancelled" or old in ("sales", None) or old not in order or new not in order:
            continue
        if order.index(new) <= order.index(old):
            continue
        with session.no_autoflush:
            had_delete = session.scalar(select(func.count(OrderEvent.id)).where(
                OrderEvent.order_id == obj.id, OrderEvent.action == "order.payment_deleted"))
            if not had_delete:
                continue
            from app.services import order_payments as pay

            if not pay.satisfied(pay.payments(session, obj), obj, "advance", verified_only=False):
                raise ServiceError("The advance payment is missing (it was deleted). Add the advance before moving "
                                   "this order forward.")


# v2.23/v2.24: the designer's job is done once the customer approved (sales review) or the order moved on
# v2.27 before printing; v2.49 (Boss, 8 Dec 2026): any stage after submission, with a proper reason
MODIFY_STAGES = ("management", "design", "designing", "sales_review", "plate", "production", "packaging", "dispatch",
                 "completed", "billing")  # v2.54: Digital Marketing orders
MODIFY_REASON_MIN = 10

DESIGN_DONE_STAGES = ("sales_review", "plate", "production", "packaging", "dispatch", "completed")

STATUSES: dict[str, str] = {
    "draft": "Draft",
    "returned": "Returned to Sales – Correction Required",
    "pending": "Pending Management Approval",
    "modified": "Modified by Management – Pending Approval",
    "designer_assigned": "Approved – Designer Assigned · Call Pending",
    "awaiting_payment": "Waiting for Advance Proof",  # v2.29; v2.58: verification no longer holds it
    "awaiting_designer": "Waiting for a Designer",  # v2.29
    "awaiting_bill": "Digital Marketing – Bill / Payment Pending",  # v2.54
    "awaiting_approval": "Awaiting Lallan Sir's approval for plate",  # v2.66
    "final_copy_needed": "Final copy needed from the designer",  # v2.76
    "final_copy_review": "Final copy — waiting for Lallan Sir's approval",  # v2.76
    "ready_to_send": "Ready to send plate",  # v2.76
    "called": "Called – Connected",
    "not_connected": "Called – Not Connected",
    "callback_required": "Customer Callback Required",
    "matter_received": "Matter Received",
    "template_selected": "Design / Template Selected",
    "sent_for_approval": "Sent for Customer Approval",
    "revision_required": "Customer Rejected – Revising",
    "blocked": "Blocked – Needs Lallan Sir's Permission",
    "pending_review": "Customer Approved – Pending Sales Review",
    "in_process": "Plate in Process",
    "in_progress": "In Production",
    # Phase O4 — packaging and dispatch
    "packing": "Packaging In Progress",
    "quantity_verification": "Quantity Verification",
    "bill_matching": "Packaging – Final Check",
    "awaiting_dispatch_approval": "Packaging Completed – Pending Dispatch Approval",
    "correction_required": "Rejected – Correction Required",
    "ready_for_dispatch": "Ready for Dispatch",
    "with_main_order": "Packed — goes with the main order",  # v2.108
    "dispatched": "Dispatched",
    "in_transit": "In Transit",
    "completed": "Order Completed",
    "cancelled": "Cancelled",
}
# "pending" means different things per stage (one dict key can only hold one label).
STAGE_PENDING = {"management": "Pending Management Approval", "plate": "Pending", "packaging": "Pending Packaging"}


def status_label(stage: str, status: str) -> str:
    if status == "pending":
        return STAGE_PENDING.get(stage, "Pending")
    return STATUSES.get(status, status)

ACTION_LABELS: dict[str, str] = {
    "order.payment_added": "Payment proof added",
    "order.payment_verified": "Payment verified",
    "order.payment_no_proof": "⚠ Payment passed without proof",  # v2.27
    "order.auto_assigned": "Designer assigned automatically",  # v2.29
    "order.salesperson_changed": "Salesperson changed",  # v2.22
    "order.payment_rejected": "Payment proof rejected",
    "order.payment_bank_matched": "Payment confirmed by the bank statement",
    "order.payment_not_in_bank": "Payment not found in the bank statement",
    "order.payment_edited": "Payment entry changed",
    "order.payment_corrected": "Checked payment corrected",
    "order.payment_deleted": "Payment deleted",
    "order.assign_date_changed": "Designer assignment date changed",
    "order.version_files_added": "Files added to a design proof",
    "order.pay_later_on": "Made a credit order (payment later)",
    "order.plate_approved": "Approved for plate",  # v2.66
    "order.final_copy_uploaded": "Final copy uploaded for approval",  # v2.76
    "order.final_copy_sent_back": "Final copy sent back to the designer",  # v2.76
    "order.plate_emailed": "Plate files e-mailed to the printer",  # v2.76
    "order.plate_resend": "Plate e-mail failed — back to Ready to send plate",  # v2.107
    "order.part_created": "Approved products went on as a part of the order",  # v2.108
    "order.part_sent": "Approved products sent on to sales review (as a part)",
    "order.part_packed": "Packed — waits with the main order for dispatch",
    "order.part_followed": "Moved with the main order",
    "order.plate_split": "Split into one plate card per product",  # v2.108.1
    "order.no_plate": "No plate — direct print (moved to the No plates board)",  # v2.109
    "order.needs_plate": "Back to Plates (plate needed)",
    "order.print_grouped": "Grouped as one print job",
    "order.print_ungrouped": "Removed from the print group",
    "order.plates_corrected": "Number of plates corrected",  # v2.112
    "order.second_payment_waived": "Allowed to go ahead without a 2nd payment proof",  # v2.113
    "order.payments_linked": "Linked with the client's other orders — payments checked together",  # v2.115
    "order.payments_unlinked": "Unlinked from the client's other orders",  # v2.115
    "order.client_change": "Client asked for a change after approving the design — back to design",
    "order.plate_sent_back": "Sent back to sales review before plate",  # v2.66
    "order.pay_later_off": "Credit order switched off",
    "order.stage_set": "Stage set directly",  # v2.43
    "order.inactive": "Marked inactive",  # v2.51
    "order.reactivated": "Active again",
    "order.client_responded": "Client responded",
    "order.stage_moved_back": "Stage moved back",
    "order.completed": "Order completed",  # v2.54: Digital Marketing — billed and fully paid
    "order.created": "Order created",
    "order.edited": "Order edited",
    "order.submitted": "Submitted for management review",
    "order.resubmitted": "Corrected and resubmitted",
    "order.modified": "Order modified",
    "order.modify_requested": "Salesperson asked to modify",  # v2.45
    "order.modify_approved": "Modification allowed",
    "order.modify_rejected": "Modification request rejected",
    "order.rejected": "Rejected by management",
    "order.approved": "Approved – designer assigned",
    "order.cancelled": "Order cancelled",
    "order.file_added": "File added",
    "order.file_removed": "File removed",
    "order.call_logged": "Customer call logged",
    "order.call_reminder": "Call reminder sent",
    "order.call_missed": "30-minute call deadline missed",
    "order.design_status": "Design status updated",
    "order.version_sent": "Design sent for customer approval",
    "order.customer_approved": "Customer approved the design",
    "order.customer_rejected": "Customer rejected the design",
    "order.permission_requested": "Permission requested for another version",
    "order.permission_granted": "Permission granted for another version",
    "order.permission_denied": "Permission denied",
    "order.sales_approved": "Salesperson approved – sent for plate",
    "order.sales_returned": "Salesperson sent back to designer",
    "order.designer_changed": "Designer changed",
    "order.plate": "Plate updated",
    "order.process": "Production updated",
    "order.production_done": "Production finished – ready for packaging",
    "order.packaging": "Packaging updated",
    "order.dispatch_approved": "Approved for dispatch",
    "order.dispatch_rejected": "Dispatch readiness rejected – correction required",
    "order.dispatch_update": "Dispatch updated",
    "order.stage_delayed": "Stage target time crossed",
}

# File cover options, in the order they are shown.
FILE_OPTIONS: dict[str, str] = {
    "left_pocket": "Left pocket",
    "right_pocket": "Right pocket",
    "clip": "Clip",
    "spine": "Spine",
    "left_attach_pocket": "Left attach pocket",
    "right_attach_pocket": "Right attach pocket",
}

# v2.85 (Boss, 21 Dec 2026): left + right is written as one "Both" option
BOTH_POCKETS = (("left_pocket", "right_pocket", "Both pocket"),
                ("left_attach_pocket", "right_attach_pocket", "Both attach pocket"))
DELIVERY_CHARGES: dict[str, str] = {"50_off": "50% OFF", "100_off": "100% OFF", "client_side": "Client side"}


def file_option_labels(keys) -> list[str]:
    ks = list(keys or [])
    both = [b for b in BOTH_POCKETS if b[0] in ks and b[1] in ks]
    skip = {k for b in both for k in b[:2]}
    out = []
    for k, label in FILE_OPTIONS.items():
        if k not in ks:
            continue
        b = next((b for b in both if b[0] == k), None)
        if b:
            out.append(b[2])
        elif k not in skip:
            out.append(label)
    out += [k for k in ks if k not in FILE_OPTIONS]
    return out


FILE_CATEGORIES = {"order", "customer_matter", "design_proof", "bill", "challan", "dispatch", "other",
                   "final_copy"}  # v2.76: the final copy images Lallan Sir approves before the plate

# Fields shown in "what changed" (old → new), in form order.
FIELD_LABELS: dict[str, str] = {
    "priority": "Priority",
    "customer_name": "Customer name",
    "customer_company": "Company / clinic",
    "customer_phone": "Phone",
    "customer_alt_phone": "Alternate phone",
    "customer_email": "Email",
    "billing_address": "Billing address",
    "shipping_address": "Shipping address",
    "city": "City",
    "state": "State",
    "pincode": "PIN code",
    "gstin": "GSTIN",
    "product": "Product",
    "product_details": "Product details",
    "finished_size": "Finished size",
    "quantity": "Quantity",
    "unit": "Unit",
    "paper_type": "Paper type",
    "gsm": "GSM",
    "paper_size": "Paper size",
    "printing_colours": "Printing colours",
    "printing_sides": "Printing sides",
    "lamination": "Lamination",
    "finishing": "Finishing",
    "file_options": "File cover options",
    "design_type": "Design type",
    "design_requirements": "Design requirements",
    "reference_order_code": "Reference order",
    "delivery_date": "Delivery date",
    "delivery_mode": "Delivery mode",
    "delivery_charges": "Delivery charges",
    "delivery_instructions": "Delivery instructions",
    "special_instructions": "Special instructions",
    "rate": "Rate (₹)",
    "tax_mode": "GST",
    "taxable_total": "Amount before GST (₹)",
    "gst_total": "GST (₹)",
    "amount_total": "Order amount (₹)",
    "advance": "Advance received (₹)",
}

REQUIRED_ON_SUBMIT = {
    "customer_name": "Customer name",
    "customer_phone": "Customer phone",
    "product": "Product",
    "quantity": "Quantity",
    "tax_mode": "GST — inclusive or exclusive of tax",  # v2.14 (delivery date no longer asked)
}

CALL_WINDOW = timedelta(minutes=30)


def call_deadline(start: datetime, window: timedelta = CALL_WINDOW) -> datetime:
    """v2.72 (Boss, 17 Dec 2026): the call timer runs only in office hours (10 AM - 7 PM India time).
    An order given at 6:50 PM is due at 10:20 AM next day; one given at 8 AM is due at 10:30 AM."""
    from zoneinfo import ZoneInfo

    ist = ZoneInfo("Asia/Kolkata")
    t = start.astimezone(ist)
    left = window
    for _ in range(30):
        open_ = t.replace(hour=10, minute=0, second=0, microsecond=0)
        close = t.replace(hour=19, minute=0, second=0, microsecond=0)
        if t < open_:
            t = open_
        if t >= close:
            t = (t + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
            continue
        if t + left <= close:
            return (t + left).astimezone(start.tzinfo or ist)
        left -= close - t
        t = (t + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    return start + window


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------------------- roles

def is_admin(user: User) -> bool:
    return user.role == UserRole.ADMIN.value


def has_role(user: User, role: str) -> bool:
    """The Boss can act in every role (logged as himself)."""
    return is_admin(user) or role in (user.work_roles or [])


def clean_roles(roles: list[str] | None) -> list[str]:
    roles = list(dict.fromkeys(r for r in (roles or []) if r))
    unknown = [r for r in roles if r not in WORK_ROLES]
    if unknown:
        raise ServiceError(f"Unknown work role(s): {', '.join(unknown)}", field="work_roles")
    return roles


def is_design_incharge(user: User) -> bool:
    """v2.52: the Designer In-charge (the Boss counts too)."""
    return has_role(user, "designer_incharge")


def manages_designers(user: User) -> bool:
    """v2.52: the Boss, management (Satish, Lalan) and the Designer In-charge."""
    return has_role(user, "management") or has_role(user, "designer_incharge")


def people_with_role(db: Session, role: str) -> list[User]:
    return list(
        db.scalars(
            select(User)
            .where(
                User.is_active.is_(True),
                User.deleted_at.is_(None),
                User.work_roles.any(role),
            )
            .order_by(User.full_name)
        )
    )


def sees_all(user: User) -> bool:
    return (is_admin(user) or has_role(user, "management") or has_role(user, "design_escalation")
            or has_role(user, "accounts"))  # v2.9: accounts sees all orders (read-only) to check payments


def can_view(user: User, o: SalesOrder) -> bool:
    if sees_all(user):
        return True
    if o.salesperson_id == user.id or o.created_by_id == user.id:
        return True
    if o.designer_id == user.id:
        return True
    # v2.97: plate designers open every plate-stage order (they see every Plates board) and their own after it
    if o.plate_designer_id == user.id or (has_role(user, "plate_designer") and o.stage == "plate"):
        return True
    # v2.52.2: the Designer In-charge opens every design job and orders waiting for a designer (same as the list)
    if has_role(user, "designer_incharge") and (
            o.stage in ("design", "designing", "sales_review", "plate")  # v2.66: + plate (sends the plate)
            or (o.stage == "management" and o.stage_status == "awaiting_designer")):
        return True
    from app.services.order_fulfilment import fulfilment_can_view
    from app.services.order_production import production_can_view

    return production_can_view(user, o) or fulfilment_can_view(user, o)


def sp_modify_approved(user: User, o: SalesOrder) -> bool:
    """v2.45: the salesperson has an approval to modify this order, good for one save on the approved day."""
    from app.services.tasks import today

    return (o.salesperson_id == user.id and o.sp_modify_state == "approved" and o.stage in MODIFY_STAGES
            and o.sp_modify_until is not None and o.sp_modify_until >= today())


def sp_modify_free(user: User, o: SalesOrder) -> bool:
    """v2.73 (Boss, 17 Dec 2026): the salesperson's FIRST modification of a submitted order needs no approval;
    from the second one on, a modify request must be approved."""
    return (o.salesperson_id == user.id and o.stage in MODIFY_STAGES and not o.sp_free_modify_used
            and o.stage != "sales")


def sp_modify_allowed(user: User, o: SalesOrder) -> bool:
    return sp_modify_approved(user, o) or sp_modify_free(user, o)


def permissions(user: User, o: SalesOrder) -> dict[str, bool]:
    owner = o.salesperson_id == user.id or is_admin(user)
    in_sales = o.stage == "sales" and o.stage_status in ("draft", "returned")
    in_review = o.stage == "management"
    mgmt = has_role(user, "management")
    open_ = o.stage not in ("completed", "cancelled")
    from app.services import order_design as d
    from app.services import order_fulfilment as ful
    from app.services import order_production as prod

    production_upload = prod.is_production_member(user) and o.stage in ("plate", "production")
    fulfilment_upload = (ful.is_packaging(user) and o.stage in ("packaging", "dispatch")) or (
        ful.is_dispatch(user) and o.stage == "dispatch")
    out = {
        **d.design_permissions(user, o),
        **prod.production_permissions(user, o),
        **ful.fulfilment_permissions(user, o),
        "edit": owner and in_sales,
        "submit": owner and in_sales,
        # v2.27: the Boss, Satish and Lallan can modify an order at any stage before production
        # v2.45: the salesperson too, once one of them has approved their request (one save, that day)
        # v2.97 (Boss, 28 Dec 2026): during Sales review the salesperson edits freely (no approval)
        "modify": (mgmt and o.stage in MODIFY_STAGES) or sp_modify_allowed(user, o)
        or (o.salesperson_id == user.id and o.stage == "sales_review"),
        "request_modify": (o.salesperson_id == user.id and not mgmt and o.stage in MODIFY_STAGES
                           and o.sp_modify_state != "pending" and not sp_modify_allowed(user, o)),
        "decide_modify": mgmt and o.sp_modify_state == "pending",
        "modify_by_request": sp_modify_approved(user, o) and not mgmt,
        "modify_free": sp_modify_free(user, o) and not sp_modify_approved(user, o) and not mgmt
        and o.stage != "sales_review",  # v2.73
        "modify_review": o.salesperson_id == user.id and o.stage == "sales_review" and not mgmt,  # v2.97
        "reject": mgmt and in_review,
        # v2.52: the Designer In-charge can give an order waiting for a designer to one
        "approve": (mgmt and in_review) or (is_design_incharge(user) and in_review
                                            and o.stage_status == "awaiting_designer"),
        "cancel": (mgmt or is_admin(user)) and open_,
        "upload": open_ and (owner or mgmt or o.designer_id == user.id or o.plate_designer_id == user.id
                             or production_upload or fulfilment_upload),
        # v2.7: design files are view-only for everyone except the people who work on them.
        "download_design": is_admin(user) or o.designer_id == user.id or prod.is_production_member(user)
        or has_role(user, "plate") or (is_design_incharge(user) and o.stage == "plate")
        or (has_role(user, "plate_designer") and o.stage == "plate"),  # v2.97
        # v2.14: shown from submission on; the bill itself needs full payment (checked when it is made)
        "make_bill": (owner or mgmt or is_admin(user)) and o.stage not in ("sales", "cancelled"),
        # v2.13: customer-copy PDF (has prices): salesperson, Boss, management, accounts
        "pdf": is_admin(user) or has_role(user, "management") or has_role(user, "accounts") or o.salesperson_id == user.id,
        # v2.22: the Boss and management (Satish, Lallan) can move an order to another salesperson at any stage
        "change_salesperson": (is_admin(user) or has_role(user, "management")) and o.stage != "cancelled",
        # v2.34.4: back-date when the designer was assigned (old jobs entered later)
        "set_assign_date": (is_admin(user) or mgmt) and o.designer_id is not None and o.stage != "cancelled",
        "set_pay_later": (is_admin(user) or mgmt) and o.stage != "cancelled",  # v2.37
        # v2.43: the Boss alone can put an order straight onto its real current stage (forward only)
        # v2.45.1: Satish and Lalan too (management)
        "set_stage": (has_role(user, "management") and o.stage != "cancelled"
                      and o.order_type != "digital"),  # v2.51: completed can go back; v2.54: printing only
        # v2.54: the Boss, Satish and Lalan bill at any payment stage; Repeat Order; client ledger
        # v2.58: salespeople wait for the verified final payment; v2.69: the Boss, Satish and Lalan bill any time
        "bill_any_time": is_admin(user) or mgmt,
        "repeat": (has_role(user, "salesperson") or mgmt or is_admin(user))
                  and (o.order_type != "digital" or mgmt or is_admin(user)),
        "ledger": is_admin(user) or mgmt or has_role(user, "accounts"),
    }
    if o.parent_id is not None:  # v2.108: a part — changes, cancelling, bill and money are done on the main order
        for k in ("edit", "submit", "modify", "request_modify", "decide_modify", "modify_by_request", "modify_free",
                  "modify_review", "cancel", "make_bill", "change_salesperson", "set_assign_date", "set_pay_later",
                  "repeat", "send_to_review"):
            out[k] = False
    return out


def order_start(o: SalesOrder) -> datetime:
    """Start of the order's own date in India: an old order's bill / sales order date, else the day it was made."""
    from zoneinfo import ZoneInfo

    from app.services.order_analytics import local_date

    d = o.old_order_date or local_date(o.created_at)
    return datetime.combine(d, datetime.min.time(), tzinfo=ZoneInfo("Asia/Kolkata"))


def check_assigned_at(o: SalesOrder, when: datetime | None) -> datetime | None:
    """v2.34.4: a designer assignment time picked by management may go back to the order date, never the future."""
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when > utcnow() + timedelta(minutes=2):
        raise ServiceError("The assignment date can't be in the future.", field="assigned_at")
    start = order_start(o)
    if when < start:
        raise ServiceError(f"The assignment date can't be before the order date ({start.strftime('%d %b %Y')}).",
                           field="assigned_at")
    return when


def _backdated_timer(o: SalesOrder, when: datetime) -> None:
    """A back-dated assignment doesn't start the 30-minute call timer (it would already be missed)."""
    if when < utcnow() - CALL_WINDOW:
        o.call_due_at, o.call_reminder_sent_at, o.call_missed_at = None, None, None


def set_assigned_date(db: Session, user: User, o: SalesOrder, when: datetime, reason: str | None, *,
                      ip: str | None) -> SalesOrder:
    if not permissions(user, o)["set_assign_date"]:
        raise ForbiddenError("Only the Boss and management can change when the designer was assigned.")
    when = check_assigned_at(o, when)
    old = o.designer_assigned_at
    o.designer_assigned_at = when
    if o.first_call_at is None:
        _backdated_timer(o, when)
    from zoneinfo import ZoneInfo

    ist = ZoneInfo("Asia/Kolkata")

    def fmt(d: datetime | None) -> str:
        return d.astimezone(ist).strftime("%d %b %Y, %I:%M %p") if d else "—"

    _event(db, o, user, "order.assign_date_changed", remarks=(reason or "").strip() or None, ip=ip,
           changes=[{"field": "designer_assigned_at", "label": "Designer assigned on", "old": fmt(old), "new": fmt(when)}])
    return o


# ----------------------------------------------------------------------------- helpers

def _link(order_id: int, admin: bool) -> str:
    return f"/admin/orders/{order_id}" if admin else f"/employee/orders/{order_id}"


def _notify(db: Session, users: list[User] | list[int], *, type: str, title: str, body: str | None,
            order: SalesOrder, actor: User) -> None:
    """Notify people, sending the Boss to the admin page and everyone else to the employee page."""
    ids = {u if isinstance(u, int) else u.id for u in users}
    if not ids:
        return
    rows = db.execute(select(User.id, User.role).where(User.id.in_(ids), User.is_active.is_(True))).all()
    admins = [i for i, r in rows if r == UserRole.ADMIN.value]
    staff = [i for i, r in rows if r != UserRole.ADMIN.value]
    tag = f"{type}:order:{order.id}"
    actor_id = actor.id or None  # 0 = automatic (System)
    if admins:
        notify(db, admins, type=type, title=title, body=body, actor_id=actor_id, link=_link(order.id, True), tag=tag)
    if staff:
        notify(db, staff, type=type, title=title, body=body, actor_id=actor_id, link=_link(order.id, False), tag=tag)


def _event(db: Session, o: SalesOrder, actor: User, action: str, *, remarks: str | None = None,
           frm: tuple[str, str] | None = None, changes: list[dict] | None = None,
           details: dict | None = None, ip: str | None = None) -> None:
    db.add(
        OrderEvent(
            order_id=o.id,
            actor_id=actor.id or None,  # 0 = automatic (System)
            action=action,
            from_stage=frm[0] if frm else None,
            from_status=frm[1] if frm else None,
            to_stage=o.stage if frm else None,
            to_status=o.stage_status if frm else None,
            remarks=remarks,
            changes=changes or [],
            details=details or {},
            ip_address=ip,
        )
    )
    # v2.51: a proof upload or a payment makes an inactive order active again; leaving design clears "inactive"
    if getattr(o, "inactive_at", None) is not None:
        from app.services import order_inactive

        if o.stage not in order_inactive.STAGES:
            order_inactive.clear_if_left_design(o)
        else:
            order_inactive.on_event(db, o, actor, action)


def _fmt(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if isinstance(v, list):
        return ", ".join(file_option_labels(v)) or "None"
    if isinstance(v, date):
        return v.strftime("%d %b %Y")
    if isinstance(v, str) and v in DELIVERY_CHARGES:  # v2.85
        return DELIVERY_CHARGES[v]
    return str(v)


def _apply(o: SalesOrder, values: dict) -> list[dict]:
    """Set fields and return the list of real changes (old → new)."""
    changes = []
    for field, label in FIELD_LABELS.items():
        if field not in values:
            continue
        new = values[field]
        if field == "file_options":
            new = list(new or [])
            unknown = [x for x in new if x not in FILE_OPTIONS]
            if unknown:
                raise ServiceError(f"Unknown file cover option(s): {', '.join(unknown)}", field="file_options")
            new = [k for k in FILE_OPTIONS if k in new]  # fixed order, no duplicates
        if field == "priority" and new is None:
            new = "normal"
        if field == "design_type" and new is None:
            new = "new_design"
        if field == "unit" and new is None:
            new = "pcs"
        old = getattr(o, field)
        if old != new and not (old is not None and new is not None and field in ("rate", "amount_total", "advance", "taxable_total", "gst_total")
                               and Decimal(str(old)) == Decimal(str(new))):
            changes.append({"field": field, "label": label, "old": _fmt(old), "new": _fmt(new)})
            setattr(o, field, new)
    return changes


def _take_items(values: dict, o: SalesOrder | None = None) -> list[dict] | None:
    """Pull the products out of the form values, work out GST (v2.14) and put the summary on the order fields.
    Changing only the tax mode works the existing products out again."""
    raw = values.pop("items", None)
    mode = values["tax_mode"] if "tax_mode" in values else (o.tax_mode if o is not None else None)
    if raw is None:
        if o is None or "tax_mode" not in values or values["tax_mode"] == o.tax_mode or not o.items:
            return None
        raw = [order_items.item_dict(it) for it in o.items]
    items = order_items.clean(raw, FILE_OPTIONS, gst=True)
    order_items.apply_tax(items, mode)
    summary = order_items.order_summary(items)
    # v2.15.1: when every product has a price the order amount is always their total (with GST if chosen);
    # only while a product has no price is the amount typed by the salesperson kept.
    values.update(summary)
    return items


def _apply_with_items(db: Session, o: SalesOrder, values: dict, items: list[dict] | None) -> list[dict]:
    """Apply an edit. A change to the products is recorded as one "Products" change on the timeline."""
    before = order_items.describe(o.items) if o.items else order_items.describe([order_items.from_order(o)])
    changes = _apply(o, values)
    order_items.sync_order(o, items)
    db.flush()
    if items is not None:
        after = order_items.describe(items)
        summary = {"product", "quantity", "unit", "file_options", "rate", "taxable_total", "gst_total",
                   *order_items.SPEC_FIELDS}
        changes = [c for c in changes if c["field"] not in summary]
        if after != before:
            changes.insert(0, {"field": "items", "label": "Products", "old": before, "new": after})
    return changes


def _check_ready(o: SalesOrder) -> None:
    required = {k: v for k, v in REQUIRED_ON_SUBMIT.items()
                if not (o.is_old and k == "customer_phone")}  # old orders: may be missing
    missing = [label for f, label in required.items() if getattr(o, f) in (None, "")]
    if missing:
        raise ServiceError("Fill these before submitting: " + ", ".join(missing))
    from app.services.tasks import today

    if not o.is_old and o.delivery_date and o.delivery_date < today():
        raise ServiceError("Delivery date is in the past.", field="delivery_date")


def _management(db: Session) -> list[User]:
    return people_with_role(db, "management")


# ----------------------------------------------------------------------------- queries

@dataclass
class OrderFilters:
    q: str | None = None
    stage: str | None = None
    status: str | None = None
    salesperson_id: int | None = None
    designer_id: int | None = None
    scope: str | None = None  # "mine" | "review" | "assigned"
    include_closed: bool = True
    old: str | None = None  # "only" | "exclude"
    # v2.12.1: date filter — "order" (submitted; old orders: their original date; drafts: created) or "delivery"
    date_field: str = "order"
    start: date | None = None
    end: date | None = None
    payment_due: bool = False  # v2.37: credit orders not fully paid yet
    hide_inactive: bool = False  # v2.53: leave out orders that are inactive in design (Active tabs)
    order_type: str | None = None  # v2.81: "printing" (regular) | "digital"; None = all


def _visible(stmt, user: User):
    """Limit a query to the orders this person may see."""
    if not sees_all(user):
        from app.services.order_production import PRODUCTION_STAGES, is_production_member

        visible = [
            SalesOrder.salesperson_id == user.id,
            SalesOrder.created_by_id == user.id,
            SalesOrder.designer_id == user.id,
            SalesOrder.plate_designer_id == user.id,  # v2.97
        ]
        if is_production_member(user):
            visible.append(SalesOrder.stage.in_(PRODUCTION_STAGES))
        roles = set(user.work_roles or [])
        if "packaging_incharge" in roles:
            visible.append(SalesOrder.stage.in_(("packaging", "dispatch", "completed")))
        if "designer_incharge" in roles:  # v2.52: every design job, and orders waiting for a designer
            visible.append(SalesOrder.stage.in_(("design", "designing", "sales_review", "plate")))  # v2.66: + plate
            visible.append(and_(SalesOrder.stage == "management", SalesOrder.stage_status == "awaiting_designer"))
        if "plate_designer" in roles:  # v2.97: every plate-stage order
            visible.append(SalesOrder.stage == "plate")
        if "dispatch" in roles:  # only orders the Packaging In-charge approved
            visible.append(and_(SalesOrder.stage.in_(("dispatch", "completed")), SalesOrder.dispatch_approval == "approved"))
        stmt = stmt.where(or_(*visible))
    return stmt


def _base_query(user: User):
    return _visible(
        select(SalesOrder).options(selectinload(SalesOrder.salesperson), selectinload(SalesOrder.designer)),
        user,
    )


def order_day():
    """The order's date in India: an old order's date from its bill / sales order, else the day the order was first
    made (v2.33.1: no longer the submit day, which moved every time the order was sent for approval again)."""
    return func.coalesce(SalesOrder.old_order_date, func.date(func.timezone("Asia/Kolkata", SalesOrder.created_at)))


def list_orders(db: Session, user: User, f: OrderFilters, *, page: int = 1, page_size: int = 25):
    stmt = filtered(user, f)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    page_size = max(1, min(page_size, 100))
    pages = max(1, math.ceil(total / page_size))
    page = max(1, min(page, pages))
    rows = db.scalars(
        stmt.options(selectinload(SalesOrder.salesperson), selectinload(SalesOrder.designer))
        # v2.42.1: newest sale date first (an old order's bill / sales order date, else the day it was made)
        .order_by(order_day().desc(), SalesOrder.created_at.desc(), SalesOrder.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return rows, total, page, page_size


def amount_sum(db: Session, user: User, f: OrderFilters) -> dict:
    """v2.12.1: total order amount of the filtered orders (cancelled ones not counted)."""
    sub = filtered(user, f).where(SalesOrder.stage != "cancelled", SalesOrder.parent_id.is_(None)).subquery()  # v2.108
    amount, missing = db.execute(select(
        func.coalesce(func.sum(sub.c.amount_total), 0),
        func.count().filter(sub.c.amount_total.is_(None)),
    )).one()
    return {"amount_total": amount, "without_amount": missing}


def filtered(user: User, f: OrderFilters):
    stmt = _visible(select(SalesOrder), user)
    if f.q:
        like = f"%{f.q.strip()}%"
        stmt = stmt.where(
            or_(
                SalesOrder.order_code.ilike(like),
                SalesOrder.customer_name.ilike(like),
                SalesOrder.customer_company.ilike(like),
                SalesOrder.customer_phone.ilike(like),
                SalesOrder.product.ilike(like),
                SalesOrder.items.any(OrderItem.product.ilike(like)),
                SalesOrder.city.ilike(like),
                SalesOrder.old_order_no.ilike(like),
            )
        )
    if f.old == "only":
        stmt = stmt.where(SalesOrder.is_old.is_(True))
    elif f.old == "exclude":
        stmt = stmt.where(SalesOrder.is_old.is_(False))
    if f.stage:
        stmt = stmt.where(SalesOrder.stage == f.stage)
    else:  # v2.81 (Boss, 20 Dec 2026): cancelled orders only show when the Cancelled stage is chosen
        stmt = stmt.where(SalesOrder.stage != "cancelled")
    if f.order_type in ("printing", "digital"):
        stmt = stmt.where(SalesOrder.order_type == f.order_type)
    if f.status:
        stmt = stmt.where(SalesOrder.stage_status == f.status)
    if f.salesperson_id:
        stmt = stmt.where(SalesOrder.salesperson_id == f.salesperson_id)
    if f.designer_id:
        stmt = stmt.where(SalesOrder.designer_id == f.designer_id)
    if f.scope == "mine":
        stmt = stmt.where(SalesOrder.salesperson_id == user.id)
    elif f.scope == "review":
        stmt = stmt.where(SalesOrder.stage == "management")
    elif f.scope == "assigned":
        stmt = stmt.where(SalesOrder.designer_id == user.id)
    elif f.scope == "design_done":
        # v2.23: design finished — the order has moved on to plate or later. Designers see their own.
        stmt = stmt.where(SalesOrder.stage.in_(DESIGN_DONE_STAGES))
        if not (is_admin(user) or has_role(user, "management")):
            stmt = stmt.where(SalesOrder.designer_id == user.id)
    elif f.scope == "inactive":  # v2.53: inactive in design — designers see their own (visibility already limits)
        stmt = stmt.where(SalesOrder.inactive_at.is_not(None), SalesOrder.stage.in_(("design", "designing")))
    elif f.scope == "modify_requests":  # v2.48.2: salesperson modify requests waiting for a decision
        stmt = stmt.where(SalesOrder.sp_modify_state == "pending")
    elif f.scope == "queue":
        from app.services.order_production import queue_condition

        stmt = stmt.where(queue_condition(user))
    elif f.scope == "permission":
        from app.models import OrderDesignPermission

        stmt = stmt.where(
            SalesOrder.id.in_(select(OrderDesignPermission.order_id).where(OrderDesignPermission.status == "pending"))
        )
    # v2.108.2 (Boss, 31 Dec 2026): the Sales Orders page shows each order once, as before. Parts (SO-0341-1 …)
    # appear only where someone works on them: "To review" (sales review), the work queue, a designer's jobs.
    # v2.111.1: a search (order no. / customer / product) finds the parts too, so no product gets "lost"
    if not (f.stage == "sales_review" or f.scope in ("queue", "assigned", "permission") or (f.q or "").strip()):
        stmt = stmt.where(SalesOrder.parent_id.is_(None))
    if f.hide_inactive:
        stmt = stmt.where(or_(SalesOrder.inactive_at.is_(None), SalesOrder.stage.notin_(("design", "designing"))))
    if f.payment_due:
        from app.models import OrderPayment

        paid = (select(func.coalesce(func.sum(OrderPayment.amount), 0))
                .where(OrderPayment.order_id == SalesOrder.id, OrderPayment.status != "rejected")
                .correlate(SalesOrder).scalar_subquery())
        stmt = stmt.where(SalesOrder.pay_later.is_(True), SalesOrder.stage != "cancelled", SalesOrder.parent_id.is_(None),
                          or_(SalesOrder.amount_total.is_(None), SalesOrder.amount_total > paid))
    if not f.include_closed and f.scope != "design_done" and not f.payment_due:
        stmt = stmt.where(SalesOrder.stage.notin_(("completed", "cancelled")))
    if f.start or f.end:
        col = SalesOrder.delivery_date if f.date_field == "delivery" else order_day()
        if f.start:
            stmt = stmt.where(col >= f.start)
        if f.end:
            stmt = stmt.where(col <= f.end)
    return stmt


def counts(db: Session, user: User) -> dict:
    """Numbers for the Orders page tabs."""
    from app.models import OrderDesignPermission

    base = _visible(select(SalesOrder.stage, SalesOrder.stage_status, SalesOrder.salesperson_id, SalesOrder.designer_id,
                           SalesOrder.sp_modify_state, SalesOrder.inactive_at, SalesOrder.parent_id), user)
    every = db.execute(base).all()
    rows = [r for r in every if r[6] is None]  # v2.108.2: each order once (parts left out)
    waiting_permission = db.scalar(
        select(func.count()).select_from(
            _visible(
                select(SalesOrder.id).where(
                    SalesOrder.id.in_(select(OrderDesignPermission.order_id).where(OrderDesignPermission.status == "pending"))
                ),
                user,
            ).subquery()
        )
    ) or 0
    from app.services.order_production import queue_condition

    queue = db.scalar(select(func.count()).select_from(_visible(select(SalesOrder.id).where(queue_condition(user)), user).subquery())) or 0
    return {
        "queue": queue,
        "permission": waiting_permission,
        "sales_review": sum(1 for r in every if r[0] == "sales_review" and r[2] == user.id),  # parts to review count
        "assigned": sum(1 for r in every if r[3] == user.id and r[0] in ("design", "designing") and r[5] is None),
        # v2.53: inactive in design (client not responding)
        "inactive": sum(1 for r in rows if r[5] is not None and r[0] in ("design", "designing")),
        "design_done": sum(1 for r in rows if r[0] in DESIGN_DONE_STAGES
                           and (is_admin(user) or has_role(user, "management") or r[3] == user.id)),
        "all": sum(1 for r in rows if r[0] != "cancelled"),  # v2.81: cancelled left out
        "review": sum(1 for r in rows if r[0] == "management"),
        "modify_requests": sum(1 for r in rows if r[4] == "pending"),  # v2.48.2
        "returned": sum(1 for r in rows if r[0] == "sales" and r[1] == "returned" and r[2] == user.id),
        "drafts": sum(1 for r in rows if r[0] == "sales" and r[1] == "draft" and r[2] == user.id),
        "open": sum(1 for r in rows if r[0] not in ("completed", "cancelled")
                    and not (r[5] is not None and r[0] in ("design", "designing"))),  # v2.53: inactive left out
        "payment_due": db.scalar(select(func.count()).select_from(
            filtered(user, OrderFilters(payment_due=True)).subquery())) or 0,  # v2.37
    }


def get_order(db: Session, user: User, order_id: int) -> SalesOrder:
    o = db.get(SalesOrder, order_id)
    if o is None or not can_view(user, o):
        raise NotFoundError("Order not found.")
    return o


def events(db: Session, o: SalesOrder) -> list[OrderEvent]:
    return list(
        db.scalars(
            select(OrderEvent)
            .options(selectinload(OrderEvent.actor))
            .where(OrderEvent.order_id == o.id)
            .order_by(OrderEvent.created_at, OrderEvent.id)
        )
    )


def customer_history(db: Session, user: User, phone: str) -> list[SalesOrder]:
    """Previous orders from the same phone number (helps salespeople fill repeat orders)."""
    digits = "".join(ch for ch in phone if ch.isdigit())[-10:]
    if len(digits) < 7:
        return []
    stmt = _base_query(user).where(func.regexp_replace(SalesOrder.customer_phone, "[^0-9]", "", "g").like(f"%{digits}"))
    return list(db.scalars(stmt.order_by(SalesOrder.created_at.desc()).limit(5)))


# ----------------------------------------------------------------------------- stage 1: sales submission

def change_salesperson(db: Session, user: User, o: SalesOrder, salesperson_id: int, reason: str | None, *,
                       ip: str | None) -> SalesOrder:
    """v2.22: move an order to another salesperson (Boss / management, any stage). Payments stay as they are."""
    if not permissions(user, o)["change_salesperson"]:
        raise ForbiddenError("Only the Boss and management can change the salesperson.")
    new = db.get(User, salesperson_id)
    if new is None or not new.is_active or "salesperson" not in (new.work_roles or []):
        raise ServiceError("Choose an active salesperson.", field="salesperson_id")
    if new.id == o.salesperson_id:
        raise ServiceError("That person is already the salesperson.", field="salesperson_id")
    old = db.get(User, o.salesperson_id)
    o.salesperson_id = new.id
    o.salesperson = new
    from app.services.order_parts import sync_parts

    sync_parts(db, o)  # v2.108: its parts move with it
    reason = (reason or "").strip()[:2000] or None
    _event(db, o, user, "order.salesperson_changed", remarks=reason, ip=ip,
           details={"from": old.full_name if old else None, "to": new.full_name},
           changes=[{"field": "salesperson_id", "label": "Salesperson", "old": old.full_name if old else None,
                     "new": new.full_name}])
    _notify(db, [new.id], type="order.salesperson", title=f"{o.order_code} ({o.customer_name}) is now your order",
            body=f"Moved to you by {user.full_name}" + (f": {reason}" if reason else ""), order=o, actor=user)
    if old and old.id != user.id:
        _notify(db, [old.id], type="order.salesperson", title=f"{o.order_code} was moved to {new.full_name}",
                body=reason or f"Changed by {user.full_name}", order=o, actor=user)
    db.flush()
    return o


def create_order(db: Session, user: User, data, *, ip: str | None) -> SalesOrder:
    if not (has_role(user, "salesperson") or has_role(user, "management")):
        raise ForbiddenError("Only salespeople can create sales orders.")
    sp_id = user.id
    if data.salesperson_id and data.salesperson_id != user.id:
        if not (is_admin(user) or has_role(user, "management")):
            raise ForbiddenError("You can only create orders for yourself.")
        sp = db.get(User, data.salesperson_id)
        if sp is None or not sp.is_active or "salesperson" not in (sp.work_roles or []):
            raise ServiceError("Choose an active salesperson.", field="salesperson_id")
        sp_id = sp.id
    is_old = bool(getattr(data, "is_old", False))
    values = data.model_dump(exclude={"submit", "salesperson_id", "is_old", "old_order_no", "old_order_date",
                                      "order_type", "repeat_of_id", "pay_later", "pay_later_reason"}, exclude_unset=True)
    # v2.54: Digital Marketing orders — only the Boss, Satish and Lalan
    digital = getattr(data, "order_type", None) == "digital"
    if digital:
        if not has_role(user, "management"):
            raise ForbiddenError("Only the Boss, Satish Sir and Lalan Sir can make Digital Marketing orders.")
        if is_old:
            raise ServiceError("Old orders are printing orders only.")
        from app.services import dm_services

        dm_services.prepare(values)
    repeat_of = None
    if getattr(data, "repeat_of_id", None):  # v2.54: a repeat order started from an earlier one
        repeat_of = db.get(SalesOrder, data.repeat_of_id)
        if repeat_of is None or not can_view(user, repeat_of):
            raise ServiceError("The earlier order wasn't found.", field="repeat_of_id")
    items = _take_items(values)
    need_phone = not is_old
    if (not values.get("customer_name") or (need_phone and not values.get("customer_phone"))
            or not values.get("product") or not values.get("quantity")):
        raise ServiceError("Customer name, phone, product and quantity are needed even for a draft."
                           if need_phone else "Customer name, product and quantity are needed.")
    o = SalesOrder(salesperson_id=sp_id, created_by_id=user.id, customer_name="", customer_phone="", product="", quantity=1)
    o.order_type = "digital" if digital else "printing"
    o.repeat_of_id = repeat_of.id if repeat_of else None
    if is_old:
        old_no = (getattr(data, "old_order_no", None) or "").strip() or None
        if old_no and db.scalar(select(SalesOrder.id).where(SalesOrder.old_order_no == old_no)):
            raise ServiceError(f"Old order no. {old_no} has already been entered.", field="old_order_no")
        o.is_old, o.old_order_no, o.old_order_date = True, old_no, getattr(data, "old_order_date", None)
    _apply(o, values)
    db.add(o)
    db.flush()
    db.refresh(o)
    order_items.sync_order(o, items)
    db.flush()
    _event(db, o, user, "order.created", frm=("", ""), ip=ip,
           details={"salesperson_id": sp_id, **({"repeat_of": repeat_of.order_code} if repeat_of else {}),
                    **({"order_type": "Digital Marketing"} if digital else {})})
    if getattr(data, "pay_later", None):  # v2.68: credit order chosen on the form
        from app.services import order_payments as pay

        pay.set_pay_later(db, user, o, True, getattr(data, "pay_later_reason", None), ip=ip)
    if data.submit:
        submit_order(db, user, o, ip=ip)
    return o


def update_order(db: Session, user: User, o: SalesOrder, data, *, ip: str | None) -> SalesOrder:
    perms = permissions(user, o)
    values = data.model_dump(exclude={"remarks", "order_type", "repeat_of_id", "pay_later", "pay_later_reason"},
                             exclude_unset=True)
    want_credit = getattr(data, "pay_later", None)
    if want_credit is not None and bool(want_credit) != bool(o.pay_later):  # v2.68: switched on the edit form
        from app.services import order_payments as pay

        pay.set_pay_later(db, user, o, bool(want_credit), getattr(data, "pay_later_reason", None), ip=ip)
    if o.order_type == "digital":  # v2.54
        from app.services import dm_services

        dm_services.prepare(values)
    items = _take_items(values, o)
    from app.services import order_parts

    order_parts.check_main_items_edit(o, items)  # v2.108
    for req in ("customer_name", "customer_phone", "product", "quantity"):
        if req in values and values[req] in (None, ""):
            raise ServiceError(f"{FIELD_LABELS[req]} can't be empty.", field=req)

    if perms["edit"]:
        changes = _apply_with_items(db, o, values, items)
        if changes:
            _event(db, o, user, "order.edited", changes=changes, remarks=data.remarks, ip=ip)
            _advance_design(db, user, o, ip)
        return o

    if perms["modify"]:
        by_sp = not has_role(user, "management")  # v2.45: the salesperson, with an approved request
        in_review_edit = by_sp and o.stage == "sales_review" and o.salesperson_id == user.id  # v2.97: free, unlimited
        free = by_sp and (in_review_edit or not sp_modify_approved(user, o))  # v2.73: their one change without approval
        remarks = (data.remarks or "").strip()
        if by_sp and not free:
            remarks = f"{o.sp_modify_reason or ''}" + (f" — {remarks}" if remarks else "")
        if len(remarks) < MODIFY_REASON_MIN and not in_review_edit:
            raise ServiceError("Write a proper reason for the modification (at least 10 characters).", field="remarks")
        if in_review_edit and not remarks:
            remarks = "Edited during Sales review"
        before = (o.stage, o.stage_status)
        changes = _apply_with_items(db, o, values, items)
        if not changes:
            raise ServiceError("Nothing was changed.")
        o.was_modified = True
        if o.stage == "management":
            o.stage_status = "modified"  # under review: shows as "Modified"; later stages keep their place
        _event(db, o, user, "order.modified", changes=changes, remarks=remarks, frm=before, ip=ip,
               details=({"by_salesperson": True, "without_approval": free} if by_sp else None))
        order_parts.sync_parts(db, o)  # v2.108: its parts follow the main order's details
        _advance_design(db, user, o, ip)
        what = ", ".join(c["label"] for c in changes[:5]) + (" …" if len(changes) > 5 else "")
        to = [i for i in {o.salesperson_id, o.designer_id} if i and i != user.id]  # v2.27: the designer too
        # v2.49: once printing has started, the people working on the order now are told too
        stage_people = {"production": ("printing", "paper"), "packaging": ("packaging_incharge",),
                        "dispatch": ("dispatch",)}.get(o.stage, ())
        for r in stage_people:
            to += [u.id for u in people_with_role(db, r) if u.id != user.id and u.id not in to]
        from app.services import plate_team

        plate_team.record_edit(o, changes, user)  # v2.97: warn the plate designer
        if o.stage == "plate" and plate_team.owner_id(o):
            to.append(plate_team.owner_id(o))
        if by_sp and in_review_edit:
            pass  # v2.97: Sales review edits don't use the one free modification
        elif by_sp:  # one save per approval; the approvers see what was changed
            o.sp_free_modify_used = True  # v2.73: any later change needs approval
            if not free:
                o.sp_modify_state, o.sp_modify_until = None, None
            to = list({u.id for u in _approvers(db)} | set(to))
            to = [i for i in to if i != user.id]
        if to:
            _notify(
                db, to, type="order.modified",
                title=f"{o.order_code} was modified by {user.full_name}",
                body=f"Changed: {what}. Remark: {remarks}", order=o, actor=user,
            )
        return o

    raise ForbiddenError("This order can't be edited by you at this stage.")


def _advance_design(db: Session, user: User, o: SalesOrder, ip: str | None) -> None:
    """v2.93: after the products change, an order in Designing whose remaining products are all approved moves on."""
    if o.stage == "designing":
        from app.services.order_design import advance_if_all_approved

        advance_if_all_approved(db, user, o, ip=ip,
                                why="All remaining products already have an approved design (after the order was changed).")


def _approvers(db: Session) -> list[User]:
    """The Boss, Satish and Lalan: everyone with the management role, plus the Boss."""
    boss = list(db.scalars(select(User).where(User.is_active.is_(True), User.deleted_at.is_(None),
                                              User.role == UserRole.ADMIN.value)))
    seen = {u.id for u in boss}
    return boss + [u for u in _management(db) if u.id not in seen]


def request_modify(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None) -> SalesOrder:
    """v2.45: the salesperson asks the Boss / Satish / Lalan for permission to modify a submitted order."""
    if not permissions(user, o)["request_modify"]:
        if o.sp_modify_state == "pending":
            raise ServiceError("Your request is already waiting for approval.")
        raise ForbiddenError("You can ask to modify only your own submitted order.")
    reason = " ".join((reason or "").split())
    if len(reason) < MODIFY_REASON_MIN:
        raise ServiceError("Write a proper reason why the order needs to be changed (at least 10 characters).", field="reason")
    o.sp_modify_state, o.sp_modify_reason = "pending", reason[:1000]
    o.sp_modify_by_id, o.sp_modify_at = user.id, utcnow()
    o.sp_modify_decided_by_id = o.sp_modify_decided_at = o.sp_modify_until = None
    _event(db, o, user, "order.modify_requested", remarks=reason[:1000], ip=ip)
    to = [u.id for u in _approvers(db) if u.id != user.id]
    if to:
        _notify(db, to, type="order.modify_requested", title=f"{user.full_name} wants to modify {o.order_code}",
                body=f"Reason: {reason[:300]}. Approve or reject it on the order.", order=o, actor=user)
    return o


def decide_modify(db: Session, user: User, o: SalesOrder, approve: bool, reply: str | None, *,
                  ip: str | None) -> SalesOrder:
    if not permissions(user, o)["decide_modify"]:
        raise ForbiddenError("There is no request to decide, or you can't decide it.")
    reply = " ".join((reply or "").split())[:500] or None
    o.sp_modify_decided_by_id, o.sp_modify_decided_at = user.id, utcnow()
    if approve:
        from app.services.tasks import today

        o.sp_modify_state, o.sp_modify_until = "approved", today()
        _event(db, o, user, "order.modify_approved", remarks=reply, ip=ip,
               details={"reason": o.sp_modify_reason})
        title, body = (f"You can modify {o.order_code} now",
                       f"{user.full_name} allowed it. One save, today only." + (f" Note: {reply}" if reply else ""))
    else:
        o.sp_modify_state, o.sp_modify_until = None, None
        _event(db, o, user, "order.modify_rejected", remarks=reply, ip=ip, details={"reason": o.sp_modify_reason})
        title, body = (f"Modify request for {o.order_code} rejected",
                       f"{user.full_name} rejected it." + (f" Reply: {reply}" if reply else ""))
    if o.sp_modify_by_id and o.sp_modify_by_id != user.id:
        _notify(db, [o.sp_modify_by_id], type="order.modify_decided", title=title, body=body, order=o, actor=user)
    others = [u.id for u in _approvers(db) if u.id not in (user.id, o.sp_modify_by_id)]
    if others:  # the other approvers know it's been handled
        _notify(db, others, type="order.modify_decided",
                title=f"{o.order_code}: modify request {'approved' if approve else 'rejected'} by {user.full_name}",
                body=f"Reason given: {o.sp_modify_reason or ''}"[:300], order=o, actor=user)
    return o


def submit_order(db: Session, user: User, o: SalesOrder, *, ip: str | None) -> SalesOrder:
    if not permissions(user, o)["submit"]:
        raise ForbiddenError("Only the order's salesperson can submit it, while it is a draft or returned.")
    _check_ready(o)
    from app.services import order_payments as pay

    if o.order_type == "digital":  # v2.54: no approval steps — payments and the bill, then completed
        if o.amount_total is None:
            raise ServiceError("Enter the amount of every service before submitting.", field="items")
        before = (o.stage, o.stage_status)
        o.stage, o.stage_status = "billing", "awaiting_bill"
        o.submitted_at = utcnow()
        o.submit_count += 1
        _event(db, o, user, "order.submitted", frm=before, ip=ip)
        from app.services import dm_services

        dm_services.maybe_complete(db, user, o)
        return o
    pay.require_attached_for_submit(db, o)  # v2.9: advance payment proof first
    before = (o.stage, o.stage_status)
    resubmit = o.stage_status == "returned"
    o.stage, o.stage_status = "management", "pending"
    o.submitted_at = utcnow()
    o.submit_count += 1
    _event(db, o, user, "order.resubmitted" if resubmit else "order.submitted", frm=before, ip=ip)
    if o.is_old:
        return o  # old orders: no "new sales order" alert; management sees them under Needs review → Old orders
    # v2.29: no Management Review — once the advance is verified the order goes to a present designer
    from app.services import designer_assign

    db.flush()
    if designer_assign.route(db, user, o):
        return o
    _notify(
        db, _management(db), type="order.submitted",
        title=f"{'Resubmitted' if resubmit else 'New'} sales order {o.order_code}: {o.customer_name}"
              + (" — waiting for payment check" if o.stage_status == "awaiting_payment" else
                 " — waiting for a designer" if o.stage_status == "awaiting_designer" else ""),
        body=f"{o.product} × {o.quantity} {o.unit} — by {o.salesperson.full_name if o.salesperson else user.full_name}",
        order=o, actor=user,
    )
    return o


# ----------------------------------------------------------------------------- stage 2: management review

def reject_order(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None) -> SalesOrder:
    if not permissions(user, o)["reject"]:
        raise ForbiddenError("Only management can reject an order under review.")
    reason = reason.strip()
    if len(reason) < 5:
        raise ServiceError("A rejection reason is required.", field="reason")
    before = (o.stage, o.stage_status)
    o.stage, o.stage_status = "sales", "returned"
    o.management_rejections += 1
    o.reviewed_by_id, o.reviewed_at, o.review_remarks = user.id, utcnow(), reason
    _event(db, o, user, "order.rejected", remarks=reason, frm=before, ip=ip)
    _notify(
        db, [o.salesperson_id], type="order.rejected",
        title=f"{o.order_code} returned for correction", body=f"Reason: {reason}", order=o, actor=user,
    )
    return o


def approve_order(db: Session, user: User, o: SalesOrder, designer_id: int, remarks: str | None,
                  *, ip: str | None, assigned_at: datetime | None = None) -> SalesOrder:
    if not permissions(user, o)["approve"]:
        raise ForbiddenError("Only management or the Designer In-charge can do this.")
    designer = db.get(User, designer_id)
    if designer is None or not designer.is_active or "designer" not in (designer.work_roles or []):
        raise ServiceError("Assign an active designer to approve this order.", field="designer_id")
    from app.services import order_payments as pay

    pay.require_verified_advance(db, o)  # v2.9: the advance must be verified
    o.reviewed_by_id, o.reviewed_at, o.review_remarks = user.id, utcnow(), (remarks or "").strip() or None
    assign_designer(db, user, o, designer, auto=False, frm=(o.stage, o.stage_status), why=o.review_remarks, ip=ip,
                    assigned_at=check_assigned_at(o, assigned_at))
    return o


def assign_designer(db: Session, actor, o: SalesOrder, designer: User, *, auto: bool, frm: tuple[str, str],
                    why: str | None, ip: str | None = None, assigned_at: datetime | None = None) -> SalesOrder:
    """Hand the order to its designer (manual approval or v2.29 automatic assignment)."""
    now = utcnow()
    o.stage, o.stage_status = "design", "designer_assigned"
    # Old orders: no 30-minute call timer (no reminder, no missed-call alert).
    o.designer_id, o.designer_assigned_at = designer.id, assigned_at or now
    o.call_due_at = None if o.is_old else call_deadline(now)  # v2.72: office-hours timer
    if assigned_at is not None:
        _backdated_timer(o, assigned_at)  # v2.34.4
    _event(
        db, o, actor, "order.auto_assigned" if auto else "order.approved", remarks=why, frm=frm, ip=ip,
        details={"designer_id": designer.id, "designer": designer.full_name, "automatic": auto,
                 "call_due_at": o.call_due_at.isoformat() if o.call_due_at else None, "old_order": o.is_old},
    )
    _notify(
        db, [designer], type="order.designer",
        title=(f"Old order assigned to you — {o.order_code}: {o.customer_name}" if o.is_old
               else f"New design job — {o.order_code}: {o.customer_name}. Call the customer"),
        body=f"{o.product} × {o.quantity}. Phone: {o.customer_phone}", order=o, actor=actor,
    )
    _notify(
        db, [o.salesperson_id], type="order.approved",
        title=f"{o.order_code} went to designer {designer.full_name}", body=why, order=o, actor=actor,
    )
    if auto:
        _notify(db, _management(db), type="order.submitted",
                title=f"New order {o.order_code}: {o.customer_name} → {designer.full_name}",
                body=f"{o.product} × {o.quantity} — by {o.salesperson.full_name if o.salesperson else ''}",
                order=o, actor=actor)
    return o


def cancel_order(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None) -> SalesOrder:
    if not permissions(user, o)["cancel"]:
        raise ForbiddenError("Only management can cancel an order.")
    before = (o.stage, o.stage_status)
    o.stage, o.stage_status = "cancelled", "cancelled"
    o.cancelled_at, o.cancel_reason = utcnow(), reason.strip()
    _event(db, o, user, "order.cancelled", remarks=o.cancel_reason, frm=before, ip=ip)
    from app.services.order_parts import follow_main

    follow_main(db, user, o, ip=ip)  # v2.108: its parts are cancelled with it
    from app.services import paper_stock as ps

    ps.release_order(db, user, o)  # v2.33: its paper goes back into the vendor's stock
    people = [o.salesperson_id] + ([o.designer_id] if o.designer_id else [])
    _notify(db, people, type="order.cancelled", title=f"{o.order_code} was cancelled",
            body=f"Reason: {o.cancel_reason}", order=o, actor=user)
    return o


# ----------------------------------------------------------------------------- files

def order_dir(order_id: int) -> Path:
    return get_settings().storage_dir / "orders" / str(order_id)


def list_files(db: Session, o: SalesOrder) -> list[OrderFile]:
    return list(
        db.scalars(
            select(OrderFile)
            .options(selectinload(OrderFile.uploaded_by))
            .where(OrderFile.order_id == o.id, OrderFile.deleted_at.is_(None))
            .order_by(OrderFile.created_at)
        )
    )


async def add_file(db: Session, user: User, o: SalesOrder, upload: UploadFile, category: str,
                   *, ip: str | None) -> OrderFile:
    if not permissions(user, o)["upload"]:
        raise ForbiddenError("You can't add files to this order.")
    if category not in FILE_CATEGORIES:
        raise ServiceError("Unknown file category.", field="category")
    original, stored, size, sha, ctype = await store_validated_upload(upload, order_dir(o.id))
    f = OrderFile(
        order_id=o.id, category=category, original_filename=original, stored_filename=stored,
        content_type=ctype, size_bytes=size, sha256=sha, uploaded_by_id=user.id,
    )
    f.uploaded_by = user
    db.add(f)
    db.flush()
    _event(db, o, user, "order.file_added", details={"file": original, "category": category}, ip=ip)
    return f


def get_file(db: Session, user: User, file_id: int) -> tuple[OrderFile, Path]:
    f = db.get(OrderFile, file_id)
    if f is None or f.deleted_at is not None:
        raise NotFoundError("File not found.")
    o = db.get(SalesOrder, f.order_id)
    if o is None or not can_view(user, o):
        from app.services.order_parts import can_view_via_parts

        # v2.108: people working on a part open the main order's design files
        if o is None or not (f.category.startswith("design") and can_view_via_parts(db, user, o.id)):
            raise NotFoundError("Order not found.")
    path = order_dir(f.order_id) / f.stored_filename
    if not path.is_file():
        raise NotFoundError("The file is missing from storage.")
    return f, path


def can_delete_file(user: User, f: OrderFile, o: SalesOrder, db: Session | None = None) -> bool:
    if f.category == "payment":
        return False  # payment proofs stay; a wrong one is rejected instead
    if f.category == "final_copy":  # v2.92: until Lallan Sir approves (with a reason, via the Final copy box)
        from app.services.order_production import can_remove_final_copy

        return can_remove_final_copy(user, o, f)
    if o.stage in ("completed", "cancelled") or not (f.uploaded_by_id == user.id or is_admin(user)):
        return False
    if db is not None and f.category == "design_proof":
        from app.services.order_design import can_delete_design_file

        return can_delete_design_file(db, f)
    return True


def delete_file(db: Session, user: User, file_id: int, *, ip: str | None) -> None:
    f = db.get(OrderFile, file_id)
    if f is None or f.deleted_at is not None:
        raise NotFoundError("File not found.")
    o = get_order(db, user, f.order_id)
    if f.category == "final_copy":  # v2.92: needs a reason, tells Lallan Sir
        from app.services.order_production import remove_final_copy

        remove_final_copy(db, user, o, f.id, "Removed", ip=ip)
        return
    if not can_delete_file(user, f, o, db):
        raise ForbiddenError(
            "This file can't be removed: only its uploader (or the Boss) can, and sent design versions are kept for the record."
        )
    f.deleted_at, f.deleted_by_id = utcnow(), user.id  # kept on disk for the audit trail
    _event(db, o, user, "order.file_removed", details={"file": f.original_filename}, ip=ip)


# ----------------------------------------------------------------------------- vendors

def can_manage_vendors(user: User) -> bool:
    return is_admin(user) or has_role(user, "management")


def list_vendors(db: Session, *, service: str | None = None, include_inactive: bool = False) -> list[Vendor]:
    stmt = select(Vendor)
    if service:
        stmt = stmt.where(Vendor.services.any(service))
    if not include_inactive:
        stmt = stmt.where(Vendor.is_active.is_(True))
    return list(db.scalars(stmt.order_by(Vendor.name)))


def save_vendor(db: Session, user: User, data, vendor: Vendor | None = None) -> Vendor:
    if not can_manage_vendors(user):
        raise ForbiddenError("Only management can manage vendors.")
    unknown = [s for s in data.services if s not in VENDOR_SERVICES]
    if unknown:
        raise ServiceError(f"Unknown service(s): {', '.join(unknown)}", field="services")
    dup = db.scalar(select(Vendor).where(func.lower(Vendor.name) == data.name.lower()))
    if dup is not None and (vendor is None or dup.id != vendor.id):
        raise ServiceError("A vendor with this name already exists.", field="name")
    v = vendor or Vendor(created_by_id=user.id)
    for k, val in data.model_dump().items():
        setattr(v, k, list(dict.fromkeys(val)) if k == "services" else val)
    if vendor is None:
        db.add(v)
    db.flush()
    return v
