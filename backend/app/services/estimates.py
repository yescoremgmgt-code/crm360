"""v2.12: estimates (quotations) for customers.

v2.55 (9 Dec 2026): GST like sales orders — Inclusive / Exclusive of tax, a GST rate per product (0 / 5 / 18), the
client's GSTIN. The discount comes off before GST. The PDF splits GST like a bill: CGST + SGST for a client in the
seller's state (Punjab), IGST for other states. Older estimates (no tax mode) stay as they were, without GST.

- A salesperson makes an estimate for a customer with one or more products, sends its PDF on WhatsApp or by
  email, and marks it Sent → Accepted / Rejected. It is valid for 10 days by default (changeable); after that
  an open estimate shows as Expired.
- When the customer agrees, "Make sales order" creates a draft sales order with the customer and products
  filled in; the salesperson then attaches the advance proof and submits it as usual.
- Salespeople see their own estimates; the Boss and management see everyone's.
"""
from __future__ import annotations

import io
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from xml.sax.saxutils import escape

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, object_session, selectinload

from app.models import BillingProfile, Estimate, EstimateItem, User
from app.services import order_items
from app.services import orders as order_svc
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

STATUSES = {"draft": "Draft", "sent": "Sent", "accepted": "Accepted", "rejected": "Rejected", "expired": "Expired"}
DEFAULT_VALID_DAYS = 10
ZERO = Decimal("0")
CENT = Decimal("0.01")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today() -> date:
    from app.services.tasks import today as t

    return t()


# ----------------------------------------------------------------------------- permissions

def can_create(user: User) -> bool:
    return order_svc.has_role(user, "salesperson") or order_svc.has_role(user, "management")


def sees_all(user: User) -> bool:
    return order_svc.is_admin(user) or order_svc.has_role(user, "management")


def can_view(user: User, e: Estimate) -> bool:
    return sees_all(user) or e.salesperson_id == user.id


def can_edit(user: User, e: Estimate) -> bool:
    return can_view(user, e) and e.order_id is None


def shown_status(e: Estimate, on: date | None = None) -> str:
    if e.status in ("draft", "sent") and e.valid_until < (on or today()):
        return "expired"
    return e.status


def get(db: Session, user: User, estimate_id: int) -> Estimate:
    e = db.get(Estimate, estimate_id)
    if e is None or not can_view(user, e):
        raise NotFoundError("Estimate not found.")
    return e


# ----------------------------------------------------------------------------- list

