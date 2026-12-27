"""v2.96 (Boss, 27 Dec 2026): transport / courier charges entered at dispatch, split by the order's delivery charges.

* Client side  -> the client bears it all; the client paid the transporter (automatic).
* 100% OFF     -> we bear it all; we paid the transporter (automatic).
* 50% OFF      -> half each; dispatch chooses who paid the transporter.
Whoever paid more than their share is owed the difference: "we pay the client ₹400" or "the client pays us ₹400".
Settled once with date / mode / reference. Compulsory when an order is marked dispatched; older orders can be
filled in later.
"""
from __future__ import annotations

import io
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.services.errors import ForbiddenError, ServiceError
from app.models import SalesOrder, User
from app.services import orders as base

SHARE_US = {"50_off": Decimal("0.5"), "100_off": Decimal("1"), "client_side": Decimal("0")}
DC_LABEL = {"50_off": "50% OFF", "100_off": "100% OFF (we pay)", "client_side": "Client side"}
PAID_BY = {"client": "Client paid the transporter", "us": "We paid the transporter"}
MODES = ("upi", "bank", "cash", "adjusted", "other")
MODE_LABEL = {"upi": "UPI", "bank": "Bank transfer", "cash": "Cash", "adjusted": "Adjusted in next order",
              "other": "Other"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _money(v: Decimal) -> Decimal:
    return v.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def can_enter(user: User, o: SalesOrder) -> bool:
    return (o.stage in ("dispatch", "completed") and o.order_type != "digital"
            and (base.is_admin(user) or base.has_role(user, "dispatch") or base.has_role(user, "management")
                 or base.has_role(user, "accounts")))


def can_settle(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "management") or base.has_role(user, "accounts")


def can_see_register(user: User) -> bool:
    return can_settle(user) or base.has_role(user, "dispatch")


def auto_paid_by(dc: str | None) -> str | None:
    return {"client_side": "client", "100_off": "us"}.get(dc or "")


def split(o: SalesOrder) -> dict:
    """Who bears what and who owes whom for this order."""
    amt = o.freight_amount
    dc = o.delivery_charges
    out = {"amount": amt, "delivery_charges": dc, "delivery_charges_label": DC_LABEL.get(dc or ""),
           "paid_by": o.freight_paid_by, "paid_by_label": PAID_BY.get(o.freight_paid_by or ""),
           "our_share": None, "client_share": None, "direction": None, "balance": Decimal("0"), "balance_label": None,
           "settled": o.freight_settled_at is not None, "settled_on": o.freight_settled_on,
           "settle_mode": MODE_LABEL.get(o.freight_settle_mode or ""), "settle_ref": o.freight_settle_ref,
           "settle_note": o.freight_settle_note, "entered_at": o.freight_entered_at}
    if amt is None or dc not in SHARE_US:
        return out
    ours = _money(amt * SHARE_US[dc])
    theirs = _money(amt - ours)
    out.update(our_share=ours, client_share=theirs)
    if o.freight_paid_by == "client" and ours > 0:
        out.update(direction="we_pay_client", balance=ours, balance_label=f"We pay the client ₹{ours:,.2f}")
    elif o.freight_paid_by == "us" and theirs > 0:
        out.update(direction="client_pays_us", balance=theirs, balance_label=f"Client pays us ₹{theirs:,.2f}")
    else:
        out.update(direction="none", balance_label="Nothing due")
    return out


def apply_freight(db: Session, user: User, o: SalesOrder, *, amount, paid_by: str | None, dc: str | None,
                  ip: str | None, check_perm: bool = True) -> bool:
    """Set / correct the freight of an order. Returns True when something changed."""
    if check_perm and not can_enter(user, o):
        raise ForbiddenError("Only dispatch, management, accounts or the Boss can enter transport charges, "
                             "for dispatched printing orders.")
    if o.freight_settled_at is not None:
        raise ServiceError("This order's transport charges are already settled. Undo the settlement first (Boss).")
    if dc is not None:
        if dc not in SHARE_US:
            raise ServiceError("Choose the delivery charges: 50% OFF, 100% OFF or Client side.", field="delivery_charges")
    dc = dc or o.delivery_charges
    if dc not in SHARE_US:
        raise ServiceError("This order has no Delivery charges yet — choose 50% OFF, 100% OFF or Client side.",
                           field="delivery_charges")
    try:
        amt = _money(Decimal(str(amount)))
    except Exception:  # noqa: BLE001
        raise ServiceError("Enter the transport / courier charges in ₹ (0 for self pickup).", field="freight_amount") from None
    if amt < 0 or amt > Decimal("1000000"):
        raise ServiceError("Enter a valid transport / courier amount.", field="freight_amount")
    pb = auto_paid_by(dc)
    if pb is None:  # 50% OFF: dispatch chooses
        if paid_by not in PAID_BY:
            raise ServiceError("50% OFF: choose who paid the transporter — the client (to-pay) or us.",
                               field="freight_paid_by")
        pb = paid_by
    before = split(o)
    changes = []
    if dc != o.delivery_charges:
        changes.append({"field": "delivery_charges", "label": "Delivery charges",
                        "old": DC_LABEL.get(o.delivery_charges or "", "—"), "new": DC_LABEL[dc]})
        o.delivery_charges = dc
    if o.freight_amount is None or _money(o.freight_amount) != amt:
        changes.append({"field": "freight_amount", "label": "Transport / courier charges",
                        "old": f"₹{o.freight_amount:,.2f}" if o.freight_amount is not None else "—", "new": f"₹{amt:,.2f}"})
        o.freight_amount = amt
    if pb != o.freight_paid_by:
        changes.append({"field": "freight_paid_by", "label": "Transporter paid by",
                        "old": PAID_BY.get(o.freight_paid_by or "", "—"), "new": PAID_BY[pb]})
        o.freight_paid_by = pb
    if not changes:
        return False
    o.freight_entered_by_id, o.freight_entered_at = user.id, _now()
    after = split(o)
    base._event(db, o, user, "order.freight", changes=changes, ip=ip,
                remarks=after["balance_label"] if after["balance_label"] != before.get("balance_label") else None,
                details={"amount": str(amt), "delivery_charges": dc, "paid_by": pb, "balance": str(after["balance"]),
                         "direction": after["direction"]})
    return True


def settle(db: Session, user: User, o: SalesOrder, *, settled_on: date | None, mode: str, ref: str | None,
           note: str | None, ip: str | None) -> None:
    if not can_settle(user):
        raise ForbiddenError("Only accounts, management or the Boss can settle transport charges.")
    sp = split(o)
    if o.freight_settled_at is not None:
        raise ServiceError("Already settled.")
    if not sp["balance"] or sp["direction"] not in ("we_pay_client", "client_pays_us"):
        raise ServiceError("Nothing is due on this order's transport charges.")
    if mode not in MODES:
        raise ServiceError("Choose how it was settled.", field="mode")
    day = settled_on or base_today()
    if day > base_today():
        raise ServiceError("The settlement date can't be in the future.", field="settled_on")
    o.freight_settled_at, o.freight_settled_by_id, o.freight_settled_on = _now(), user.id, day
    o.freight_settle_mode = mode
    o.freight_settle_ref = (ref or "").strip()[:120] or None
    o.freight_settle_note = (note or "").strip()[:1000] or None
    what = "Paid to the client" if sp["direction"] == "we_pay_client" else "Received from the client"
    base._event(db, o, user, "order.freight_settled", ip=ip,
                remarks=f"{what}: ₹{sp['balance']:,.2f} · {MODE_LABEL[mode]}" + (f" · {o.freight_settle_ref}" if o.freight_settle_ref else ""),
                details={"amount": str(sp["balance"]), "direction": sp["direction"], "mode": mode,
                         "settled_on": day.isoformat()})


def undo_settle(db: Session, user: User, o: SalesOrder, *, reason: str, ip: str | None) -> None:
    if not base.is_admin(user):
        raise ForbiddenError("Only the Boss can undo a settlement.")
    if o.freight_settled_at is None:
        raise ServiceError("This isn't settled.")
    if len((reason or "").strip()) < 3:
        raise ServiceError("Write why the settlement is undone.", field="reason")
    o.freight_settled_at = o.freight_settled_by_id = o.freight_settled_on = None
    o.freight_settle_mode = o.freight_settle_ref = o.freight_settle_note = None
    base._event(db, o, user, "order.freight_unsettled", remarks=reason.strip(), ip=ip)


def base_today() -> date:
    from app.services.tasks import today

    return today()


def register(db: Session, user: User, *, start: date | None, end: date | None, status: str | None,
             q: str | None) -> dict:
    """The freight register: dispatched orders with transport charges, and per-client totals."""
    if not can_see_register(user):
        raise ForbiddenError("Only dispatch, accounts, management or the Boss can see the freight register.")
    stmt = select(SalesOrder).where(SalesOrder.freight_amount.is_not(None))
    if start:
        stmt = stmt.where(SalesOrder.dispatch_date >= start)
    if end:
        stmt = stmt.where(SalesOrder.dispatch_date <= end)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(SalesOrder.order_code.ilike(like), SalesOrder.customer_name.ilike(like),
                              SalesOrder.customer_company.ilike(like), SalesOrder.transporter.ilike(like),
                              SalesOrder.lr_number.ilike(like)))
    rows, clients = [], {}
    tot = {"freight": Decimal("0"), "ours": Decimal("0"), "we_owe": Decimal("0"), "they_owe": Decimal("0"),
           "settled": Decimal("0")}
    area = "admin" if base.is_admin(user) else "employee"
    for o in db.scalars(stmt.order_by(SalesOrder.dispatch_date.desc().nulls_last(), SalesOrder.id.desc())):
        sp = split(o)
        pending = bool(sp["balance"]) and not sp["settled"]
        st = "pending" if pending else ("settled" if sp["settled"] else "nothing_due")
        if status and status != st:
            continue
        rows.append({
            "order_id": o.id, "order_code": o.order_code, "customer": o.customer_name, "company": o.customer_company,
            "phone": o.customer_phone, "dispatch_date": o.dispatch_date, "transporter": o.transporter,
            "lr_number": o.lr_number, "status": st, "link": f"/{area}/orders/{o.id}",
            **{k: sp[k] for k in ("amount", "delivery_charges_label", "paid_by", "paid_by_label", "our_share",
                                  "client_share", "direction", "balance", "balance_label", "settled_on",
                                  "settle_mode", "settle_ref")},
        })
        tot["freight"] += sp["amount"] or 0
        tot["ours"] += sp["our_share"] or 0
        if pending and sp["direction"] == "we_pay_client":
            tot["we_owe"] += sp["balance"]
        elif pending and sp["direction"] == "client_pays_us":
            tot["they_owe"] += sp["balance"]
        elif sp["settled"]:
            tot["settled"] += sp["balance"]
        if pending:
            key = (o.customer_phone or "").strip() or o.customer_name.strip().lower()
            c = clients.setdefault(key, {"customer": o.customer_name, "phone": o.customer_phone, "we_owe": Decimal("0"),
                                         "they_owe": Decimal("0"), "orders": 0})
            c["orders"] += 1
            c["we_owe" if sp["direction"] == "we_pay_client" else "they_owe"] += sp["balance"]
    client_rows = sorted(clients.values(), key=lambda c: -(c["we_owe"] + c["they_owe"]))
    return {"rows": rows, "clients": client_rows, "totals": tot,
            "can_settle": can_settle(user), "modes": [{"key": k, "label": MODE_LABEL[k]} for k in MODES]}


