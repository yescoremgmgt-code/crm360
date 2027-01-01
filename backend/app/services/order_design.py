"""Sales orders Phase O2 — blueprint stages 3–5.

Stage 3  Designer calls the customer within 30 minutes of assignment (watched every minute).
Stage 4  Matter received → template selected → version sent → customer approves / rejects.
         Two customer rejections are allowed. After that, sending another version is blocked
         until Lallan Sir (design escalation approver) grants permission — one grant = one
         more version. The rejection counter never resets, whatever files are uploaded.
         The approved version is locked as the production reference.
Stage 5  The salesperson reviews and approves; the order then goes to Lallan Sir for plate.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    OrderCall, OrderDesignPermission, OrderDesignVersion,
    OrderDesignVersionFile, OrderFile, OrderItem, OrderItemDesign, SalesOrder, User,
)
from app.services import orders as base
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

FREE_REJECTIONS = 3  # v2.23: three proofs can be sent before Lallan Sir's permission is needed
REMIND_BEFORE = timedelta(minutes=10)
CALL_OUTCOMES = {
    "connected": "Called – Connected",
    "not_connected": "Called – Not Connected",
    "callback_required": "Customer Callback Required",
}
CHANNELS = {
    "whatsapp": "WhatsApp",
    "email": "Email",
    "in_person": "In person",
    "phone": "Shown on call / other",
}
DESIGN_STEPS = {"matter_received": "Matter Received", "template_selected": "Design / Template Selected"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------------------- permissions

def _is_designer(user: User, o: SalesOrder) -> bool:
    return o.designer_id == user.id or base.is_admin(user)


def _office_hours(dt: datetime) -> bool:
    """v2.23: 10:00 AM to 7:00 PM India time (7:00 PM itself allowed)."""
    from zoneinfo import ZoneInfo

    local = (dt if dt.tzinfo else dt.replace(tzinfo=ZoneInfo("UTC"))).astimezone(ZoneInfo("Asia/Kolkata"))
    minutes = local.hour * 60 + local.minute
    return 10 * 60 <= minutes <= 19 * 60


# ----------------------------------------------------------------------------- v2.28: designs per product

def _client_change_ok(user: User, o: SalesOrder) -> bool:
    from app.services.order_parts import can_client_change

    return can_client_change(user, o)


def items_of(o: SalesOrder) -> list[OrderItem]:
    # v2.108: a main order's products that already went on as a part are no longer worked on here
    return sorted([it for it in (o.items or []) if it.part_order_id is None], key=lambda it: it.position)


def item_label(it: OrderItem) -> str:
    qty = f" × {it.quantity:g}" if isinstance(it.quantity, float) else (f" × {it.quantity}" if it.quantity else "")
    return f"{it.product or 'Product'}{qty}{(' ' + it.unit) if it.unit and it.quantity else ''}"


def _state(db: Session | None, o: SalesOrder, it: OrderItem) -> OrderItemDesign:
    """The product's design state (created when first needed)."""
    if it.design is None:
        it.design = OrderItemDesign(order_id=o.id, item_id=it.id, status="not_started", rejections=0,
                                    extra_granted=0, extra_used=0)
        if db is not None:
            db.add(it.design)
    return it.design


def item_sendable(d: OrderItemDesign | None) -> bool:
    """May a proof be sent for this product? Three customer rejections are free per product; then one grant each."""
    if d is None:
        return True
    if d.status not in ("not_started", "changes"):
        return False
    return (d.rejections or 0) < FREE_REJECTIONS or (d.extra_granted or 0) > (d.extra_used or 0)


def item_blocked(d: OrderItemDesign | None) -> bool:
    return d is not None and d.status == "changes" and not item_sendable(d)


def sends_allowed(o: SalesOrder) -> bool:
    """May any proof be sent now? (some product still needs one and isn't blocked)"""
    its = items_of(o)
    if not its:
        return o.design_rejections < FREE_REJECTIONS or o.extra_attempts_granted > o.extra_attempts_used
    return any(item_sendable(it.design) for it in its)


def _any(o: SalesOrder, test) -> bool:
    return any(test(it.design) for it in items_of(o))


