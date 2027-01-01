"""v2.9: payment proofs on sales orders, with three checkpoints.

1. Advance: the salesperson must attach it before the order can be SUBMITTED.
   Management can approve the order only after it is VERIFIED.
2. Second payment: the salesperson must attach it before "Approve for plate" (after design).
   Plate work can start only after it is VERIFIED.
3. Final payment: after packaging, the order waits for the salesperson's final proof.
   Dispatch can be approved only after it is VERIFIED and the order is fully paid.

If the payments already cover the whole order amount, the remaining checkpoints pass by themselves.
There is no way to skip a payment. Proofs are checked (verified or rejected with a reason) by the Boss or anyone
with the Accounts role. A payment proof can never be deleted or edited; a wrong one is rejected with a reason.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import UploadFile
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, selectinload

from app.models import OrderFile, OrderPayment, SalesOrder, User
from app.services import orders as base
from app.services.attachments import store_validated_upload
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

# "extra" is no longer used for new payments (v2.34) and old ones were moved to their stage; kept for safety
CHECKPOINTS = {"advance": "Advance payment", "second": "2nd payment", "final": "Final payment", "extra": "Extra payment"}
NO_REF_REASON = "No UTR / reference number in the proof"
STATUS_LABELS = {"pending": "Waiting for check", "verified": "Verified", "rejected": "Rejected"}
MODES = {"upi": "UPI", "bank": "Bank transfer", "cash": "Cash", "cheque": "Cheque", "card": "Card", "other": "Other"}
PROOF_TYPES = {"image/png", "image/jpeg", "image/webp", "image/heic", "image/heif", "application/pdf"}

ADVANCE_STAGES = ("sales", "management")
SECOND_STAGES = ("design", "designing", "sales_review", "plate", "production")
FINAL_STAGES = ("packaging", "dispatch", "completed")


def pick_checkpoint(user: User, rows: list[OrderPayment], o: SalesOrder, chosen: str | None) -> str:
    """v2.43: the Boss may say which payment this is (advance / 2nd / final) — e.g. for orders whose stage he set
    directly. Everyone else (and the Boss when he doesn't choose) gets the automatic one from the order's stage."""
    o = _root(o)  # v2.108: a part uses its main order's payments
    if chosen:
        if not base.has_role(user, "management"):  # v2.45.1: the Boss, Satish and Lalan
            raise ForbiddenError("Only the Boss, Satish Sir or Lalan Sir choose which payment this is.")
        if chosen not in ("advance", "second", "final"):
            raise ServiceError("Choose advance, 2nd or final payment.", field="checkpoint")
        return chosen
    return next_checkpoint(rows, o)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------------------- who

def is_verifier(user: User) -> bool:
    # v2.54: Satish and Lalan (management) verify payments too
    return base.is_admin(user) or base.has_role(user, "accounts") or base.has_role(user, "management")


# v2.113 (Boss, 1 Jan 2027): who approved a payment — chosen on every payment screenshot
APPROVERS = ["Box", "Satish Sir", "Himanshu Sir", "Lallan Sir"]


def can_waive_second(user: User) -> bool:
    """The Boss and Lallan Sir (plate role, not a designer)."""
    from app.services.plate_records import can_view

    return can_view(user)


def waive_second(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None) -> SalesOrder:
    """v2.113: send to the plate vendor / printer without a 2nd payment proof (e.g. the client paid 50% at once)."""
    r = _root(o)
    if not can_waive_second(user):
        raise ForbiddenError("Only the Boss or Lallan Sir can allow this.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ServiceError("Write why (e.g. the client paid 50% with the advance).", field="reason")
    if r.second_waived_at is not None:
        raise ServiceError("Already allowed.")
    r.second_waived_at, r.second_waived_by_id, r.second_waived_reason = utcnow(), user.id, reason[:500]
    base._event(db, r, user, "order.second_payment_waived", remarks=reason, ip=ip)
    to = {u.id for u in base.people_with_role(db, "designer_incharge")} | ({r.plate_designer_id} - {None})
    to.discard(user.id)
    if to:
        base._notify(db, list(to), type="order.plate", title=f"{r.order_code}: can be sent without a 2nd payment",
                     body=f"Allowed by {user.full_name}: {reason}", order=r, actor=user)
    return r


def _root(o: SalesOrder) -> SalesOrder:
    from app.services.order_parts import root

    return root(o)


def can_add(user: User, o: SalesOrder) -> bool:
    o = _root(o)  # v2.108: a part uses its main order's payments
    return o.stage != "cancelled" and (
        base.is_admin(user) or o.salesperson_id == user.id or base.has_role(user, "management"))


def verifiers(db: Session) -> list[User]:
    from app.services.notifications import active_admin_ids

    people = {u.id: u for u in base.people_with_role(db, "accounts")}
    for uid in active_admin_ids(db):
        if uid not in people:
            u = db.get(User, uid)
            if u:
                people[uid] = u
    return list(people.values())


# ----------------------------------------------------------------------------- state

def payments(db: Session, o: SalesOrder) -> list[OrderPayment]:
    o = _root(o)  # v2.108: a part uses its main order's payments
    return list(db.scalars(
        select(OrderPayment).where(OrderPayment.order_id == o.id)
        .options(selectinload(OrderPayment.file), selectinload(OrderPayment.added_by),
                 selectinload(OrderPayment.verified_by))
        .order_by(OrderPayment.added_at, OrderPayment.id)
    ))


def needs_check_to_count(p: OrderPayment) -> bool:
    """v2.35: cheques, and proofs with no UTR / reference number, count only once the Boss or Accounts verify them.
    v2.115: so do cash / manual payments entered without a screenshot."""
    return p.mode == "cheque" or (p.no_proof and p.file_id is not None) or bool(getattr(p, "manual", False))


def _counted(rows: list[OrderPayment], verified_only: bool) -> list[OrderPayment]:
    # (cheques and no-reference proofs can still be submitted with; every gate that moves the order on — management
    # approval, plate, dispatch — already needs the payment verified, and these are never verified automatically)
    # v2.115 (Boss, 1 Jan 2027): a cash / manual payment (no screenshot) counts only after it is verified.
    return [p for p in rows if p.status == "verified"
            or (not verified_only and p.status == "pending" and not getattr(p, "manual", False))]


def satisfied(rows: list[OrderPayment], o: SalesOrder, cp: str, *, verified_only: bool) -> bool:
    o = _root(o)  # v2.108: a part uses its main order's payments
    use = _counted(rows, verified_only)
    total = sum((p.amount for p in use), Decimal("0"))
    amount = o.amount_total
    if amount is not None and amount > 0 and total >= amount:
        return True  # fully paid: every remaining checkpoint passes
    # v2.115: orders linked in the client's ledger are checked together
    grp = _link_totals(o, verified_only)
    if grp is not None:
        if grp["amount"] > 0 and total + grp["paid"] >= (amount or Decimal("0")) + grp["amount"]:
            return True  # the linked orders together are fully paid
        if cp in ("advance", "second") and grp["surplus"] > 0:
            return True  # another linked order was paid more than its amount: that extra covers this stage
    if cp == "final" and amount is not None and amount > 0:
        return False  # the final payment must clear the balance
    return any(p.checkpoint == cp for p in use)


# ----------------------------------------------------------------------------- v2.115: linked orders
# Boss (1 Jan 2027): one client, two orders — one paid less, the other more. A salesperson links the client's orders
# in the ledger; their payments are then checked together: if together they are fully paid, every linked order passes
# every payment check (advance, 2nd, final before dispatch); extra paid on one order also covers another's advance / 2nd.
# Each order keeps its own amount, payments and bill.

LINKABLE_EXCLUDE = ("cancelled",)


def linked_orders(db: Session, o: SalesOrder) -> list[SalesOrder]:
    """The orders linked with this one (main orders, not cancelled), this one included; [o] when not linked."""
    o = _root(o)
    if o.pay_link_id is None:
        return [o]
    rows = list(db.scalars(select(SalesOrder).where(SalesOrder.pay_link_id == o.pay_link_id,
                                                    SalesOrder.parent_id.is_(None),
                                                    SalesOrder.stage.not_in(LINKABLE_EXCLUDE)).order_by(SalesOrder.id)))
    if not any(x.id == o.id for x in rows):
        rows.append(o)
    return rows


def _link_totals(o: SalesOrder, verified_only: bool) -> dict | None:
    """Totals of the OTHER linked orders: amount, paid (counted the same way) and surplus (paid above their amount)."""
    if getattr(o, "pay_link_id", None) is None:
        return None
    from sqlalchemy.orm import object_session

    db = object_session(o)
    if db is None:
        return None
    others = [x for x in linked_orders(db, o) if x.id != o.id]
    if not others:
        return None
    pays = list(db.scalars(select(OrderPayment).where(OrderPayment.order_id.in_([x.id for x in others]))))
    by: dict[int, Decimal] = {}
    for p in _counted(pays, verified_only):
        by[p.order_id] = by.get(p.order_id, Decimal("0")) + p.amount
    amount = sum((x.amount_total or Decimal("0") for x in others), Decimal("0"))
    paid = sum(by.values(), Decimal("0"))
    surplus = sum((max(Decimal("0"), by.get(x.id, Decimal("0")) - x.amount_total) for x in others
                   if x.amount_total is not None and x.amount_total > 0), Decimal("0"))
    return {"amount": amount, "paid": paid, "surplus": surplus}


def _same_client(a: SalesOrder, b: SalesOrder) -> bool:
    from app.services.client_ledger import digits10

    pa, pb = digits10(a.customer_phone), digits10(b.customer_phone)
    if pa and len(pa) == 10 and pa == pb:
        return True
    ga, gb = (a.gstin or "").strip().upper(), (b.gstin or "").strip().upper()
    return bool(ga and ga == gb)


def can_link(user: User, o: SalesOrder) -> bool:
    """v2.115: every salesperson (the order's salesperson, any sales role), management and the Boss."""
    o = _root(o)
    return o.stage != "cancelled" and (can_add(user, o) or base.has_role(user, "salesperson"))


def link_candidates(db: Session, user: User, o: SalesOrder) -> list[dict]:
    """The client's other orders (same phone number or GSTIN) that can be linked with this one."""
    from app.services.client_ledger import _phone_col, digits10

    o = _root(o)
    if not can_link(user, o):
        raise ForbiddenError("Only salespeople, management and the Boss can link orders.")
    conds = []
    ph = digits10(o.customer_phone)
    if len(ph) == 10:
        conds.append(_phone_col(SalesOrder.customer_phone) == ph)
    if (o.gstin or "").strip():
        conds.append(func.upper(func.btrim(SalesOrder.gstin)) == o.gstin.strip().upper())
    if not conds:
        return []
    from sqlalchemy import or_

    rows = db.scalars(select(SalesOrder).where(or_(*conds), SalesOrder.id != o.id, SalesOrder.parent_id.is_(None),
                                               SalesOrder.stage.not_in(LINKABLE_EXCLUDE))
                      .order_by(SalesOrder.id.desc()).limit(50)).all()
    mine = {x.id for x in linked_orders(db, o)}
    out = []
    for x in rows:
        if x.stage == "sales" and x.stage_status == "draft":
            continue
        s = _order_money(db, x)
        out.append({"id": x.id, "order_code": x.order_code, "customer_name": x.customer_name, "stage": x.stage,
                    "stage_label": base.status_label(x.stage, x.stage_status),
                    "amount_total": x.amount_total, "received": s["received"], "linked": x.id in mine,
                    "other_group": x.pay_link_id is not None and x.id not in mine})
    return out


def _order_money(db: Session, x: SalesOrder) -> dict:
    rows = list(db.scalars(select(OrderPayment).where(OrderPayment.order_id == x.id, OrderPayment.status != "rejected")))
    received = sum((p.amount for p in rows), Decimal("0"))
    return {"received": received, "balance": (x.amount_total - received) if x.amount_total is not None else None}


def link(db: Session, user: User, o: SalesOrder, other_ids: list[int], *, ip: str | None) -> SalesOrder:
    o = _root(o)
    if not can_link(user, o):
        raise ForbiddenError("Only salespeople, management and the Boss can link orders.")
    ids = [int(i) for i in dict.fromkeys(other_ids or []) if int(i) != o.id]
    if not ids:
        raise ServiceError("Choose the order(s) to link with this one.")
    others = list(db.scalars(select(SalesOrder).where(SalesOrder.id.in_(ids))))
    if len(others) != len(ids):
        raise NotFoundError("Order not found.")
    for x in others:
        if x.parent_id is not None:
            raise ServiceError(f"{x.order_code} is a product of another order — link its main order instead.")
        if x.stage in LINKABLE_EXCLUDE:
            raise ServiceError(f"{x.order_code} is cancelled.")
        if not _same_client(o, x):
            raise ServiceError(f"{x.order_code} is not the same client (different phone number and GSTIN).")
    # everything already linked with any of them joins one group, named after its first order
    members: dict[int, SalesOrder] = {}
    for x in [o, *others]:
        for y in linked_orders(db, x):
            members[y.id] = y
    gid = min(members)
    codes = ", ".join(m.order_code for m in sorted(members.values(), key=lambda m: m.id))
    for m in members.values():
        if m.pay_link_id != gid:
            was_alone = m.pay_link_id is None
            m.pay_link_id = gid
            if was_alone or m.id == o.id:
                base._event(db, m, user, "order.payments_linked", ip=ip,
                            remarks=f"Payments checked together with: {codes}")
    db.flush()
    to = {m.salesperson_id for m in members.values()} - {None, user.id}
    if to:
        base._notify(db, list(to), type="order.payments_linked", title=f"Orders linked in the ledger: {codes}",
                     body=f"{o.customer_name} — payments are now checked together. Linked by {user.full_name}.",
                     order=o, actor=user)
    return o


def unlink(db: Session, user: User, o: SalesOrder, *, ip: str | None) -> SalesOrder:
    o = _root(o)
    if not can_link(user, o):
        raise ForbiddenError("Only salespeople, management and the Boss can unlink orders.")
    if o.pay_link_id is None:
        raise ServiceError("This order isn't linked.")
    gid = o.pay_link_id
    rest = [x for x in linked_orders(db, o) if x.id != o.id]
    o.pay_link_id = None
    base._event(db, o, user, "order.payments_unlinked", ip=ip,
                remarks="Unlinked from " + ", ".join(x.order_code for x in rest))
    if len(rest) == 1:  # a group of one is no group
        rest[0].pay_link_id = None
        base._event(db, rest[0], user, "order.payments_unlinked", ip=ip, remarks=f"Unlinked from {o.order_code}")
    elif rest and gid == o.id:  # the group was named after this order: rename it after the next one
        new = min(x.id for x in rest)
        for x in rest:
            x.pay_link_id = new
    db.flush()
    return o


def link_info(db: Session, o: SalesOrder) -> dict | None:
    """For the Payments section: the linked orders and their totals together."""
    o = _root(o)
    if o.pay_link_id is None:
        return None
    members = linked_orders(db, o)
    if len(members) < 2:
        return None
    rows = []
    amount = received = Decimal("0")
    for m in members:
        s = _order_money(db, m)
        amount += m.amount_total or Decimal("0")
        received += s["received"]
        rows.append({"id": m.id, "order_code": m.order_code, "amount_total": m.amount_total, "received": s["received"],
                     "balance": s["balance"], "this": m.id == o.id})
    return {"orders": rows, "amount_total": amount, "received": received, "balance": amount - received}


def next_checkpoint(rows: list[OrderPayment], o: SalesOrder) -> str:
    """Which stage a new payment counts towards: the order's stage now.

    v2.34: a stage can be paid in several parts, so every payment goes under its stage (no more "Extra payment").
    """
    o = _root(o)  # v2.108: a part uses its main order's payments
    if o.stage in ADVANCE_STAGES:
        return "advance"
    if o.stage in SECOND_STAGES:
        return "second"
    return "final"


def stage_groups(rows: list[OrderPayment]) -> list[dict]:
    """v2.34: per stage — how many payments and how much (rejected ones left out of the totals)."""
    out = []
    for cp in ("advance", "second", "final", "extra"):
        ps = [p for p in rows if p.checkpoint == cp]
        if not ps:
            continue
        live = [p for p in ps if p.status != "rejected"]
        out.append({"checkpoint": cp, "label": CHECKPOINTS[cp], "count": len(live),
                    "amount": sum((p.amount for p in live), Decimal("0")),
                    "verified_count": sum(1 for p in live if p.status == "verified"),
                    "pending_count": sum(1 for p in live if p.status == "pending"),
                    "rejected_count": len(ps) - len(live)})
    return out


def part_labels(rows: list[OrderPayment]) -> dict[int, str]:
    """'Advance payment · part 2' when a stage has more than one payment (rejected ones aren't numbered)."""
    out: dict[int, str] = {}
    for cp in CHECKPOINTS:
        live = [p for p in rows if p.checkpoint == cp and p.status != "rejected"]
        for i, p in enumerate(live, 1):
            out[p.id] = CHECKPOINTS[cp] + (f" · part {i}" if len(live) > 1 else "")
    return out


def summary(db: Session, o: SalesOrder, user: User | None = None, rows: list[OrderPayment] | None = None) -> dict:
    o = _root(o)  # v2.108: a part uses its main order's payments
    rows = payments(db, o) if rows is None else rows
    received = sum((p.amount for p in rows if p.status != "rejected"), Decimal("0"))
    verified = sum((p.amount for p in rows if p.status == "verified"), Decimal("0"))
    pending = sum((p.amount for p in rows if p.status == "pending"), Decimal("0"))
    cps = {cp: {"attached": satisfied(rows, o, cp, verified_only=False),
                "verified": satisfied(rows, o, cp, verified_only=True)} for cp in ("advance", "second", "final")}
    needed = None
    parts = part_labels(rows)
    missing = []
    if o.pay_later or getattr(o, "order_type", "printing") == "digital":
        pass  # v2.37: credit order / v2.54: Digital Marketing — nothing is "needed" to move on
    elif o.stage not in ("cancelled", "draft", "sales") and not o.is_old:
        if o.stage not in ADVANCE_STAGES and not cps["advance"]["attached"]:
            missing.append("advance")  # the advance is compulsory; it was deleted after the order moved on
    if o.stage != "cancelled" and not o.pay_later and getattr(o, "order_type", "printing") != "digital":
        if o.stage in ADVANCE_STAGES and not cps["advance"]["attached"]:
            needed = "advance"
        elif o.stage == "sales_review" and not cps["second"]["attached"] and o.second_waived_at is None:
            needed = "second"
        elif o.stage == "packaging" and o.packaging_status == "completed" and not cps["final"]["attached"]:
            needed = "final"
    return {
        "amount_total": o.amount_total, "received": received, "verified": verified, "pending": pending,
        "balance": (o.amount_total - received) if o.amount_total is not None else None,
        "excess": (received - o.amount_total) if o.amount_total is not None and received > o.amount_total else None,  # v2.49
        "checkpoints": cps, "needed": needed, "next_checkpoint": next_checkpoint(rows, o),
        "can_add": bool(user and can_add(user, o)), "can_verify": bool(user and is_verifier(user)),
        "can_add_no_proof": bool(user and can_add_no_proof(db, user, o)),  # v2.27
        "pay_later": bool(o.pay_later),  # v2.37
        # v2.113: sending without a 2nd payment proof, allowed by the Boss / Lallan Sir
        "second_waived": ({"at": o.second_waived_at, "reason": o.second_waived_reason,
                           "by": (db.get(User, o.second_waived_by_id).full_name if o.second_waived_by_id else None)}
                          if o.second_waived_at else None),
        "second_ok": bool(o.pay_later or o.second_waived_at or satisfied(rows, o, "second", verified_only=False)),
        "can_waive_second": bool(user and can_waive_second(user) and not o.pay_later and o.second_waived_at is None
                                 and o.stage not in ("completed", "cancelled")
                                 and not satisfied(rows, o, "second", verified_only=False)),
        "approvers": APPROVERS,
        "link": link_info(db, o),  # v2.115: orders of this client checked together
        "can_link": bool(user and can_link(user, o)),
        "can_choose_checkpoint": bool(user and base.has_role(user, "management")),  # v2.43 / v2.45.1
        "stages": stage_groups(rows),  # v2.34
        "items": [payment_out(p) | {"can_edit": bool(user and can_edit(user, o, p)),
                                    "checked": not (p.status == "pending" and p.bank_line_id is None),
                                    "part_label": parts.get(p.id, CHECKPOINTS[p.checkpoint]),
                                    "can_delete": bool(user and can_delete(user, o, p))} for p in rows],
        "missing": missing,  # v2.34.2: a stage the order has passed whose payment was deleted
    }


def payment_out(p: OrderPayment) -> dict:
    return {
        "id": p.id, "checkpoint": p.checkpoint, "checkpoint_label": CHECKPOINTS[p.checkpoint], "amount": p.amount,
        "mode": p.mode, "mode_label": MODES.get(p.mode, p.mode), "paid_on": p.paid_on, "reference": p.reference,
        "note": p.note, "status": p.status, "file_id": p.file_id,
        "approved_by": p.approved_by,  # v2.113
        "manual": bool(getattr(p, "manual", False)),  # v2.115: cash / manual entry without a screenshot
        "file_name": p.file.original_filename if p.file else None,
        "file_type": p.file.content_type if p.file else None,
        "added_by": p.added_by.full_name if p.added_by else "From old sale order", "added_at": p.added_at,
        "verified_by": (p.verified_by.full_name if p.verified_by
                        else "Bank statement" if p.status == "verified" and p.bank_status == "matched" else None),
        "verified_at": p.verified_at, "reject_reason": p.reject_reason,
        "bank_status": p.bank_status, "bank_checked_at": p.bank_checked_at,
        "no_proof": p.no_proof, "no_proof_reason": p.no_proof_reason,
        "proof_read_status": p.proof_read_status, "proof_read_ref": p.proof_read_ref,
        "ref_changed": bool(p.proof_read_ref and p.reference and p.proof_read_ref != "".join(ch for ch in p.reference.upper() if ch.isalnum())),
        "needs_check_to_count": needs_check_to_count(p),
    }


def _money(v: Decimal | None) -> str:
    return "—" if v is None else f"₹{v:,.2f}".replace(".00", "")


# ----------------------------------------------------------------------------- gates (called from the order steps)

def _waiting_manual(rows: list[OrderPayment]) -> str:
    """v2.115: ' A cash payment of ₹X is waiting …' when an unverified hand-entered payment is why a gate is closed."""
    w = [p for p in rows if getattr(p, "manual", False) and p.status == "pending"]
    if not w:
        return ""
    amt = sum((p.amount for p in w), Decimal("0"))
    return (f" A payment of {_money(amt)} entered by hand (cash / no screenshot) is waiting for the Boss or Accounts"
            " to verify it — it counts once verified.")




def require_attached_for_submit(db: Session, o: SalesOrder) -> None:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if o.pay_later:  # v2.37: credit order — no payment needed (the amount still is, for "Payment due")
        if not o.is_old and (o.amount_total is None or o.amount_total <= 0):
            raise ServiceError("Enter the order amount before submitting (Amount section).", field="amount_total")
        return
    if not o.is_old and (o.amount_total is None or o.amount_total <= 0):
        raise ServiceError("Enter the order amount before submitting (Amount section).", field="amount_total")
    rows = payments(db, o)
    if not satisfied(rows, o, "advance", verified_only=False):
        raise ServiceError("Attach the advance payment proof before submitting (Payments section)." + _waiting_manual(rows))


# v2.58 (Boss, 11 Dec 2026): payments are still verified, but verification no longer holds up any stage — the
# order moves on once the proof is attached. Only the bill waits: it needs the full amount verified (final payment).

def require_verified_advance(db: Session, o: SalesOrder) -> None:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if o.pay_later:  # v2.37: credit order — paid later
        return
    rows = payments(db, o)
    if not satisfied(rows, o, "advance", verified_only=False):  # v2.58: attached is enough
        raise ServiceError("No advance payment proof on this order yet. The salesperson must attach it." + _waiting_manual(rows))


def require_attached_second(db: Session, o: SalesOrder) -> None:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if o.pay_later or o.second_waived_at is not None:  # v2.37 credit order; v2.113 allowed by Boss / Lallan Sir
        return
    rows = payments(db, o)
    if not satisfied(rows, o, "second", verified_only=False):
        raise ServiceError("Attach the 2nd payment proof before approving for plate (Payments section), "
                           "or ask the Boss / Lallan Sir to allow it without one." + _waiting_manual(rows))


def require_verified_second(db: Session, o: SalesOrder) -> None:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if o.pay_later:  # v2.37: credit order — paid later
        return
    if o.second_waived_at is not None:  # v2.113: the Boss / Lallan Sir allowed it (client paid 50% at once)
        return
    rows = payments(db, o)
    if not satisfied(rows, o, "second", verified_only=False):  # v2.58: attached is enough
        raise ServiceError("No 2nd payment proof on this order yet." + _waiting_manual(rows))


def require_verified_final(db: Session, o: SalesOrder) -> None:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if o.pay_later:  # v2.37: credit order — paid later
        return
    rows = payments(db, o)
    if satisfied(rows, o, "final", verified_only=False):  # v2.58: the final proof attached is enough to dispatch
        return
    s = summary(db, o, rows=rows)
    if o.amount_total:
        raise ServiceError(f"Final payment needed before dispatch: balance {_money(s['balance'])} is unpaid."
                           + _waiting_manual(rows))
    raise ServiceError("Final payment proof needed before dispatch." + _waiting_manual(rows))


def after_packaging_completed(db: Session, user: User, o: SalesOrder) -> None:
    """Packaging is done: if the order isn't fully paid, ask the salesperson for the final payment."""
    if o.parent_id is not None:
        return  # v2.108: a part waits with its main order; the main order asks
    rows = payments(db, o)
    if satisfied(rows, o, "final", verified_only=False):
        return
    bal = summary(db, o, rows=rows)["balance"]
    base._notify(db, [o.salesperson_id], type="order.payment_needed",
                 title=f"Final payment needed — {o.order_code}: {o.customer_name}",
                 body=(f"Packed and ready. Collect the balance {_money(bal)} and attach the proof; dispatch waits for it."
                       if bal is not None else "Packed and ready. Attach the final payment proof; dispatch waits for it."),
                 order=o, actor=user)


# ----------------------------------------------------------------------------- add / check

async def add(db: Session, user: User, o: SalesOrder, upload: UploadFile | None, *, amount: Decimal, mode: str,
              paid_on: date, reference: str | None, note: str | None, ip: str | None,
              checkpoint: str | None = None, approved_by: str | None = None) -> OrderPayment:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if approved_by not in APPROVERS:  # v2.113
        raise ServiceError("Choose who approved this payment.", field="approved_by")
    if not can_add(user, o):
        raise ForbiddenError("Only the order's salesperson, management or the Boss can add payments.")
    if upload is None:
        raise ServiceError("Attach the payment proof (screenshot, receipt or cheque photo).", field="file")
    if amount is None or amount <= 0:
        raise ServiceError("Enter the amount received.", field="amount")
    if mode not in MODES:
        raise ServiceError("Choose how it was paid.", field="mode")
    from app.services.tasks import today

    if paid_on > today():
        raise ServiceError("The payment date can't be in the future.", field="paid_on")
    if paid_on < today() - timedelta(days=400):
        raise ServiceError("That payment date is too old.", field="paid_on")
    reference = (reference or "").strip()
    rows = payments(db, o)
    received = sum((p.amount for p in rows if p.status != "rejected"), Decimal("0"))
    # v2.49 (Boss, 8 Dec 2026): a payment may be more than the balance — the excess shows on the order
    original, stored, size, sha, ctype = await store_validated_upload(upload, base.order_dir(o.id))
    path = base.order_dir(o.id) / stored
    try:
        if ctype not in PROOF_TYPES:
            raise ServiceError("The proof must be a photo (JPG/PNG) or a PDF.", field="file")
        # v2.35: the UTR / reference / cheque number is read from the proof; the salesperson may correct it.
        # No number in the proof -> saved "without proof" (only the Boss / Accounts can verify it).
        read = {"status": None, "reference": None}
        without_ref = False
        if mode in ("upi", "bank", "card", "cheque"):
            from app.services import proof_reader
            from app.services.bank_reconcile import norm

            import asyncio

            read = await asyncio.to_thread(proof_reader.read, path.read_bytes(), ctype, sha)  # cached if just read
            if not reference and read.get("reference"):
                reference = read["reference"]
            if len(norm(reference)) < 6:
                if read["status"] == "failed":
                    raise ServiceError(f"{read.get('message') or 'The proof could not be read.'} Type the UTR / "
                                       "reference number (or cheque number) yourself.", field="reference")
                reference, without_ref = "", True
            if reference:
                used = db.execute(select(OrderPayment.reference, SalesOrder.order_code)
                                  .join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
                                  .where(OrderPayment.status != "rejected", OrderPayment.reference.is_not(None))).all()
                same = [code for ref, code in used if norm(ref) == norm(reference)]
                if same:
                    raise ServiceError(f"This reference number is already used on {same[0]}. One payment can't be "
                                       "used twice.", field="reference")
    except ServiceError:
        path.unlink(missing_ok=True)
        raise
    f = OrderFile(order_id=o.id, category="payment", original_filename=original, stored_filename=stored,
                  content_type=ctype, size_bytes=size, sha256=sha, uploaded_by_id=user.id)
    db.add(f)
    db.flush()
    cp = pick_checkpoint(user, rows, o, checkpoint)
    p = OrderPayment(order_id=o.id, checkpoint=cp, amount=amount, mode=mode, paid_on=paid_on,
                     reference=reference[:80] or None, note=(note or "").strip()[:1000] or None,
                     file_id=f.id, status="pending", added_by_id=user.id, added_at=utcnow(), approved_by=approved_by,
                     no_proof=without_ref, no_proof_reason=NO_REF_REASON if without_ref else None,
                     proof_read_status=read.get("status"), proof_read_ref=read.get("reference"))
    db.add(p)
    db.flush()
    from app.services.bank_reconcile import norm as _norm

    edited = bool(read.get("reference") and p.reference and _norm(read["reference"]) != _norm(p.reference))
    base._event(db, o, user, "order.payment_added", ip=ip,
                remarks=(NO_REF_REASON + " — the Boss or Accounts must verify it." if without_ref
                         else f"Reference changed by {user.full_name} (the proof shows {read['reference']})." if edited
                         else None),
                details={"checkpoint": CHECKPOINTS[cp], "amount": str(amount), "mode": MODES[mode],
                         "paid_on": paid_on.isoformat(), "reference": p.reference,
                         "read_from_proof": read.get("reference"), "without_reference": without_ref})
    from app.services.bank_reconcile import try_match

    if try_match(db, user, p):  # already in an uploaded bank statement: verified straight away
        return p
    base._notify(db, [u for u in verifiers(db) if u.id != user.id], type="order.payment_check",
                 title=f"Check payment — {o.order_code}: {_money(amount)} ({CHECKPOINTS[cp]})",
                 body=f"{o.customer_name} · {MODES[mode]} · added by {user.full_name}", order=o, actor=user)
    return p


# ----------------------------------------------------------------------------- v2.115: cash / manual payment

async def add_manual(db: Session, user: User, o: SalesOrder, upload: UploadFile | None, *, amount: Decimal, mode: str,
                     paid_on: date, reference: str | None, note: str | None, ip: str | None,
                     checkpoint: str | None = None, approved_by: str | None = None) -> OrderPayment:
    """Boss (1 Jan 2027): some clients pay cash, so there is no screenshot. Any salesperson enters the payment by hand
    (a receipt photo is optional). It waits for the Boss / Accounts to verify it, and counts only after that."""
    o = _root(o)
    if approved_by not in APPROVERS:
        raise ServiceError("Choose who approved this payment.", field="approved_by")
    if not can_add(user, o):
        raise ForbiddenError("Only the order's salesperson, management or the Boss can add payments.")
    if amount is None or amount <= 0:
        raise ServiceError("Enter the amount received.", field="amount")
    if mode not in MODES:
        raise ServiceError("Choose how it was paid.", field="mode")
    from app.services.tasks import today

    if paid_on > today():
        raise ServiceError("The payment date can't be in the future.", field="paid_on")
    if paid_on < today() - timedelta(days=400):
        raise ServiceError("That payment date is too old.", field="paid_on")
    note = " ".join((note or "").split())[:1000]
    if mode != "cash" and len(note) < 3:
        raise ServiceError("Write a note — why there is no screenshot for this payment.", field="note")
    reference = (reference or "").strip()[:80]
    if reference and mode in ("upi", "bank", "card", "cheque"):
        from app.services.bank_reconcile import norm

        used = db.execute(select(OrderPayment.reference, SalesOrder.order_code)
                          .join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
                          .where(OrderPayment.status != "rejected", OrderPayment.reference.is_not(None))).all()
        same = [code for ref, code in used if norm(ref) == norm(reference)]
        if same:
            raise ServiceError(f"This reference number is already used on {same[0]}. One payment can't be used twice.",
                               field="reference")
    file_id = None
    if upload is not None and (upload.filename or ""):
        original, stored, size, sha, ctype = await store_validated_upload(upload, base.order_dir(o.id))
        if ctype not in PROOF_TYPES:
            (base.order_dir(o.id) / stored).unlink(missing_ok=True)
            raise ServiceError("The receipt photo must be a photo (JPG/PNG) or a PDF.", field="file")
        f = OrderFile(order_id=o.id, category="payment", original_filename=original, stored_filename=stored,
                      content_type=ctype, size_bytes=size, sha256=sha, uploaded_by_id=user.id)
        db.add(f)
        db.flush()
        file_id = f.id
    rows = payments(db, o)
    cp = pick_checkpoint(user, rows, o, checkpoint)
    p = OrderPayment(order_id=o.id, checkpoint=cp, amount=amount, mode=mode, paid_on=paid_on,
                     reference=reference or None, note=note or None, file_id=file_id, status="pending",
                     added_by_id=user.id, added_at=utcnow(), approved_by=approved_by, manual=True)
    db.add(p)
    db.flush()
    base._event(db, o, user, "order.payment_added", ip=ip,
                remarks=f"Entered by hand ({MODES[mode]}, no screenshot) — counts once the Boss or Accounts verify it.",
                details={"checkpoint": CHECKPOINTS[cp], "amount": str(amount), "mode": MODES[mode],
                         "paid_on": paid_on.isoformat(), "reference": p.reference, "manual": True})
    base._notify(db, [u for u in verifiers(db) if u.id != user.id], type="order.payment_check",
                 title=f"Verify {MODES[mode].lower()} payment — {o.order_code}: {_money(amount)} ({CHECKPOINTS[cp]})",
                 body=f"{o.customer_name} · entered by hand by {user.full_name} (no screenshot) · approved by {approved_by}",
                 order=o, actor=user)
    return p


# ----------------------------------------------------------------------------- v2.14: edit / correct

def can_edit(user: User, o: SalesOrder, p: OrderPayment) -> bool:
    """v2.34.2 (agreed with the Boss): edit at every stage, to fix mistakes.
    Unchecked: the person who added it, the order's salesperson, the Boss / Accounts, management (Satish, Lallan).
    Checked (verified, bank-matched or rejected): the Boss, Accounts and the order's salesperson."""
    if p.status == "pending" and p.bank_line_id is None:
        return (p.added_by_id == user.id or o.salesperson_id == user.id or is_verifier(user)
                or base.has_role(user, "management"))
    return is_verifier(user) or o.salesperson_id == user.id


def can_delete(user: User, o: SalesOrder, p: OrderPayment) -> bool:
    """v2.34.2 (agreed with the Boss): delete a wrong entry, with a reason.
    Unchecked: the Boss and management (Satish, Lallan). Checked: the Boss, Accounts and the order's salesperson."""
    if p.status == "pending" and p.bank_line_id is None:
        return base.is_admin(user) or base.has_role(user, "management")
    return is_verifier(user) or o.salesperson_id == user.id


def delete(db: Session, user: User, payment_id: int, reason: str | None, *, ip: str | None) -> SalesOrder:
    """Remove a wrong payment entry. The timeline keeps what it was, who removed it and why. The proof file stays
    with the order's files. The order isn't moved back, but its stage's payment is needed again to move on."""
    p = db.get(OrderPayment, payment_id)
    o = base.get_order(db, user, p.order_id) if p is not None else None
    if p is None or o is None:
        raise NotFoundError("Payment not found.")
    if not can_delete(user, o, p):
        raise ForbiddenError("You can't delete this payment. Ask the Boss.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ServiceError("Write why this payment is being deleted.", field="reason")
    what = (f"{CHECKPOINTS[p.checkpoint]} {_money(p.amount)} · {MODES.get(p.mode, p.mode)} · "
            f"{p.paid_on.strftime('%d %b %Y')} · {STATUS_LABELS.get(p.status, p.status)}"
            + (f" · ref {p.reference}" if p.reference else ""))
    pid, status = p.id, p.status
    db.execute(text("SET LOCAL ct360.payment_delete = 'on'"))
    db.delete(p)
    db.flush()
    db.execute(text("SET LOCAL ct360.payment_delete = 'off'"))
    base._event(db, o, user, "order.payment_deleted", ip=ip, remarks=reason,
                changes=[{"field": "payment", "label": "Payment deleted", "old": what, "new": "deleted"}],
                details={"payment_id": pid, "status": status})
    if status != "pending":
        others = {o.salesperson_id} - {user.id}
        if others:
            base._notify(db, [u for u in [db.get(User, i) for i in others] if u], type="order.payment_deleted",
                         title=f"Payment deleted — {o.order_code}", body=f"{user.full_name}: {what} — {reason}",
                         order=o, actor=user)
    return o


def _check_details(db: Session, o: SalesOrder, p: OrderPayment | None, amount: Decimal, mode: str, paid_on: date,
                   reference: str) -> None:
    if amount is None or amount <= 0:
        raise ServiceError("Enter the amount received.", field="amount")
    if mode not in MODES:
        raise ServiceError("Choose how it was paid.", field="mode")
    from app.services.tasks import today

    if paid_on > today():
        raise ServiceError("The payment date can't be in the future.", field="paid_on")
    if paid_on < today() - timedelta(days=400):
        raise ServiceError("That payment date is too old.", field="paid_on")
    if mode in ("upi", "bank", "card", "cheque"):
        from app.services.bank_reconcile import norm

        if len(norm(reference)) < 6:
            if p is not None and p.no_proof and p.file_id is not None and not reference:
                return _check_balance(db, o, p, amount)  # v2.35: still without a reference number
            raise ServiceError("Enter the transaction reference: the 12-digit UPI Ref No. / UTR (or the cheque number). "
                               "It is matched with the bank statement.", field="reference")
        q = (select(OrderPayment.reference, SalesOrder.order_code)
             .join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
             .where(OrderPayment.status != "rejected", OrderPayment.reference.is_not(None)))
        if p is not None:
            q = q.where(OrderPayment.id != p.id)
        same = [code for ref, code in db.execute(q).all() if norm(ref) == norm(reference)]
        if same:
            raise ServiceError(f"This reference number is already used on {same[0]}. One payment can't be used twice.",
                               field="reference")
    _check_balance(db, o, p, amount)


def _check_balance(db: Session, o: SalesOrder, p: OrderPayment | None, amount: Decimal) -> None:
    """v2.49 (Boss, 8 Dec 2026): payments may add up to more than the order amount; the excess is shown."""
    return None


async def edit(db: Session, user: User, payment_id: int, upload: UploadFile | None, *, amount: Decimal, mode: str,
               paid_on: date, reference: str | None, note: str | None, reason: str | None,
               ip: str | None) -> OrderPayment:
    """Change a payment entry. Unchecked ones: the salesperson can fix mistakes. Checked ones (verified or
    confirmed by the bank): only the Boss / Accounts, as a correction with a reason. Old values stay on the
    order timeline; payments are never deleted."""
    p = db.get(OrderPayment, payment_id)
    o = base.get_order(db, user, p.order_id) if p is not None else None
    if p is None or o is None:
        raise NotFoundError("Payment not found.")
    if not can_edit(user, o, p):
        raise ForbiddenError("This payment has already been checked. Ask the Boss, Accounts or the salesperson.")
    unchecked = p.status == "pending" and p.bank_line_id is None
    reason = (reason or "").strip()
    if not unchecked and len(reason) < 3:
        raise ServiceError("Write why this checked payment is being corrected.", field="reason")
    reference = (reference or "").strip()
    _check_details(db, o, p, amount, mode, paid_on, reference)
    # v2.34.2: bank-matched payments can be corrected too; if the amount or reference changes, the bank match is
    # undone (that bank line goes back to unmatched) and the payment is checked again
    unmatch = p.bank_line_id is not None and (amount != p.amount or (reference[:80] or None) != p.reference)
    if p.no_proof and p.file_id is not None and reference:
        # v2.35: a reference number was added to a proof that had none
        p.no_proof, p.no_proof_reason = False, None
    new = {"amount": amount, "mode": mode, "paid_on": paid_on, "reference": reference[:80] or None,
           "note": (note or "").strip()[:1000] or None}
    labels = {"amount": "Amount", "mode": "Mode", "paid_on": "Payment date", "reference": "Reference", "note": "Note"}
    show = {"amount": _money, "mode": lambda m: MODES.get(m, m), "paid_on": lambda d: d.strftime("%d %b %Y")}
    changes = [{"field": k, "label": labels[k], "old": show.get(k, str)(getattr(p, k)) if getattr(p, k) is not None else "—",
                "new": show.get(k, str)(v) if v is not None else "—"}
               for k, v in new.items() if getattr(p, k) != v]
    f = None
    if upload is not None:
        original, stored, size, sha, ctype = await store_validated_upload(upload, base.order_dir(o.id))
        if ctype not in PROOF_TYPES:
            (base.order_dir(o.id) / stored).unlink(missing_ok=True)
            raise ServiceError("The proof must be a photo (JPG/PNG) or a PDF.", field="file")
        f = OrderFile(order_id=o.id, category="payment", original_filename=original, stored_filename=stored,
                      content_type=ctype, size_bytes=size, sha256=sha, uploaded_by_id=user.id)
        db.add(f)
        db.flush()
        changes.append({"field": "file", "label": "Proof", "old": "previous file (kept)", "new": original})
    if not changes:
        raise ServiceError("Nothing was changed.")
    if not unchecked:
        db.execute(text("SET LOCAL ct360.payment_correction = 'on'"))
    for k, v in new.items():
        setattr(p, k, v)
    if f is not None:
        p.file_id = f.id
    if unmatch:
        from app.models import BankLine

        line = db.get(BankLine, p.bank_line_id)
        if line is not None:
            line.payment_id, line.matched_at = None, None
        p.bank_line_id = None
        changes.append({"field": "bank", "label": "Bank match", "old": "matched", "new": "undone (details changed)"})
    money_changed = any(c["field"] in ("amount", "reference", "file") for c in changes)
    if not unchecked and p.status != "pending" and (not is_verifier(user) or p.status == "rejected") and money_changed:
        # a salesperson changing a checked payment's money, or anyone fixing a rejected one: check it again
        changes.append({"field": "status", "label": "Check", "old": STATUS_LABELS.get(p.status, p.status),
                        "new": "Waiting for check again"})
        p.status, p.verified_by_id, p.verified_at, p.reject_reason = "pending", None, None, None
    if unchecked or p.status == "pending":  # check it against the bank again
        p.bank_status, p.bank_checked_at, p.bank_flag_notified_at = None, None, None
    db.flush()
    if not unchecked:
        db.execute(text("SET LOCAL ct360.payment_correction = 'off'"))
    base._event(db, o, user, "order.payment_edited" if unchecked else "order.payment_corrected", ip=ip,
                remarks=reason or None, changes=changes,
                details={"checkpoint": CHECKPOINTS[p.checkpoint], "payment_id": p.id})
    if unchecked or p.status == "pending":
        from app.services.bank_reconcile import try_match

        try_match(db, user, p)
    elif o.salesperson_id != user.id:
        sp = db.get(User, o.salesperson_id)
        if sp:
            base._notify(db, [sp], type="order.payment_corrected",
                         title=f"Payment corrected — {o.order_code}",
                         body=f"{user.full_name}: {reason}", order=o, actor=user)
    return p


def check(db: Session, user: User, payment_id: int, *, verify: bool, reason: str | None, ip: str | None) -> OrderPayment:
    if not is_verifier(user):
        raise ForbiddenError("Only the Boss, Satish Sir, Lalan Sir or Accounts can check payments.")
    p = db.get(OrderPayment, payment_id)
    if p is None:
        raise NotFoundError("Payment not found.")
    if p.status != "pending":
        raise ServiceError("This payment has already been checked.")
    o = db.get(SalesOrder, p.order_id)
    reason = (reason or "").strip()
    if not verify and len(reason) < 3:
        raise ServiceError("Write why the proof is rejected.", field="reason")
    p.status = "verified" if verify else "rejected"
    p.verified_by_id, p.verified_at = user.id, utcnow()
    p.reject_reason = None if verify else reason[:1000]
    db.flush()
    base._event(db, o, user, "order.payment_verified" if verify else "order.payment_rejected", ip=ip,
                remarks=None if verify else reason,
                details={"checkpoint": CHECKPOINTS[p.checkpoint], "amount": str(p.amount)})
    who = {o.salesperson_id, p.added_by_id} - {None, user.id}
    if verify:
        base._notify(db, list(who), type="order.payment_verified",
                     title=f"Payment verified — {o.order_code}: {_money(p.amount)}",
                     body=f"{CHECKPOINTS[p.checkpoint]} for {o.customer_name}", order=o, actor=user)
        _unlock_notices(db, user, o)
    else:
        base._notify(db, list(who), type="order.payment_rejected",
                     title=f"Payment proof rejected — {o.order_code}",
                     body=f"{_money(p.amount)}: {reason}. Attach a correct proof.", order=o, actor=user)
    return p


def _unlock_notices(db: Session, user: User, o: SalesOrder) -> None:
    """A verified payment may let the next team start: tell them."""
    if o.order_type == "digital":  # v2.54: Digital Marketing — completed once billed and fully paid
        from app.services import dm_services

        dm_services.maybe_complete(db, user, o)
        return
    rows = payments(db, o)
    if o.stage == "management" and not o.is_old and satisfied(rows, o, "advance", verified_only=True):
        from app.services import designer_assign  # v2.29: verified advance → straight to a present designer

        designer_assign.route(db, user, o)
    elif o.stage == "management" and satisfied(rows, o, "advance", verified_only=True):
        base._notify(db, base.people_with_role(db, "management"), type="order.payment_ready",
                     title=f"Advance verified — {o.order_code} can be approved", body=o.customer_name, order=o, actor=user)
    elif o.stage == "plate" and satisfied(rows, o, "second", verified_only=True):
        from app.services.order_production import plate_reviewers

        base._notify(db, plate_reviewers(db), type="order.payment_ready",
                     title=f"2nd payment verified — plate can start: {o.order_code}", body=o.customer_name,
                     order=o, actor=user)
    elif (o.stage == "packaging" and o.packaging_status == "completed"
          and satisfied(rows, o, "final", verified_only=True)):
        base._notify(db, base.people_with_role(db, "packaging_incharge"), type="order.payment_ready",
                     title=f"Final payment verified — approve dispatch: {o.order_code}", body=o.customer_name,
                     order=o, actor=user)


# ----------------------------------------------------------------------------- dashboard lists

def to_check(db: Session, user: User) -> list[dict]:
    if not is_verifier(user):
        return []
    rows = db.scalars(select(OrderPayment).where(OrderPayment.status == "pending")
                      .options(selectinload(OrderPayment.file), selectinload(OrderPayment.added_by))
                      .order_by(OrderPayment.added_at).limit(100)).all()
    orders = {o.id: o for o in db.scalars(select(SalesOrder).where(SalesOrder.id.in_([p.order_id for p in rows])))} if rows else {}
    out = []
    for p in rows:
        o = orders.get(p.order_id)
        if o:
            out.append({**payment_out(p), "order_id": o.id, "order_code": o.order_code,
                        "customer_name": o.customer_name, "order_amount": o.amount_total})
    return out


def needed(db: Session, user: User) -> list[dict]:
    """The salesperson's orders waiting for a payment proof from them (or with a rejected proof)."""
    stmt = select(SalesOrder).where(SalesOrder.stage.in_(("sales", "management", "sales_review", "packaging")), SalesOrder.parent_id.is_(None))
    if not base.is_admin(user):
        stmt = stmt.where(SalesOrder.salesperson_id == user.id)
    out = []
    for o in db.scalars(stmt.order_by(SalesOrder.updated_at.desc()).limit(200)):
        if o.stage == "sales" and o.stage_status == "draft":
            continue
        rows = payments(db, o)
        s = summary(db, o, rows=rows)
        rejected = [p for p in rows if p.status == "rejected"]
        if s["needed"] or (rejected and not s["checkpoints"][_cp_for_stage(o)]["attached"]):
            out.append({"order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
                        "needed": s["needed"] or _cp_for_stage(o),
                        "label": CHECKPOINTS[s["needed"] or _cp_for_stage(o)],
                        "balance": s["balance"], "rejected": bool(rejected)})
    return out[:50]


def _cp_for_stage(o: SalesOrder) -> str:
    return "advance" if o.stage in ADVANCE_STAGES else "second" if o.stage in SECOND_STAGES else "final"



# ----------------------------------------------------------------------------- v2.26: payments to verify

def to_verify(db: Session, user: User) -> list[dict]:
    """Every payment still waiting for a check (oldest first), for the Boss and Accounts."""
    from zoneinfo import ZoneInfo

    from sqlalchemy.orm import selectinload

    from app.services.tasks import today

    if not is_verifier(user):
        raise ForbiddenError("Only the Boss or Accounts can see payments to verify.")
    rows = db.execute(
        select(OrderPayment, SalesOrder)
        .join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
        .options(selectinload(OrderPayment.file), selectinload(OrderPayment.added_by),
                 selectinload(SalesOrder.salesperson))
        .where(OrderPayment.status == "pending", SalesOrder.stage != "cancelled")
        .order_by(OrderPayment.paid_on, OrderPayment.id)
    ).all()
    now = today()
    out = []
    for p, o in rows:
        added = p.added_at.astimezone(ZoneInfo("Asia/Kolkata")).date() if p.added_at else p.paid_on
        out.append({**payment_out(p), "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
                    "salesperson": o.salesperson.full_name if o.salesperson else None,
                    "stage_label": base.STAGES.get(o.stage, o.stage),
                    "days_waiting": max(0, (now - added).days)})
    return out



def checked_list(db: Session, user: User, start: date, end: date) -> dict:
    """v2.47: payments verified or rejected between two days (India time) — the Verified tab, for the Boss and Accounts.
    A payment matched by a bank statement counts on the day it was matched."""
    from zoneinfo import ZoneInfo

    from sqlalchemy import func as F
    from sqlalchemy.orm import selectinload

    if not is_verifier(user):
        raise ForbiddenError("Only the Boss or Accounts can see verified payments.")
    if end < start:
        raise ServiceError("The end date is before the start date.", field="end")
    if (end - start).days > 400:
        raise ServiceError("Choose up to about a year at a time.", field="start")
    when = F.coalesce(OrderPayment.verified_at, OrderPayment.bank_checked_at)
    day = F.date(F.timezone("Asia/Kolkata", when))
    rows = db.execute(
        select(OrderPayment, SalesOrder)
        .join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
        .options(selectinload(OrderPayment.file), selectinload(OrderPayment.added_by),
                 selectinload(OrderPayment.verified_by), selectinload(SalesOrder.salesperson))
        .where(OrderPayment.status.in_(("verified", "rejected")), when.is_not(None), day >= start, day <= end)
        .order_by(when.desc(), OrderPayment.id.desc())
    ).all()
    ist = ZoneInfo("Asia/Kolkata")
    out, by_mode = [], {}
    total_ok, n_ok, total_rej, n_rej = Decimal("0"), 0, Decimal("0"), 0
    for p, o in rows:
        at = p.verified_at or p.bank_checked_at
        out.append({**payment_out(p), "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
                    "salesperson": o.salesperson.full_name if o.salesperson else None,
                    "stage_label": base.STAGES.get(o.stage, o.stage),
                    "checked_at": at.astimezone(ist).isoformat() if at else None})
        if p.status == "verified":
            total_ok += p.amount
            n_ok += 1
            m = MODES.get(p.mode, p.mode)
            by_mode[m] = by_mode.get(m, Decimal("0")) + p.amount
        else:
            total_rej += p.amount
            n_rej += 1
    return {"rows": out, "start": start, "end": end,
            "totals": {"verified_count": n_ok, "verified_amount": total_ok, "rejected_count": n_rej,
                       "rejected_amount": total_rej,
                       "by_mode": [{"mode": k, "amount": v} for k, v in sorted(by_mode.items(), key=lambda kv: -kv[1])]}}


def checked_excel(db: Session, user: User, start: date, end: date) -> tuple[bytes, str]:
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    d = checked_list(db, user, start, end)
    wb = Workbook()
    ws = wb.active
    ws.title = "Verified payments"
    period = start.strftime("%d %b %Y") + ("" if start == end else f" to {end.strftime('%d %b %Y')}")
    ws.append([f"Payments checked: {period}"])
    ws["A1"].font = Font(bold=True, size=13)
    t = d["totals"]
    ws.append([f"Verified: {t['verified_count']} · ₹{t['verified_amount']:,.2f}    "
               f"Rejected: {t['rejected_count']} · ₹{t['rejected_amount']:,.2f}"])
    ws.append([])
    head = ["Checked at", "Result", "Order", "Party", "Salesperson", "Payment", "Amount", "Mode", "UTR / reference",
            "Paid on", "Added by", "Checked by", "Reject reason"]
    ws.append(head)
    for c in ws[4]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1E3A8A")
    for r in d["rows"]:
        ws.append([(r["checked_at"] or "")[:16].replace("T", " "), "Verified" if r["status"] == "verified" else "Rejected",
                   r["order_code"], r["customer_name"], r["salesperson"] or "", r["checkpoint_label"], float(r["amount"]),
                   r["mode_label"], r["reference"] or "", r["paid_on"].isoformat() if r["paid_on"] else "", r["added_by"],
                   r["verified_by"] or "", r["reject_reason"] or ""])
        ws.cell(ws.max_row, 7).number_format = "#,##0.00"
    for col, w in zip("ABCDEFGHIJKLM", (17, 10, 14, 28, 18, 14, 12, 12, 22, 12, 18, 18, 30)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A5"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue(), f"Payments checked {start.isoformat()}" + ("" if start == end else f" to {end.isoformat()}") + ".xlsx"


# ----------------------------------------------------------------------------- v2.27: payment without proof (temporary)

NO_PROOF_KEY = "payments_without_proof"


def no_proof_enabled(db: Session) -> bool:
    from app.models import AppSetting

    row = db.get(AppSetting, NO_PROOF_KEY)
    return bool(row and (row.value or {}).get("enabled"))


def set_no_proof_enabled(db: Session, user: User, enabled: bool, *, ip: str | None) -> bool:
    from app.models import AppSetting
    from app.services.activity import log_activity

    if not base.is_admin(user):
        raise ForbiddenError("Only the Boss can change this.")
    row = db.get(AppSetting, NO_PROOF_KEY)
    if row is None:
        row = AppSetting(key=NO_PROOF_KEY, value={})
        db.add(row)
    row.value = {"enabled": bool(enabled)}
    row.updated_by_id = user.id
    log_activity(db, actor_id=user.id, action="settings.payments_without_proof", entity_type="user", entity_id=user.id,
                 details={"enabled": bool(enabled)}, ip_address=ip)
    db.flush()
    return bool(enabled)


def can_add_no_proof(db: Session, user: User, o: SalesOrder) -> bool:
    """The Boss, Satish and Lallan (management), while the option is switched on."""
    o = _root(o)  # v2.108: a part uses its main order's payments
    return (o.stage not in ("completed", "cancelled") and base.has_role(user, "management")
            and no_proof_enabled(db))


def add_without_proof(db: Session, user: User, o: SalesOrder, *, amount: Decimal, mode: str, paid_on: date,
                      reference: str | None, reason: str, ip: str | None,
                      checkpoint: str | None = None) -> OrderPayment:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if not no_proof_enabled(db):
        raise ForbiddenError("Payments without proof are switched off. Attach a proof instead.")
    if not can_add_no_proof(db, user, o):
        raise ForbiddenError("Only the Boss, Satish Sir and Lallan Sir can record a payment without proof.")
    reason = " ".join((reason or "").split())[:500]
    if len(reason) < 3:
        raise ServiceError("Write why there is no proof.", field="reason")
    if amount is None or amount <= 0:
        raise ServiceError("Enter the amount received.", field="amount")
    if mode not in MODES:
        raise ServiceError("Choose how it was paid.", field="mode")
    from app.services.tasks import today

    if paid_on > today():
        raise ServiceError("The payment date can't be in the future.", field="paid_on")
    rows = payments(db, o)
    received = sum((p.amount for p in rows if p.status != "rejected"), Decimal("0"))
    cp = pick_checkpoint(user, rows, o, checkpoint)
    now = utcnow()
    p = OrderPayment(order_id=o.id, checkpoint=cp, amount=amount, mode=mode, paid_on=paid_on,
                     reference=(reference or "").strip()[:80] or None, note=None, file_id=None, status="verified",
                     added_by_id=user.id, added_at=now, verified_by_id=user.id, verified_at=now,
                     no_proof=True, no_proof_reason=reason)
    db.add(p)
    db.flush()
    base._event(db, o, user, "order.payment_no_proof", ip=ip, remarks=f"No proof: {reason}",
                details={"checkpoint": CHECKPOINTS[cp], "amount": str(amount), "mode": MODES[mode],
                         "paid_on": paid_on.isoformat(), "warning": "Payment passed without proof"})
    who = {o.salesperson_id} - {None, user.id}
    if who:
        base._notify(db, list(who), type="order.payment_verified",
                     title=f"Payment recorded without proof — {o.order_code}: {_money(amount)}",
                     body=f"By {user.full_name}: {reason}", order=o, actor=user)
    _unlock_notices(db, user, o)
    return p


# ----------------------------------------------------------------------------- v2.37: credit orders (payment later)

def can_set_pay_later(user: User, o: SalesOrder) -> bool:
    """Only the Boss, Satish Sir and Lallan Sir (management) decide."""
    o = _root(o)  # v2.108: a part uses its main order's payments
    return o.stage != "cancelled" and (base.is_admin(user) or base.has_role(user, "management"))


def set_pay_later(db: Session, user: User, o: SalesOrder, on: bool, reason: str | None, *, ip: str | None) -> SalesOrder:
    o = _root(o)  # v2.108: a part uses its main order's payments
    if not can_set_pay_later(user, o):
        raise ForbiddenError("Only the Boss, Satish Sir and Lallan Sir can make an order a credit order.")
    if bool(o.pay_later) == on:
        return o
    reason = (reason or "").strip()[:500] or None
    o.pay_later = on
    o.pay_later_reason, o.pay_later_by_id, o.pay_later_at = (reason, user.id, utcnow()) if on else (None, None, None)
    from app.services.order_parts import sync_parts

    sync_parts(db, o)  # v2.108
    base._event(db, o, user, "order.pay_later_on" if on else "order.pay_later_off", remarks=reason, ip=ip,
                changes=[{"field": "pay_later", "label": "Payment", "old": "normal" if on else "later (credit)",
                          "new": "later (credit)" if on else "normal"}])
    db.flush()
    if on and o.stage == "management" and o.designer_id is None:
        from app.services import designer_assign

        designer_assign.route(db, user, o)  # waiting only for the payment: give it to a designer now
    return o


def due_amount(db: Session, o: SalesOrder) -> Decimal | None:
    """What a credit order still owes (payments added and not rejected count as received)."""
    o = _root(o)  # v2.108: a part uses its main order's payments
    if not o.pay_later or o.amount_total is None or o.amount_total <= 0:
        return None
    received = sum((p.amount for p in payments(db, o) if p.status != "rejected"), Decimal("0"))
    left = o.amount_total - received
    return left if left > 0 else Decimal("0")