def register_xlsx(db: Session, user: User, **kw) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    data = register(db, user, **kw)
    wb = Workbook()
    ws = wb.active
    ws.title = "Freight"
    head = ["Dispatch date", "Order", "Client", "Phone", "Transporter", "LR no.", "Freight ₹", "Delivery charges",
            "Paid by", "Our share ₹", "Client share ₹", "Balance", "Amount ₹", "Status", "Settled on", "Mode", "Reference"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in data["rows"]:
        ws.append([r["dispatch_date"], r["order_code"], r["customer"], r["phone"], r["transporter"], r["lr_number"],
                   float(r["amount"] or 0), r["delivery_charges_label"], r["paid_by_label"],
                   float(r["our_share"] or 0), float(r["client_share"] or 0), r["balance_label"],
                   float(r["balance"] or 0), {"pending": "Pending", "settled": "Settled", "nothing_due": "Nothing due"}[r["status"]],
                   r["settled_on"], r["settle_mode"], r["settle_ref"]])
    ws2 = wb.create_sheet("Client totals (pending)")
    ws2.append(["Client", "Phone", "Orders", "We owe client ₹", "Client owes us ₹"])
    for c in ws2[1]:
        c.font = Font(bold=True)
    for c in data["clients"]:
        ws2.append([c["customer"], c["phone"], c["orders"], float(c["we_owe"]), float(c["they_owe"])])
    for sheet in (ws, ws2):
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(40, max(10, max(len(str(x.value or "")) for x in col) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