def _refresh(o: SalesOrder) -> None:
    """Order-level design status from the products' states (only while designing)."""
    its = items_of(o)
    if not its:
        return
    ds = [it.design for it in its]
    o.design_rejections = max((d.rejections or 0) if d else 0 for d in ds)
    if o.stage != "designing":
        return
    remaining = [d for d in ds if not (d and d.status == "approved")]
    if any(d and d.status == "pending" for d in ds):
        o.stage_status = "sent_for_approval"
    elif remaining and all(item_blocked(d) for d in remaining):
        o.stage_status = "blocked"
    elif any(d and d.status == "changes" for d in remaining):
        o.stage_status = "revision_required"
    elif o.stage_status not in DESIGN_STEPS:
        o.stage_status = "matter_received"


def advance_if_all_approved(db: Session, user: User | None, o: SalesOrder, *, why: str, ip: str | None = None) -> bool:
    """v2.93 (Boss, 26 Dec 2026): an order whose every remaining product already has an approved design moves on
    to Sales review — e.g. after a not-yet-approved product was deleted from the order (SO-0183)."""
    db.flush()
    db.refresh(o)
    its = items_of(o)
    if o.stage != "designing" or not its:
        return False
    if not all(it.design is not None and it.design.status == "approved" for it in its):
        return False
    before = (o.stage, o.stage_status)
    o.design_approved_at = o.design_approved_at or utcnow()
    o.stage, o.stage_status = "sales_review", "pending_review"
    _refresh(o)
    base._event(db, o, user, "order.customer_approved", remarks=why, frm=before, ip=ip,
                details={"products": ", ".join(item_label(it) for it in its), "automatic": True})
    if o.salesperson_id:
        base._notify(db, [o.salesperson_id], type="order.customer_approved",
                     title=f"All designs approved — {o.order_code}",
                     body="Please review the order and approve it for plate.", order=o, actor=user)
    return True


def items_out(db: Session, o: SalesOrder) -> list[dict]:
    pend = {p.item_id: p.id for p in db.scalars(select(OrderDesignPermission).where(
        OrderDesignPermission.order_id == o.id, OrderDesignPermission.status == "pending"))}
    out = []
    for it in items_of(o):
        d = it.design
        out.append({"id": it.id, "position": it.position, "label": item_label(it),
                    "status": d.status if d else "not_started", "rejections": d.rejections if d else 0,
                    "extra_granted": d.extra_granted if d else 0, "extra_used": d.extra_used if d else 0,
                    "sendable": item_sendable(d), "blocked": item_blocked(d),
                    "pending_version_id": d.pending_version_id if d else None,
                    "approved_version_id": d.approved_version_id if d else None,
                    "approved_at": d.approved_at if d else None, "permission_request_id": pend.get(it.id)})
    return out


def approved_designs(o: SalesOrder) -> list[dict]:
    """Per product, the approved proof (for plate / production)."""
    out: list[dict] = []
    for it in items_of(o):
        d = it.design
        if d and d.approved_version_id:
            same = next((x for x in out if x["version_id"] == d.approved_version_id), None)
            if same:  # one file approved for several products
                same["label"] += f", {item_label(it)}"
            else:
                out.append({"item_id": it.id, "label": item_label(it), "version_id": d.approved_version_id})
    if not out and o.approved_version_id:
        out.append({"item_id": None, "label": o.product or "Design", "version_id": o.approved_version_id})
    # v2.36: every file of each approved proof (plate / production see them all)
    from sqlalchemy.orm import object_session

    db = object_session(o)
    for x in out:
        v = db.get(OrderDesignVersion, x["version_id"]) if db is not None else None
        x["files"] = [{"id": f.id, "name": f.original_filename, "content_type": f.content_type}
                      for f in (version_files(v) if v is not None else [])]
    return out


def design_permissions(user: User, o: SalesOrder) -> dict[str, bool]:
    designer = _is_designer(user, o)
    in_call = o.stage == "design"
    in_design = o.stage == "designing"
    has_called = o.first_call_at is not None
    # v2.28: per product — products move independently (only looked at for the order's own designer)
    work = designer and (in_call or in_design)
    pending = work and in_design and _any(o, lambda d: d is not None and d.status == "pending")
    blocked = work and in_design and _any(o, item_blocked)
    return {
        "log_call": designer and (in_call or in_design),
        "design_update": designer and has_called and (in_call or in_design),
        "send_version": work and has_called and sends_allowed(o),
        "record_response": pending,
        "request_permission": blocked,
        "decide_permission": base.has_role(user, "design_escalation"),
        "sales_review": (o.salesperson_id == user.id or base.is_admin(user)) and o.stage == "sales_review",
        "change_designer": base.manages_designers(user) and o.stage in ("design", "designing"),  # v2.52 + in-charge
        # v2.113: the client asks for a change after approving — that product goes back to design
        "client_change": _client_change_ok(user, o),
        # v2.108: send the approved products on to sales review (product-wise work)
        "send_to_review": (designer or base.is_design_incharge(user)) and in_design
        and _any(o, lambda d: d is not None and d.status == "approved"),
    }