def list_estimates(db: Session, user: User, *, q: str | None = None, status: str | None = None,
                   salesperson_id: int | None = None, page: int = 1, page_size: int = 25) -> dict:
    stmt = select(Estimate)
    if not sees_all(user):
        stmt = stmt.where(Estimate.salesperson_id == user.id)
    elif salesperson_id:
        stmt = stmt.where(Estimate.salesperson_id == salesperson_id)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            Estimate.estimate_code.ilike(like), Estimate.customer_name.ilike(like),
            Estimate.customer_company.ilike(like), Estimate.customer_phone.ilike(like),
            Estimate.items.any(EstimateItem.product.ilike(like)),
        ))
    t = today()
    if status == "expired":
        stmt = stmt.where(Estimate.status.in_(("draft", "sent")), Estimate.valid_until < t)
    elif status in ("draft", "sent"):
        stmt = stmt.where(Estimate.status == status, Estimate.valid_until >= t)
    elif status == "open":
        stmt = stmt.where(Estimate.status.in_(("draft", "sent")), Estimate.valid_until >= t)
    elif status in ("accepted", "rejected"):
        stmt = stmt.where(Estimate.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    page_size = max(1, min(page_size, 100))
    rows = db.scalars(stmt.options(selectinload(Estimate.items), selectinload(Estimate.salesperson))
                      .order_by(Estimate.id.desc()).offset((max(page, 1) - 1) * page_size).limit(page_size)).all()
    return {"items": [brief(e, t) for e in rows], "total": total, "page": page, "page_size": page_size}


def _user(u: User | None) -> dict | None:
    return {"id": u.id, "full_name": u.full_name, "username": u.username} if u else None


def brief(e: Estimate, on: date | None = None) -> dict:
    st = shown_status(e, on)
    return {
        "id": e.id, "estimate_code": e.estimate_code, "status": st, "status_label": STATUSES[st],
        "customer_name": e.customer_name, "customer_company": e.customer_company, "customer_phone": e.customer_phone,
        "estimate_date": e.estimate_date, "valid_until": e.valid_until, "total": e.total,
        "products": order_items.summary_name([{"product": it.product} for it in e.items]) if e.items else "",
        "items_count": len(e.items), "salesperson": _user(e.salesperson), "order_id": e.order_id,
        "order_code": e.order.order_code if e.order_id and e.order else None, "created_at": e.created_at,
    }


def out(user: User, e: Estimate) -> dict:
    d = brief(e)
    d.update({
        "customer_email": e.customer_email, "address": e.address, "city": e.city, "state": e.state,
        "subtotal": e.subtotal, "discount": e.discount, "terms": e.terms, "notes": e.notes,
        "tax_mode": e.tax_mode, "gstin": e.gstin, "taxable_total": e.taxable_total, "gst_total": e.gst_total,  # v2.55
        "gst_split": gst_split(object_session(e), e) if e.tax_mode and object_session(e) else None,
        "sent_at": e.sent_at, "decided_at": e.decided_at, "reject_reason": e.reject_reason,
        "converted_at": e.converted_at, "created_by": _user(e.created_by), "updated_at": e.updated_at,
        "items": [order_items.item_dict(it) for it in e.items],
        "can": {"edit": can_edit(user, e), "delete": can_edit(user, e),
                "convert": can_edit(user, e) and shown_status(e) != "rejected"},
    })
    return d


def defaults(db: Session, user: User) -> dict:
    """What a new estimate starts with."""
    p = db.get(BillingProfile, "yes_print")
    t = today()
    return {
        "estimate_date": t, "valid_until": t + timedelta(days=DEFAULT_VALID_DAYS), "valid_days": DEFAULT_VALID_DAYS,
        "terms": p.estimate_terms if p else None, "can_create": can_create(user), "sees_all": sees_all(user),
        "salespeople": [_user(u) for u in order_svc.people_with_role(db, "salesperson")] if sees_all(user) else [],
        "file_options": order_svc.FILE_OPTIONS,
    }


# ----------------------------------------------------------------------------- create / edit

CUSTOMER_FIELDS = ("customer_name", "customer_company", "customer_phone", "customer_email", "address", "city", "state")


def _fill(db: Session, e: Estimate, values: dict) -> list[dict]:
    for k in CUSTOMER_FIELDS + ("terms", "notes"):
        if k in values:
            v = values[k]
            setattr(e, k, (v.strip() or None) if isinstance(v, str) else v)
    if not (e.customer_name or "").strip():
        raise ServiceError("Enter the customer's name.", field="customer_name")
    if not (e.customer_phone or "").strip():
        raise ServiceError("Enter the customer's phone number.", field="customer_phone")
    if values.get("estimate_date"):
        e.estimate_date = values["estimate_date"]
    if not e.estimate_date:
        e.estimate_date = today()
    if values.get("valid_until"):
        e.valid_until = values["valid_until"]
    elif values.get("valid_days") is not None or not e.valid_until:
        e.valid_until = e.estimate_date + timedelta(days=int(values.get("valid_days") or DEFAULT_VALID_DAYS))
    if e.valid_until < e.estimate_date:
        raise ServiceError("'Valid until' can't be before the estimate date.", field="valid_until")
    if "discount" in values:
        e.discount = Decimal(str(values["discount"] or 0)).quantize(CENT)
    if values.get("tax_mode") in order_items.TAX_MODES:  # v2.55
        e.tax_mode = values["tax_mode"]
    elif e.id is None and "tax_mode" in values:
        raise ServiceError("Choose 'Inclusive of tax' or 'Exclusive of tax'.", field="tax_mode")
    if "gstin" in values:
        g = "".join((values["gstin"] or "").split()).upper() or None
        if g and not GSTIN_RE.match(g):
            raise ServiceError("The GSTIN should be 15 letters and digits, e.g. 03ABCDE1234F1Z5.", field="gstin")
        e.gstin = g
    items = None
    if "items" in values:
        items = order_items.clean(values["items"] or [], order_svc.FILE_OPTIONS, gst=True)
        missing = [str(n) for n, it in enumerate(items, start=1) if it["amount"] is None]
        if missing:
            raise ServiceError(f"Enter the rate or amount for product {', '.join(missing)}.", field="items")
        order_items.write(e.items, items, EstimateItem)
    if not e.items:
        raise ServiceError("Add at least one product.", field="items")
    _totals(e)
    return items or []


GSTIN_RE = __import__("re").compile(r"^[0-9]{2}[A-Z0-9]{13}$")


def _totals(e: Estimate) -> None:
    """Work out the estimate's totals. With a tax mode (v2.55) each product's price before tax comes from the
    tax mode, the discount is shared over the products by their price before tax, and GST is worked out on what
    is left — so GST is charged on the discounted amount. Without a tax mode (older estimates): no GST."""
    disc = e.discount or ZERO
    if not e.tax_mode:
        e.subtotal = sum((Decimal(str(it.amount or 0)) for it in e.items), ZERO)
        if disc > e.subtotal:
            raise ServiceError("The discount can't be more than the subtotal.", field="discount")
        e.total = e.subtotal - disc
        e.taxable_total = e.gst_total = None
        for it in e.items:
            it.taxable = it.gst = it.line_total = None
        return
    lines = [{"amount": it.amount, "gst_rate": it.gst_rate} for it in e.items]
    order_items.apply_tax(lines, e.tax_mode)
    e.subtotal = sum((ln["taxable"] for ln in lines), ZERO)
    if disc > e.subtotal:
        raise ServiceError("The discount can't be more than the subtotal (before GST).", field="discount")
    left = disc
    for n, (it, ln) in enumerate(zip(e.items, lines)):
        if n == len(lines) - 1:
            share = left
        else:
            share = (disc * ln["taxable"] / e.subtotal).quantize(CENT, rounding=ROUND_HALF_UP) if e.subtotal else ZERO
            left -= share
        taxable = ln["taxable"] - share
        tax = (taxable * Decimal(str(it.gst_rate)) / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        it.taxable, it.gst, it.line_total = taxable, tax, taxable + tax
    e.taxable_total = sum((it.taxable for it in e.items), ZERO)
    e.gst_total = sum((it.gst for it in e.items), ZERO)
    e.total = e.taxable_total + e.gst_total


def gst_split(db: Session, e: Estimate) -> dict | None:
    """v2.55: how the GST is shown — CGST + SGST inside the seller's state, IGST outside; grouped by rate."""
    if not e.tax_mode:
        return None
    from app.services.billing import STATES

    p = db.get(BillingProfile, "yes_print")
    seller = p.state_code if p else "03"
    code = (e.gstin or "")[:2] if e.gstin else None
    if not code and e.state:
        name = e.state.strip().lower()
        code = next((k for k, v in STATES.items() if v.lower() == name), None)
    intra = (code or seller) == seller
    rates: dict[Decimal, dict] = {}
    for it in e.items:
        r = Decimal(str(it.gst_rate)).normalize()
        x = rates.setdefault(r, {"rate": r, "taxable": ZERO, "gst": ZERO})
        x["taxable"] += it.taxable or ZERO
        x["gst"] += it.gst or ZERO
    out = []
    for r, x in sorted(rates.items()):
        if intra:
            c = (x["gst"] / 2).quantize(CENT, rounding=ROUND_HALF_UP)
            out.append({**x, "cgst": c, "sgst": x["gst"] - c, "igst": ZERO})
        else:
            out.append({**x, "cgst": ZERO, "sgst": ZERO, "igst": x["gst"]})
    return {"intra": intra, "rates": out}


def create(db: Session, user: User, values: dict, *, ip: str | None) -> Estimate:
    if not can_create(user):
        raise ForbiddenError("Only salespeople and management can make estimates.")
    sp_id = user.id
    if values.get("salesperson_id") and values["salesperson_id"] != user.id:
        if not sees_all(user):
            raise ForbiddenError("You can only make estimates for yourself.")
        sp = db.get(User, values["salesperson_id"])
        if sp is None or not sp.is_active or "salesperson" not in (sp.work_roles or []):
            raise ServiceError("Choose an active salesperson.", field="salesperson_id")
        sp_id = sp.id
    e = Estimate(salesperson_id=sp_id, created_by_id=user.id, status="draft", discount=ZERO)
    if "terms" not in values:
        p = db.get(BillingProfile, "yes_print")
        values["terms"] = p.estimate_terms if p else None
    db.add(e)
    _fill(db, e, values)
    db.flush()
    db.refresh(e)
    log_activity(db, actor_id=user.id, action="estimate.created", entity_type="estimate", entity_id=e.id,
                 details={"code": e.estimate_code, "customer": e.customer_name, "total": str(e.total),
                          "products": len(e.items)}, ip_address=ip)
    return e


def update(db: Session, user: User, e: Estimate, values: dict, *, ip: str | None) -> Estimate:
    if not can_edit(user, e):
        raise ForbiddenError("This estimate has been turned into a sales order and can't be changed.")
    before = (e.total, order_items.describe(e.items))
    values.pop("salesperson_id", None)
    _fill(db, e, values)
    db.flush()
    log_activity(db, actor_id=user.id, action="estimate.edited", entity_type="estimate", entity_id=e.id,
                 details={"code": e.estimate_code, "total_before": str(before[0]), "total": str(e.total),
                          "products_changed": before[1] != order_items.describe(e.items)}, ip_address=ip)
    return e


def set_status(db: Session, user: User, e: Estimate, status: str, reason: str | None, *, ip: str | None) -> Estimate:
    if not can_edit(user, e):
        raise ForbiddenError("This estimate has been turned into a sales order.")
    if status not in ("draft", "sent", "accepted", "rejected"):
        raise ServiceError("Unknown status.")
    if status == "rejected" and not (reason or "").strip():
        raise ServiceError("Write why the customer said no (e.g. price, went elsewhere).", field="reason")
    old = e.status
    e.status = status
    now = utcnow()
    if status == "sent" and not e.sent_at:
        e.sent_at = now
    e.decided_at = now if status in ("accepted", "rejected") else None
    e.reject_reason = reason.strip() if status == "rejected" and reason else None
    db.flush()
    log_activity(db, actor_id=user.id, action=f"estimate.{status}", entity_type="estimate", entity_id=e.id,
                 details={"code": e.estimate_code, "from": old, "to": status, "reason": e.reject_reason}, ip_address=ip)
    return e


def delete(db: Session, user: User, e: Estimate, *, ip: str | None) -> None:
    if not can_edit(user, e):
        raise ForbiddenError("An estimate that became a sales order can't be deleted.")
    log_activity(db, actor_id=user.id, action="estimate.deleted", entity_type="estimate", entity_id=e.id,
                 details={"code": e.estimate_code, "customer": e.customer_name, "total": str(e.total)}, ip_address=ip)
    db.delete(e)
    db.flush()


def convert(db: Session, user: User, e: Estimate, *, ip: str | None):
    """Make a draft sales order from the estimate (customer + products); the estimate becomes Accepted."""
    from app.schemas.orders import OrderCreate

    if not can_edit(user, e):
        raise ForbiddenError("This estimate is already a sales order.")
    if shown_status(e) == "rejected":
        raise ServiceError("This estimate was rejected. Change its status first if the customer agreed later.")
    items = [{k: v for k, v in order_items.item_dict(it).items() if k not in ("position", "taxable", "gst", "line_total")}
             for it in e.items]
    tax_mode = None
    if e.tax_mode:  # v2.55: GST carries over; with a discount the order gets each product's discounted price before tax
        tax_mode = e.tax_mode
        if e.discount and e.discount > 0:
            tax_mode = "exclusive"
            for it, row in zip(items, e.items):
                it["amount"], it["rate"] = row.taxable, None
    elif e.discount and e.discount > 0 and e.subtotal > 0:
        # Spread the estimate's discount over the products, so the order adds up to the agreed total.
        left = e.total
        for n, it in enumerate(items):
            if n == len(items) - 1:
                it["amount"] = left
            else:
                it["amount"] = (Decimal(str(it["amount"])) * e.total / e.subtotal).quantize(CENT)
                left -= it["amount"]
            it["rate"] = None
    data = OrderCreate(
        customer_name=e.customer_name, customer_company=e.customer_company, customer_phone=e.customer_phone,
        customer_email=e.customer_email, billing_address=e.address, shipping_address=e.address, city=e.city,
        state=e.state, items=items, salesperson_id=e.salesperson_id, tax_mode=tax_mode, gstin=e.gstin,
        special_instructions=f"From estimate {e.estimate_code}" + (f": {e.notes}" if e.notes else ""),
    )
    o = order_svc.create_order(db, user, data, ip=ip)
    e.order_id, e.converted_at = o.id, utcnow()
    if e.status != "accepted":
        e.status, e.decided_at = "accepted", utcnow()
    db.flush()
    log_activity(db, actor_id=user.id, action="estimate.converted", entity_type="estimate", entity_id=e.id,
                 details={"code": e.estimate_code, "order_code": o.order_code}, ip_address=ip)
    return o


# ----------------------------------------------------------------------------- numbers for the Boss

def salesperson_counts(db: Session) -> dict[int, dict]:
    """Estimate numbers per salesperson (for the team cards on the Boss's dashboard)."""
    t = today()
    out: dict[int, dict] = defaultdict(lambda: {"estimates": 0, "estimates_open": 0, "estimates_accepted": 0,
                                                "estimates_rejected": 0, "estimates_expired": 0,
                                                "estimates_converted": 0, "estimates_value": ZERO})
    for e in db.scalars(select(Estimate)):
        r = out[e.salesperson_id]
        st = shown_status(e, t)
        r["estimates"] += 1
        r["estimates_value"] += e.total or ZERO
        if st in ("draft", "sent"):
            r["estimates_open"] += 1
        elif st == "expired":
            r["estimates_expired"] += 1
        elif st == "accepted":
            r["estimates_accepted"] += 1
        else:
            r["estimates_rejected"] += 1
        if e.order_id:
            r["estimates_converted"] += 1
    return out


def report(db: Session, start: date, end: date) -> dict:
    """Estimates made between start and end (by estimate date)."""
    t = today()
    rows = list(db.scalars(select(Estimate).options(selectinload(Estimate.items), selectinload(Estimate.salesperson))
                           .where(Estimate.estimate_date >= start, Estimate.estimate_date <= end)
                           .order_by(Estimate.estimate_date, Estimate.id)))
    by_status: dict[str, int] = defaultdict(int)
    sp: dict[int, dict] = {}
    for e in rows:
        st = shown_status(e, t)
        by_status[st] += 1
        r = sp.setdefault(e.salesperson_id, {"name": e.salesperson.full_name if e.salesperson else "?", "estimates": 0,
                                             "value": ZERO, "accepted": 0, "rejected": 0, "open": 0, "expired": 0,
                                             "converted": 0, "converted_value": ZERO})
        r["estimates"] += 1
        r["value"] += e.total or ZERO
        r[{"draft": "open", "sent": "open"}.get(st, st)] += 1
        if e.order_id:
            r["converted"] += 1
            r["converted_value"] += e.total or ZERO
    value = sum((e.total or ZERO for e in rows), ZERO)
    won = [e for e in rows if shown_status(e, t) == "accepted"]
    decided = len(won) + by_status.get("rejected", 0)
    totals = {
        "estimates": len(rows), "value": value, "open": by_status.get("draft", 0) + by_status.get("sent", 0),
        "accepted": len(won), "accepted_value": sum((e.total or ZERO for e in won), ZERO),
        "rejected": by_status.get("rejected", 0), "expired": by_status.get("expired", 0),
        "converted": sum(1 for e in rows if e.order_id),
        "win_rate": round(100 * len(won) / decided) if decided else None,
    }
    for r in sp.values():
        d = r["accepted"] + r["rejected"]
        r["win_rate"] = round(100 * r["accepted"] / d) if d else None
    return {
        "start": start, "end": end, "totals": totals,
        "by_salesperson": sorted(sp.values(), key=lambda r: (-r["value"], -r["estimates"])),
        "estimates": [{"id": e.id, "estimate_code": e.estimate_code, "date": e.estimate_date,
                       "valid_until": e.valid_until, "customer_name": e.customer_name,
                       "products": order_items.summary_name([{"product": it.product} for it in e.items]) if e.items else "",
                       "salesperson": e.salesperson.full_name if e.salesperson else None, "total": e.total,
                       "status": STATUSES[shown_status(e, t)], "reject_reason": e.reject_reason,
                       "order_code": e.order.order_code if e.order_id and e.order else None} for e in rows],
    }


# ----------------------------------------------------------------------------- PDF

_FONTS: tuple[str, str] | None = None
ROOT = Path(__file__).resolve().parents[3]


def _fonts() -> tuple[str, str]:
    """A font with the ₹ sign (bundled DejaVu Sans); Helvetica if it can't be loaded."""
    global _FONTS
    if _FONTS is None:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        d = Path(__file__).resolve().parents[1] / "assets" / "fonts"
        try:
            pdfmetrics.registerFont(TTFont("CT-Sans", str(d / "DejaVuSans.ttf")))
            pdfmetrics.registerFont(TTFont("CT-Sans-Bold", str(d / "DejaVuSans-Bold.ttf")))
            _FONTS = ("CT-Sans", "CT-Sans-Bold")
        except Exception:  # noqa: BLE001
            _FONTS = ("Helvetica", "Helvetica-Bold")
    return _FONTS


def _rs(v, rupee: str) -> str:
    d = Decimal(str(v or 0)).quantize(CENT)
    whole, frac = f"{d:.2f}".split(".")
    neg = whole.startswith("-")
    whole = whole.lstrip("-")
    if len(whole) > 3:  # Indian grouping: 12,34,567
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{'-' if neg else ''}{rupee}{whole}.{frac}"


def _qty(n) -> str:
    return _rs(n, "")[:-3]


def pdf(db: Session, e: Estimate) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.services.billing import amount_in_words

    font, bold = _fonts()
    rupee = "₹" if font.startswith("CT-") else "Rs. "
    p = db.get(BillingProfile, "yes_print")
    seller = (p.trade_name or p.legal_name) if p else "Yes Print"
    ink, muted, line, brand = colors.HexColor("#0f172a"), colors.HexColor("#64748b"), colors.HexColor("#cbd5e1"), colors.HexColor("#1e3a8a")

    def st(size=9, b=False, color=ink, align=0, lead=None):
        return ParagraphStyle("s", fontName=bold if b else font, fontSize=size, leading=lead or size * 1.35,
                              textColor=color, alignment=align)

    def para(txt, **kw):
        return Paragraph(escape(str(txt)).replace("\n", "<br/>"), st(**kw))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Estimate {e.estimate_code}", author=seller)
    W = A4[0] - 28 * mm
    story = []

    # Header: logo + seller
    logo = ROOT / "frontend" / "public" / "brand" / "logo.png"
    seller_lines = [para(seller, size=15, b=True, color=brand)]
    if p:
        if p.trade_name and p.legal_name and p.trade_name != p.legal_name:
            seller_lines.append(para(p.legal_name, size=8, color=muted))
        seller_lines.append(para(p.address, size=8.5))
        contact = " · ".join(x for x in (f"Ph: {p.phone}" if p.phone else None, p.email) if x)
        if contact:
            seller_lines.append(para(contact, size=8.5))
        if e.tax_mode and p.gstin:  # v2.55
            seller_lines.append(para(f"GSTIN: {p.gstin}", size=8.5))
    left = Image(str(logo), width=22 * mm, height=22 * mm * 784 / 900) if logo.exists() else ""
    head = Table([[left, seller_lines, para("ESTIMATE", size=18, b=True, color=brand, align=TA_RIGHT)]],
                 colWidths=[26 * mm, W - 26 * mm - 45 * mm, 45 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("LINEBELOW", (0, 0), (-1, 0), 1.2, brand), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [head, Spacer(1, 5 * mm)]

    # Customer + estimate details
    cust = [para("Estimate for", size=8, color=muted), para(e.customer_name, size=10.5, b=True)]
    if e.customer_company:
        cust.append(para(e.customer_company, size=9))
    place = ", ".join(x for x in (e.city, e.state) if x)
    for x in (e.address, place, f"Ph: {e.customer_phone}", e.customer_email,
              f"GSTIN: {e.gstin}" if e.gstin else None):  # v2.55
        if x:
            cust.append(para(x, size=9))
    sp = e.salesperson
    info_rows = [("Estimate no.", e.estimate_code), ("Date", e.estimate_date.strftime("%d %b %Y")),
                 ("Valid until", e.valid_until.strftime("%d %b %Y"))]
    if sp:
        info_rows.append(("Prepared by", sp.full_name + (f" ({sp.phone})" if getattr(sp, "phone", None) else "")))
    info = Table([[para(k, size=8.5, color=muted), para(v, size=9, b=k == "Estimate no.")] for k, v in info_rows],
                 colWidths=[24 * mm, 52 * mm])
    info.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 1),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    box = Table([[cust, info]], colWidths=[W - 80 * mm, 80 * mm])
    box.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.6, line),
                             ("LINEAFTER", (0, 0), (0, 0), 0.6, line), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [box, Spacer(1, 5 * mm)]

    # Products (v2.55: with GST, prices are shown before tax, with each product's GST rate)
    taxed = bool(e.tax_mode)
    pre = {}
    if taxed:
        lines = [{"amount": it.amount, "gst_rate": it.gst_rate} for it in e.items]
        order_items.apply_tax(lines, e.tax_mode)
        pre = {it.id: ln["taxable"] for it, ln in zip(e.items, lines)}
    heads = ("#", "Product & specification", "Qty", "Rate", "GST", "Amount") if taxed else \
        ("#", "Product & specification", "Qty", "Rate", "Amount")
    rows = [[para(h, size=8.5, b=True, color=colors.white, align=TA_RIGHT if i >= 2 else 0)
             for i, h in enumerate(heads)]]
    for it in e.items:
        spec = ", ".join(x for x in (it.finished_size, it.paper_type, f"{it.gsm} GSM" if it.gsm else None,
                                     it.paper_size, it.printing_colours, it.printing_sides,
                                     (f"{it.lamination} lamination" + (f" ({it.lamination_sides})" if it.lamination_sides else ""))
                                     if it.lamination and it.lamination != "None" else None) if x)
        extra = [x for x in (spec, it.finishing,
                             ", ".join(order_svc.FILE_OPTIONS.get(o, o) for o in it.file_options or []) or None,
                             it.product_details) if x]
        cell = [para(it.product, size=9.5, b=True)] + [para(x, size=8, color=muted) for x in extra]
        if taxed:
            amt = pre[it.id]
            rate = (amt / it.quantity).quantize(CENT, rounding=ROUND_HALF_UP) if it.quantity else None
            rows.append([para(it.position, size=9), cell, para(f"{_qty(it.quantity)} {it.unit}", size=9, align=TA_RIGHT),
                         para(_rs(rate, rupee) if rate is not None else "—", size=9, align=TA_RIGHT),
                         para(f"{Decimal(str(it.gst_rate)).normalize():f}%", size=9, align=TA_RIGHT),
                         para(_rs(amt, rupee), size=9, align=TA_RIGHT)])
        else:
            rows.append([para(it.position, size=9), cell, para(f"{_qty(it.quantity)} {it.unit}", size=9, align=TA_RIGHT),
                         para(_rs(it.rate, rupee) if it.rate is not None else "—", size=9, align=TA_RIGHT),
                         para(_rs(it.amount, rupee), size=9, align=TA_RIGHT)])
    widths = ([8 * mm, W - 8 * mm - 24 * mm - 22 * mm - 14 * mm - 26 * mm, 24 * mm, 22 * mm, 14 * mm, 26 * mm] if taxed
              else [8 * mm, W - 8 * mm - 26 * mm - 24 * mm - 28 * mm, 26 * mm, 24 * mm, 28 * mm])
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), brand), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, line), ("BOX", (0, 0), (-1, -1), 0.6, line),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)

    # Totals
    trows = [[para("Subtotal" + (" (before GST)" if taxed else ""), size=9, align=TA_RIGHT),
              para(_rs(e.subtotal, rupee), size=9, align=TA_RIGHT)]]
    if e.discount and e.discount > 0:
        trows.append([para("Discount", size=9, align=TA_RIGHT), para("- " + _rs(e.discount, rupee), size=9, align=TA_RIGHT)])
    if taxed:  # v2.55: CGST + SGST in the seller's state, IGST outside
        split = gst_split(db, e)
        if e.discount and e.discount > 0:
            trows.append([para("Taxable value", size=9, align=TA_RIGHT), para(_rs(e.taxable_total, rupee), size=9, align=TA_RIGHT)])
        for r in split["rates"]:
            if r["gst"] == 0:
                continue
            half = f"{(r['rate'] / 2).normalize():f}"
            if split["intra"]:
                trows.append([para(f"CGST @ {half}%", size=9, align=TA_RIGHT), para(_rs(r["cgst"], rupee), size=9, align=TA_RIGHT)])
                trows.append([para(f"SGST @ {half}%", size=9, align=TA_RIGHT), para(_rs(r["sgst"], rupee), size=9, align=TA_RIGHT)])
            else:
                trows.append([para(f"IGST @ {r['rate']:f}%", size=9, align=TA_RIGHT), para(_rs(r["igst"], rupee), size=9, align=TA_RIGHT)])
    trows.append([para("Total", size=11, b=True, align=TA_RIGHT), para(_rs(e.total, rupee), size=11, b=True, align=TA_RIGHT)])
    tt = Table(trows, colWidths=[W - 40 * mm, 40 * mm])
    tt.setStyle(TableStyle([("LINEABOVE", (0, -1), (-1, -1), 0.8, ink), ("TOPPADDING", (0, 0), (-1, -1), 2),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story += [tt, para(amount_in_words(Decimal(str(e.total))), size=8.5, color=muted, align=TA_RIGHT), Spacer(1, 5 * mm)]

    if e.notes:
        story += [para("Notes", size=9, b=True), para(e.notes, size=8.5), Spacer(1, 3 * mm)]
    if e.terms:
        story += [para("Terms & conditions", size=9, b=True), para(e.terms, size=8.5), Spacer(1, 3 * mm)]

    sign = Table([["", [para(f"For {seller}", size=9, b=True, align=TA_RIGHT), Spacer(1, 12 * mm),
                        para("Authorised signatory", size=8, color=muted, align=TA_RIGHT)]]],
                 colWidths=[W - 70 * mm, 70 * mm])
    story += [Spacer(1, 4 * mm), KeepTogether(sign), Spacer(1, 3 * mm),
              para("This is an estimate, not a bill.", size=7.5, color=muted, align=1)]
    doc.build(story)
    return buf.getvalue()