# ----------------------------------------------------------------------------- loading

def overview(db: Session, o: SalesOrder) -> dict:
    # v2.108: a part shows its main order's calls and proofs (they were made there), then its own
    ids = [o.id] + ([o.parent_id] if o.parent_id else [])
    calls = db.scalars(
        select(OrderCall).options(selectinload(OrderCall.designer)).where(OrderCall.order_id.in_(ids)).order_by(OrderCall.called_at)
    ).all()
    versions = db.scalars(
        select(OrderDesignVersion)
        .options(
            selectinload(OrderDesignVersion.file),
            selectinload(OrderDesignVersion.proof_file),
            selectinload(OrderDesignVersion.sent_by),
            selectinload(OrderDesignVersion.result_by),
        )
        .where(OrderDesignVersion.order_id.in_(ids))
        .order_by(OrderDesignVersion.sent_at, OrderDesignVersion.version_no)
    ).all()
    if o.parent_id:  # only the main order's proofs of this part's products
        src = {it.source_item_id for it in o.items or [] if it.source_item_id}
        mine = {it.design.approved_version_id for it in o.items or [] if it.design is not None}
        versions = [v for v in versions if v.order_id == o.id or v.id in mine or not v.item_ids
                    or src.intersection(v.item_ids or [])]
    perms = db.scalars(
        select(OrderDesignPermission)
        .options(selectinload(OrderDesignPermission.requested_by), selectinload(OrderDesignPermission.decided_by))
        .where(OrderDesignPermission.order_id == o.id)
        .order_by(OrderDesignPermission.requested_at)
    ).all()
    return {"calls": calls, "versions": versions, "permissions": perms}


def _pending_request(db: Session, o: SalesOrder) -> OrderDesignPermission | None:
    return db.scalar(
        select(OrderDesignPermission).where(
            OrderDesignPermission.order_id == o.id, OrderDesignPermission.status == "pending"
        )
    )


# ----------------------------------------------------------------------------- stage 3: customer call

def log_call(db: Session, user: User, o: SalesOrder, *, outcome: str, remarks: str | None,
             called_at: datetime | None, callback_at: datetime | None, ip: str | None) -> OrderCall:
    if not base.permissions(user, o)["log_call"]:
        raise ForbiddenError("Only the assigned designer can log customer calls.")
    if outcome not in CALL_OUTCOMES:
        raise ServiceError("Choose the call result.", field="outcome")
    now = utcnow()
    when = called_at or now
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    if when > now + timedelta(minutes=2):
        raise ServiceError("The call time can't be in the future.", field="called_at")
    # v2.34.3: the earliest allowed call is the order's own date (an old order's bill / sales order date, else the day
    # it was made) — not the day it was submitted or assigned, which can be later for orders entered afterwards
    from zoneinfo import ZoneInfo

    from app.services.order_analytics import local_date

    order_day = o.old_order_date or local_date(o.created_at)
    if order_day and when < datetime.combine(order_day, datetime.min.time(), tzinfo=ZoneInfo("Asia/Kolkata")):
        raise ServiceError(f"The call time can't be before the order date ({order_day.strftime('%d %b %Y')}).",
                           field="called_at")
    if outcome == "callback_required" and not callback_at:
        raise ServiceError("Enter when the customer asked to be called back.", field="callback_at")
    # v2.23: times picked on the clock must be within office hours (10:00 AM – 7:00 PM, India time)
    for value, field, label in ((called_at, "called_at", "call"), (callback_at, "callback_at", "call-back")):
        if value is not None and not _office_hours(value):
            raise ServiceError(f"Choose a {label} time between 10:00 AM and 7:00 PM.", field=field)
    remarks = (remarks or "").strip() or None
    if not remarks:
        raise ServiceError("Write a short remark about the call.", field="remarks")

    call = OrderCall(order_id=o.id, designer_id=user.id, outcome=outcome, called_at=when, remarks=remarks,
                     callback_at=callback_at)
    db.add(call)
    first = o.first_call_at is None
    before = (o.stage, o.stage_status)
    o.first_call_at = o.first_call_at or when
    o.last_call_at = when
    o.call_status = outcome
    o.next_callback_at = callback_at if outcome == "callback_required" else None
    if o.stage == "design":
        o.stage_status = {"connected": "called", "not_connected": "not_connected", "callback_required": "callback_required"}[outcome]
    late = bool(first and o.call_due_at and when > o.call_due_at)
    base._event(
        db, o, user, "order.call_logged", remarks=remarks, frm=before if o.stage == "design" else None, ip=ip,
        details={"outcome": CALL_OUTCOMES[outcome], "called_at": when.isoformat(), "first_call": first,
                 "late": late, **({"callback_at": callback_at.isoformat()} if callback_at else {})},
    )
    return call


class _System:
    """Actor for automatic events and notifications: recorded as "System" (no user)."""

    id = 0
    full_name = "Yes Print CRM 360"


_SYSTEM = _System()


def watch_calls(db: Session) -> dict:
    """Every minute: remind the designer 10 minutes before the deadline; alert at the deadline."""
    now = utcnow()
    reminded = missed = 0
    rows = db.scalars(
        select(SalesOrder).where(
            SalesOrder.stage == "design",
            SalesOrder.first_call_at.is_(None),
            SalesOrder.call_due_at.is_not(None),
            SalesOrder.call_missed_at.is_(None),
            SalesOrder.inactive_at.is_(None),  # v2.51
            SalesOrder.call_due_at <= now + REMIND_BEFORE,
        )
    ).all()
    for o in rows:
        if o.call_due_at <= now:
            o.call_missed_at = now
            missed += 1
            base._event(db, o, _SYSTEM, "order.call_missed", details={"due_at": o.call_due_at.isoformat()})
            people = [p.id for p in base.people_with_role(db, "management")]
            base._notify(
                db, ([o.designer_id] if o.designer_id else []) + people, type="order.call_missed",
                title=f"Call deadline missed — {o.order_code}",
                body=f"{o.designer.full_name if o.designer else 'The designer'} has not logged a call to {o.customer_name} "
                     f"({o.customer_phone}) within 30 office minutes.",
                order=o, actor=_SYSTEM,
            )
        elif o.call_reminder_sent_at is None:
            o.call_reminder_sent_at = now
            reminded += 1
            mins = max(1, int((o.call_due_at - now).total_seconds() // 60))
            base._notify(
                db, [o.designer_id] if o.designer_id else [], type="order.call_reminder",
                title=f"{mins} min left to call {o.customer_name} — {o.order_code}",
                body=f"Phone: {o.customer_phone}", order=o, actor=_SYSTEM,
            )
    return {"reminded": reminded, "missed": missed}


# ----------------------------------------------------------------------------- stage 4: designing

def set_design_status(db: Session, user: User, o: SalesOrder, status: str, remarks: str | None,
                      *, ip: str | None) -> SalesOrder:
    if not base.permissions(user, o)["design_update"]:
        if o.first_call_at is None and _is_designer(user, o):
            raise ServiceError("Log your call to the customer first.")
        raise ForbiddenError("Only the assigned designer can update the design status now.")
    if status not in DESIGN_STEPS:
        raise ServiceError("Unknown design status.", field="status")
    before = (o.stage, o.stage_status)
    o.stage, o.stage_status = "designing", status
    _refresh(o)  # v2.28: a product still with the customer keeps "sent for approval"
    base._event(db, o, user, "order.design_status", remarks=(remarks or "").strip() or None, frm=before, ip=ip,
                details={"status": DESIGN_STEPS[status]})
    return o


MAX_PROOF_FILES = 10


async def send_version(db: Session, user: User, o: SalesOrder, upload: UploadFile | list[UploadFile], *,
                       note: str | None, channel: str, ip: str | None,
                       item_ids: list[int] | None = None) -> OrderDesignVersion:
    """v2.36: a proof can have several files (front, back, inside…); it is still one attempt for the customer."""
    uploads = [u for u in (upload if isinstance(upload, list) else [upload]) if u is not None and getattr(u, "filename", None)]
    if not uploads:
        raise ServiceError("Choose the design file(s) to send.", field="file")
    if len(uploads) > MAX_PROOF_FILES:
        raise ServiceError(f"Up to {MAX_PROOF_FILES} files in one proof.", field="file")
    perms = base.permissions(user, o)
    if not perms["send_version"]:
        if _is_designer(user, o) and o.first_call_at is None:
            raise ServiceError("Log your call to the customer first.")
        if _is_designer(user, o) and o.stage == "designing":
            raise ForbiddenError("No product can take another proof now: each is approved, with the customer, "
                                 "or needs Lallan Sir's permission after 3 rejections.")
        raise ForbiddenError("Only the assigned designer can send design versions.")
    if channel not in CHANNELS:
        raise ServiceError("Choose how the design was shared.", field="channel")
    # v2.28: which product(s) the proof is for
    its = items_of(o)
    if not its:  # an older order kept its product only in the order's own columns
        from app.services import order_items as oi

        oi.sync_order(o, None)
        db.flush()
        its = items_of(o)
    if not its:
        raise ServiceError("This order has no products. Add the products to the order first.")
    ids = list(dict.fromkeys(int(i) for i in (item_ids or []))) or ([its[0].id] if len(its) == 1 else [])
    if not ids:
        raise ServiceError("Choose which product(s) this proof is for.", field="item_ids")
    chosen = [it for it in its if it.id in ids]
    if len(chosen) != len(ids):
        raise ServiceError("Choose products of this order.", field="item_ids")
    for it in chosen:
        d = _state(db, o, it)
        if d.status == "approved":
            raise ServiceError(f"{item_label(it)} is already approved by the customer.", field="item_ids")
        if d.status == "pending":
            raise ServiceError(f"{item_label(it)} already has a proof with the customer. Record the answer first.",
                               field="item_ids")
        if not item_sendable(d):
            raise ForbiddenError(f"The customer has rejected {d.rejections} proofs of {item_label(it)}. "
                                 "Another one can only be sent after Lallan Sir grants permission.")

    stored = [await base.add_file(db, user, o, u, "design_proof", ip=ip) for u in uploads]
    f = stored[0]
    number = (db.scalar(select(func.max(OrderDesignVersion.version_no)).where(OrderDesignVersion.order_id == o.id)) or 0) + 1
    use_grant = any((it.design.rejections or 0) >= FREE_REJECTIONS for it in chosen)
    v = OrderDesignVersion(order_id=o.id, version_no=number, file_id=f.id, note=(note or "").strip() or None,
                           channel=channel, sent_by_id=user.id, used_permission=use_grant, item_ids=[it.id for it in chosen])
    db.add(v)
    db.flush()
    for i, sf in enumerate(stored):
        db.add(OrderDesignVersionFile(version_id=v.id, file_id=sf.id, position=i, added_by_id=user.id))
    db.flush()
    for it in chosen:
        d = it.design
        if (d.rejections or 0) >= FREE_REJECTIONS:
            d.extra_used = (d.extra_used or 0) + 1
            o.extra_attempts_used += 1
        d.status, d.pending_version_id = "pending", v.id
    before = (o.stage, o.stage_status)
    o.stage = "designing"
    _refresh(o)
    names = ", ".join(item_label(it) for it in chosen)
    base._event(db, o, user, "order.version_sent", remarks=v.note, frm=before, ip=ip,
                details={"version": number, "file": ", ".join(x.original_filename for x in stored),
                         "files": len(stored), "channel": CHANNELS[channel],
                         "used_permission": use_grant, "products": names})
    base._notify(db, [o.salesperson_id], type="order.version_sent",
                 title=f"Design sent to {o.customer_name} — {o.order_code}: {names}",
                 body=f"Shared by {CHANNELS[channel]}", order=o, actor=user)
    return v


async def add_version_files(db: Session, user: User, o: SalesOrder, version_id: int, uploads: list[UploadFile], *,
                            ip: str | None) -> OrderDesignVersion:
    """v2.36: add a forgotten file to a proof that is still with the customer (not a new attempt)."""
    v = db.get(OrderDesignVersion, version_id)
    if v is None or v.order_id != o.id:
        raise NotFoundError("Design version not found.")
    if not _is_designer(user, o):
        raise ForbiddenError("Only the order's designer can add files to a proof.")
    if v.result != "pending":
        raise ServiceError("The customer has already answered this proof. Send a new version instead.")
    uploads = [u for u in uploads if u is not None and getattr(u, "filename", None)]
    if not uploads:
        raise ServiceError("Choose the file(s) to add.", field="file")
    have = len(v.files)
    if have + len(uploads) > MAX_PROOF_FILES:
        raise ServiceError(f"A proof can have up to {MAX_PROOF_FILES} files ({have} already).", field="file")
    stored = [await base.add_file(db, user, o, u, "design_proof", ip=ip) for u in uploads]
    for i, sf in enumerate(stored):
        db.add(OrderDesignVersionFile(version_id=v.id, file_id=sf.id, position=have + i, added_by_id=user.id))
    db.flush()
    db.refresh(v)
    names = ", ".join(x.original_filename for x in stored)
    base._event(db, o, user, "order.version_files_added", ip=ip,
                details={"version": v.version_no, "file": names, "files": len(stored)})
    base._notify(db, [o.salesperson_id], type="order.version_sent",
                 title=f"More design files sent — {o.order_code}", body=f"Version {v.version_no}: {names}",
                 order=o, actor=user)
    return v


def version_files(v: OrderDesignVersion) -> list:
    """Every file of a proof (older proofs: just their one file)."""
    files = [x.file for x in v.files if x.file is not None and x.file.deleted_at is None]
    return files or ([v.file] if v.file is not None else [])


async def record_response(db: Session, user: User, o: SalesOrder, version_id: int, *, approved: bool,
                          feedback: str | None, proof: UploadFile | None, ip: str | None) -> OrderDesignVersion:
    if not base.permissions(user, o)["record_response"]:
        raise ForbiddenError("Only the assigned designer can record the customer's answer, while a version is pending.")
    v = db.get(OrderDesignVersion, version_id)
    if v is None or v.order_id != o.id:
        raise NotFoundError("Design version not found.")
    if v.result != "pending":
        raise ServiceError("This version already has the customer's answer.")
    feedback = (feedback or "").strip() or None
    if not approved and not feedback:
        raise ServiceError("Write what the customer wants changed.", field="feedback")
    proof_file = None
    if proof is not None and proof.filename:
        proof_file = await base.add_file(db, user, o, proof, "design_proof", ip=ip)

    now = utcnow()
    v.result, v.feedback, v.result_at, v.result_by_id = ("approved" if approved else "rejected"), feedback, now, user.id
    v.proof_file_id = proof_file.id if proof_file else None
    before = (o.stage, o.stage_status)
    # v2.28: the answer applies to the product(s) this proof was for (older proofs: every product)
    covered = [it for it in items_of(o) if not v.item_ids or it.id in v.item_ids]
    names = ", ".join(item_label(it) for it in covered) or o.product
    for it in covered:
        d = _state(db, o, it)
        if d.status == "approved":
            continue
        if approved:
            d.status, d.approved_version_id, d.approved_at, d.pending_version_id = "approved", v.id, now, None
        else:
            d.status, d.pending_version_id = "changes", None
            d.rejections = (d.rejections or 0) + 1  # never reset
    its = items_of(o)
    if approved:
        o.approved_version_id = v.id
        all_done = all(it.design is not None and it.design.status == "approved" for it in its) if its else True
        if all_done:
            o.design_approved_at = now
            o.stage, o.stage_status = "sales_review", "pending_review"
            _refresh(o)
            base._event(db, o, user, "order.customer_approved", remarks=feedback, frm=before, ip=ip,
                        details={"version": v.version_no, "products": names,
                                 "proof": proof_file.original_filename if proof_file else None})
            base._notify(db, [o.salesperson_id], type="order.customer_approved",
                         title=f"Customer approved all designs — {o.order_code}",
                         body="Please review the order and approve it for plate.", order=o, actor=user)
        else:
            _refresh(o)
            done = sum(1 for it in its if it.design is not None and it.design.status == "approved")
            base._event(db, o, user, "order.customer_approved", remarks=feedback, frm=before, ip=ip,
                        details={"version": v.version_no, "products": names, "approved": f"{done} of {len(its)}",
                                 "proof": proof_file.original_filename if proof_file else None})
            base._notify(db, [o.salesperson_id], type="order.customer_approved",
                         title=f"Customer approved {names} — {o.order_code} ({done} of {len(its)} done)",
                         body="The other products are still in design.", order=o, actor=user)
    else:
        _refresh(o)
        stuck = [it for it in covered if item_blocked(it.design)]
        base._event(db, o, user, "order.customer_rejected", remarks=feedback, frm=before, ip=ip,
                    details={"version": v.version_no, "products": names,
                             "rejections": max((it.design.rejections for it in covered), default=0),
                             "blocked": bool(stuck)})
        if stuck:
            base._notify(db, [o.salesperson_id], type="order.design_blocked",
                         title=f"{o.order_code}: customer rejected {FREE_REJECTIONS} designs of "
                               f"{', '.join(item_label(it) for it in stuck)}",
                         body="Further proofs of this product need Lallan Sir's permission.", order=o, actor=user)
    return v


def request_permission(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None,
                       item_id: int | None = None) -> OrderDesignPermission:
    blocked = [it for it in items_of(o) if item_blocked(it.design)]
    if item_id is None and len(blocked) == 1:
        item_id = blocked[0].id
    it = next((x for x in blocked if x.id == item_id), None)
    if not _is_designer(user, o) or o.stage != "designing" or it is None:
        raise ForbiddenError(f"Permission is only needed after the customer has rejected {FREE_REJECTIONS} proofs of a product.")
    if db.scalar(select(OrderDesignPermission.id).where(OrderDesignPermission.order_id == o.id,
                                                        OrderDesignPermission.item_id == it.id,
                                                        OrderDesignPermission.status == "pending")):
        raise ServiceError("A request for this product is already waiting for Lallan Sir.")
    reason = reason.strip()
    if len(reason) < 5:
        raise ServiceError("Explain why another version is needed.", field="reason")
    reason = f"{item_label(it)}: {reason}" if len(items_of(o)) > 1 else reason
    p = OrderDesignPermission(order_id=o.id, requested_by_id=user.id, reason=reason, item_id=it.id,
                              rejections_at_request=it.design.rejections)
    db.add(p)
    db.flush()
    base._event(db, o, user, "order.permission_requested", remarks=reason, ip=ip,
                details={"rejections": o.design_rejections})
    base._notify(db, base.people_with_role(db, "design_escalation"), type="order.permission",
                 title=f"Permission needed: another design for {o.order_code}",
                 body=f"{user.full_name}: {reason}", order=o, actor=user)
    return p


def decide_permission(db: Session, user: User, o: SalesOrder, request_id: int, *, grant: bool,
                      remarks: str | None, ip: str | None) -> OrderDesignPermission:
    if not base.has_role(user, "design_escalation"):
        raise ForbiddenError("Only Lallan Sir (design escalation approver) can decide this.")
    p = db.get(OrderDesignPermission, request_id)
    if p is None or p.order_id != o.id:
        raise NotFoundError("Request not found.")
    if p.status != "pending":
        raise ServiceError("This request was already decided.")
    remarks = (remarks or "").strip() or None
    if not grant and not remarks:
        raise ServiceError("Give a reason when refusing.", field="remarks")
    p.status, p.decided_by_id, p.decided_at, p.decision_remarks = ("granted" if grant else "denied"), user.id, utcnow(), remarks
    if grant:
        o.extra_attempts_granted += 1
        its = items_of(o)
        it = next((x for x in its if x.id == p.item_id), None) or next((x for x in its if item_blocked(x.design)), None)
        if it is not None:
            d = _state(db, o, it)
            d.extra_granted = (d.extra_granted or 0) + 1
        _refresh(o)
    base._event(db, o, user, "order.permission_granted" if grant else "order.permission_denied", remarks=remarks, ip=ip,
                details={"request_id": p.id})
    base._notify(db, [p.requested_by_id], type="order.permission",
                 title=f"Lallan Sir {'allowed' if grant else 'refused'} another design for {o.order_code}",
                 body=remarks, order=o, actor=user)
    return p


# ----------------------------------------------------------------------------- stage 5: sales review

def sales_approve(db: Session, user: User, o: SalesOrder, remarks: str | None, *, ip: str | None) -> SalesOrder:
    if not base.permissions(user, o)["sales_review"]:
        raise ForbiddenError("Only the order's salesperson can review it after customer approval.")
    from app.services import order_payments as pay

    pay.require_attached_second(db, o)  # v2.9: 2nd payment proof before plate
    before = (o.stage, o.stage_status)
    o.sales_reviewed_by_id, o.sales_reviewed_at = user.id, utcnow()
    o.sales_review_remarks = (remarks or "").strip() or None
    # v2.76: the designer uploads the FINAL COPY (images); Lallan Sir (or the Boss) approves it; then the
    # Designer In-charge emails the CDR to the printer from "Ready to send plate"
    o.stage, o.stage_status = "plate", "final_copy_needed"
    from app.services import plate_team

    o.plate_designer_id = plate_team.choose(db, o)  # v2.97: plate designers only
    o.plate_pair_id = None
    base._event(db, o, user, "order.sales_approved", remarks=o.sales_review_remarks, frm=before, ip=ip,
                details={"plate_designer_id": o.plate_designer_id})
    from app.services.order_parts import split_at_plate

    db.flush()
    split_at_plate(db, user, o, ip=ip)  # v2.108.1: one plate card per product
    if o.plate_designer_id:
        base._notify(db, [o.plate_designer_id], type="order.plate",
                     title=f"Upload the final copy — {o.order_code}: {o.customer_name}",
                     body=f"{o.product} × {o.quantity}. Salesperson review done. Upload the final copy (JPG) for "
                          "Lallan Sir's approval.", order=o, actor=user)
    return o


def sales_return(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None,
                 item_ids: list[int] | None = None) -> SalesOrder:
    """The approved design doesn't match the order: back to the designer (not a customer rejection).
    v2.28: the salesperson can send back just some products; the others stay approved."""
    if not base.permissions(user, o)["sales_review"]:
        raise ForbiddenError("Only the order's salesperson can review it after customer approval.")
    reason = reason.strip()
    if len(reason) < 5:
        raise ServiceError("Explain what needs correcting.", field="reason")
    before = (o.stage, o.stage_status)
    its = items_of(o)
    back = [it for it in its if not item_ids or it.id in item_ids]
    if item_ids and not back:
        raise ServiceError("Choose the product(s) to send back.", field="item_ids")
    versions = set()
    for it in back:
        d = _state(db, o, it)
        if d.approved_version_id:
            versions.add(d.approved_version_id)
        d.status, d.approved_version_id, d.approved_at, d.pending_version_id = "changes", None, None, None
        if not item_sendable(d):  # a sales return is not a customer rejection: the redo never needs permission
            d.extra_granted = (d.extra_used or 0) + 1
    still = [it.design.approved_version_id for it in its if it.design is not None and it.design.status == "approved"]
    for vid in versions - set(still):
        v = db.get(OrderDesignVersion, vid)
        if v is not None:  # no product uses this approval any more: marked rejected by the salesperson
            v.result, v.feedback = "rejected", f"Sales review: {reason}"
    o.approved_version_id = still[-1] if still else None
    o.design_approved_at = None
    o.stage, o.stage_status = "designing", "revision_required"
    _refresh(o)
    names = ", ".join(item_label(it) for it in back) or o.product
    v = None
    base._event(db, o, user, "order.sales_returned", remarks=reason, frm=before, ip=ip,
                details={"products": names})
    base._notify(db, [o.designer_id] if o.designer_id else [], type="order.sales_returned",
                 title=f"{o.order_code} sent back by {user.full_name}", body=reason, order=o, actor=user)
    return o


def change_designer(db: Session, user: User, o: SalesOrder, designer_id: int, reason: str, *, ip: str | None,
                    assigned_at: datetime | None = None) -> SalesOrder:
    if not base.permissions(user, o)["change_designer"]:
        raise ForbiddenError("Only management or the Designer In-charge can change the designer during design.")
    new = db.get(User, designer_id)
    if new is None or not new.is_active or "designer" not in (new.work_roles or []):
        raise ServiceError("Choose an active designer.", field="designer_id")
    if new.id == o.designer_id:
        raise ServiceError("That person is already the designer.")
    reason = reason.strip()
    if len(reason) < 3:
        raise ServiceError("Give a short reason.", field="reason")
    old = o.designer
    now = utcnow()
    when = base.check_assigned_at(o, assigned_at)  # v2.34.4: may be back-dated to the order date
    o.designer_id, o.designer_assigned_at = new.id, when or now
    if o.first_call_at is None and not o.is_old:
        # Nobody has called yet: the new designer gets a fresh 30 minutes.
        o.call_due_at, o.call_reminder_sent_at, o.call_missed_at = base.call_deadline(now), None, None
        if when is not None:
            base._backdated_timer(o, when)
    base._event(db, o, user, "order.designer_changed", remarks=reason, ip=ip,
                details={"from": old.full_name if old else None, "to": new.full_name})
    title = (f"Call {o.customer_name} within 30 minutes — {o.order_code}" if o.first_call_at is None and not o.is_old
             else f"{o.order_code} is now assigned to you")
    base._notify(db, [new.id], type="order.designer", title=title, body=f"Phone: {o.customer_phone}", order=o, actor=user)
    if old:
        base._notify(db, [old.id], type="order.designer", title=f"{o.order_code} was reassigned to {new.full_name}",
                     body=reason, order=o, actor=user)
    return o


def can_delete_design_file(db: Session, f: OrderFile) -> bool:
    """Files that belong to a sent version (or its proof) are part of the record and can't be removed."""
    used = db.scalar(
        select(func.count(OrderDesignVersion.id)).where(
            (OrderDesignVersion.file_id == f.id) | (OrderDesignVersion.proof_file_id == f.id)
        )
    )
    return not used
