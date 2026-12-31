"""v2.54: client ledger (agreed with the Boss, 9 Dec 2026).

- Who: the Boss, Satish and Lalan (management) and Accounts.
- A client is everyone with the same phone number (last 10 digits). Orders and bills with the same GSTIN as that
  client are included too, so a client who used another number still shows completely.
- Everything for the client, printing and Digital Marketing together:
    * each sales order (debit = order amount; drafts left out; cancelled ones listed with no amount),
    * each payment received on those orders (credit; rejected ones left out; "waiting for check" shown as such),
    * each bill made for an order (shown for reference — the order is already the debit),
    * each bill made without an order (debit),
  with a running balance, the outstanding amount, and a per-order summary.
- Bills themselves stay clean (no balance printed on them); what is still due shows here.
"""
from __future__ import annotations

import io
from datetime import date, datetime
from decimal import Decimal
from html import escape
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Invoice, OrderPayment, SalesOrder, User
from app.services import orders as base
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

IST = ZoneInfo("Asia/Kolkata")
ZERO = Decimal("0")
TYPE_LABEL = {"printing": "Printing", "digital": "Digital Marketing"}
PAY_STATUS = {"pending": "Waiting for check", "verified": "Verified"}
MODES = {"upi": "UPI", "bank": "Bank transfer", "cash": "Cash", "cheque": "Cheque", "card": "Card", "other": "Other"}


def can_view(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "management") or base.has_role(user, "accounts")


def _need(user: User) -> None:
    if not can_view(user):
        raise ForbiddenError("Only the Boss, Satish Sir, Lalan Sir and Accounts can see client ledgers.")


def digits10(phone: str | None) -> str:
    d = "".join(ch for ch in (phone or "") if ch.isdigit())
    return d[-10:] if len(d) >= 10 else d


def _phone_col(col):
    return func.right(func.regexp_replace(col, "[^0-9]", "", "g"), 10)


def _day(o: SalesOrder) -> date:
    if o.old_order_date:
        return o.old_order_date
    return (o.submitted_at or o.created_at).astimezone(IST).date()


def _is_draft(o: SalesOrder) -> bool:
    return o.stage == "sales" and o.stage_status == "draft"


# ----------------------------------------------------------------------------- search

def search(db: Session, user: User, q: str) -> list[dict]:
    """Clients (one per phone number) whose name, phone, firm or GSTIN matches."""
    _need(user)
    q = " ".join((q or "").split())
    if len(q) < 2:
        return []
    like = f"%{q}%"
    d = "".join(ch for ch in q if ch.isdigit())
    conds = [SalesOrder.customer_name.ilike(like), SalesOrder.customer_company.ilike(like), SalesOrder.gstin.ilike(like)]
    if len(d) >= 4:
        conds.append(func.regexp_replace(SalesOrder.customer_phone, "[^0-9]", "", "g").like(f"%{d}%"))
    rows = db.scalars(select(SalesOrder).where(or_(*conds), SalesOrder.parent_id.is_(None)).order_by(SalesOrder.created_at.desc()).limit(400)).all()
    clients: dict[str, dict] = {}
    for o in rows:
        key = digits10(o.customer_phone)
        if len(key) < 7:
            continue
        c = clients.setdefault(key, {"phone": o.customer_phone, "name": o.customer_name, "gstin": o.gstin,
                                     "city": o.city, "orders": 0, "last_order": None})
        if _is_draft(o):
            continue
        c["orders"] += 1
        day = _day(o)
        if c["last_order"] is None or day > c["last_order"]:
            c["last_order"] = day
        c["gstin"] = c["gstin"] or o.gstin
    # bills made without an order, found by name / phone / GSTIN
    bconds = [Invoice.customer_name.ilike(like), Invoice.customer_gstin.ilike(like)]
    if len(d) >= 4:
        bconds.append(func.regexp_replace(Invoice.customer_phone, "[^0-9]", "", "g").like(f"%{d}%"))
    for inv in db.scalars(select(Invoice).where(Invoice.order_id.is_(None), or_(*bconds)).limit(200)):
        key = digits10(inv.customer_phone)
        if len(key) < 7 or key in clients:
            continue
        clients[key] = {"phone": inv.customer_phone, "name": inv.customer_name, "gstin": inv.customer_gstin,
                        "city": None, "orders": 0, "last_order": inv.invoice_date}
    out = []
    for c in sorted(clients.values(), key=lambda c: c["last_order"] or date.min, reverse=True)[:50]:
        out.append(c)
    return out


# ----------------------------------------------------------------------------- the ledger

def ledger(db: Session, user: User, phone: str) -> dict:
    _need(user)
    key = digits10(phone)
    if len(key) < 7:
        raise ServiceError("Enter the client's phone number.", field="phone")
    orders = db.scalars(select(SalesOrder).where(_phone_col(SalesOrder.customer_phone) == key, SalesOrder.parent_id.is_(None))).all()
    gstins = {o.gstin.upper() for o in orders if o.gstin}
    gstins |= {i.customer_gstin.upper() for i in db.scalars(
        select(Invoice).where(_phone_col(Invoice.customer_phone) == key)) if i.customer_gstin}
    if gstins:  # same GSTIN, another number
        seen = {o.id for o in orders}
        orders += [o for o in db.scalars(select(SalesOrder).where(func.upper(SalesOrder.gstin).in_(gstins), SalesOrder.parent_id.is_(None)))
                   if o.id not in seen]
    orders = [o for o in orders if not _is_draft(o)]
    oids = [o.id for o in orders]
    bills_q = [Invoice.order_id.in_(oids)] if oids else []
    loose = [_phone_col(Invoice.customer_phone) == key]
    if gstins:
        loose.append(func.upper(Invoice.customer_gstin).in_(gstins))
    bills_q.append((Invoice.order_id.is_(None)) & or_(*loose))
    bills = db.scalars(select(Invoice).where(or_(*bills_q)).order_by(Invoice.invoice_date, Invoice.id)).all()
    pays = db.scalars(select(OrderPayment).where(OrderPayment.order_id.in_(oids), OrderPayment.status != "rejected")
                      .order_by(OrderPayment.paid_on, OrderPayment.id)).all() if oids else []
    if not orders and not bills:
        raise NotFoundError("No orders or bills for this client.")

    by_id = {o.id: o for o in orders}
    latest = max(orders, key=lambda o: o.created_at) if orders else None
    client = {
        "name": latest.customer_name if latest else bills[-1].customer_name,
        "phone": latest.customer_phone if latest else bills[-1].customer_phone,
        "gstin": ", ".join(sorted(gstins)) or None,
        "address": (latest.billing_address or latest.shipping_address) if latest else bills[-1].customer_address,
        "city": " ".join(x for x in ((latest.city, latest.state) if latest else ()) if x) or None,
        "other_phones": sorted({o.customer_phone for o in orders if o.customer_phone and digits10(o.customer_phone) != key}),
    }

    entries = []  # (date, sort, dict)
    bill_of = {b.order_id: b for b in bills if b.order_id and b.status == "issued"}
    for o in orders:
        cancelled = o.stage == "cancelled"
        amt = ZERO if cancelled or o.amount_total is None else Decimal(o.amount_total)
        entries.append((_day(o), 0, {
            "kind": "order", "ref": o.order_code, "order_id": o.id,
            "details": f"{TYPE_LABEL.get(o.order_type, 'Printing')} order — {o.product}"
                       + (f" × {o.quantity} {o.unit}" if o.order_type != "digital" else ""),
            "status": "Cancelled" if cancelled else base.STAGES.get(o.stage, o.stage),
            "debit": amt, "credit": ZERO, "note": "no amount yet" if o.amount_total is None and not cancelled else None,
        }))
    for b in bills:
        linked = b.order_id is not None and b.order_id in by_id
        cancelled = b.status != "issued"
        entries.append((b.invoice_date, 1, {
            "kind": "bill", "ref": b.invoice_no, "bill_id": b.id, "order_id": b.order_id,
            "details": (f"Bill for {by_id[b.order_id].order_code}" if linked else f"{TYPE_LABEL.get(getattr(b, 'bill_type', 'printing'), 'Printing')} bill (without a sales order)")
                       + f" — {base_rs(b.grand_total)}",
            "status": "Cancelled" if cancelled else "Issued",
            # a bill for an order is for reference only; a bill without an order is a debit
            "debit": ZERO if (linked or cancelled) else Decimal(b.grand_total), "credit": ZERO,
            "bill_amount": Decimal(b.grand_total),
        }))
    for p in pays:
        o = by_id[p.order_id]
        entries.append((p.paid_on, 2, {
            "kind": "payment", "ref": o.order_code, "order_id": o.id, "payment_id": p.id,
            "details": f"Payment received — {MODES.get(p.mode, p.mode)}" + (f" · Ref {p.reference}" if p.reference else ""),
            "status": PAY_STATUS.get(p.status, p.status), "debit": ZERO, "credit": Decimal(p.amount),
        }))
    # v2.96: transport / courier charges split by delivery charges (refund we owe, or freight the client owes)
    from app.services import freight as fr

    for o in orders:
        if o.stage == "cancelled" or o.freight_amount is None:
            continue
        sp = fr.split(o)
        if not sp["balance"] or sp["direction"] not in ("we_pay_client", "client_pays_us"):
            continue
        we_pay = sp["direction"] == "we_pay_client"
        day = o.dispatch_date or _day(o)
        entries.append((day, 3, {
            "kind": "freight", "ref": o.order_code, "order_id": o.id,
            "details": f"Transport ₹{sp['amount']:,.0f} ({sp['delivery_charges_label']}) — "
                       + ("our share, refund due to the client" if we_pay else "client's share, paid by us"),
            "status": "Settled" if sp["settled"] else "Pending",
            "debit": ZERO if we_pay else sp["balance"], "credit": sp["balance"] if we_pay else ZERO,
        }))
        if sp["settled"]:
            entries.append((o.freight_settled_on or day, 4, {
                "kind": "freight", "ref": o.order_code, "order_id": o.id,
                "details": ("Transport refund paid to the client" if we_pay else "Transport share received from the client")
                           + (f" — {sp['settle_mode']}" if sp["settle_mode"] else "")
                           + (f" · Ref {sp['settle_ref']}" if sp["settle_ref"] else ""),
                "status": "Settled", "debit": sp["balance"] if we_pay else ZERO, "credit": ZERO if we_pay else sp["balance"],
            }))
    entries.sort(key=lambda e: (e[0], e[1]))
    bal = ZERO
    rows = []
    for d, _, e in entries:
        bal += e["debit"] - e["credit"]
        rows.append({"date": d, **e, "balance": bal})

    orders_total = sum((r["debit"] for r in rows if r["kind"] == "order"), ZERO)
    loose_bills = sum((r["debit"] for r in rows if r["kind"] == "bill"), ZERO)
    received = sum((Decimal(p.amount) for p in pays), ZERO)
    verified = sum((Decimal(p.amount) for p in pays if p.status == "verified"), ZERO)
    per_order = []
    for o in sorted(orders, key=_day):
        got = sum((Decimal(p.amount) for p in pays if p.order_id == o.id), ZERO)
        amt = None if o.stage == "cancelled" else o.amount_total
        b = bill_of.get(o.id)
        per_order.append({
            "order_id": o.id, "order_code": o.order_code, "date": _day(o),
            "type": TYPE_LABEL.get(o.order_type, "Printing"), "product": o.product,
            "stage": "Cancelled" if o.stage == "cancelled" else base.STAGES.get(o.stage, o.stage),
            "amount": amt, "received": got, "balance": (Decimal(amt) - got) if amt is not None else None,
            "bill_no": b.invoice_no if b else None, "bill_id": b.id if b else None,
        })
    debit = orders_total + loose_bills
    freight_net = sum((r["debit"] - r["credit"] for r in rows if r["kind"] == "freight"), ZERO)  # v2.96
    return {
        "client": client, "entries": rows, "orders": per_order,
        "totals": {"orders": orders_total, "bills_without_order": loose_bills, "debit": debit,
                   "received": received, "verified": verified, "waiting_check": received - verified,
                   "outstanding": debit - received + freight_net, "outstanding_verified": debit - verified + freight_net,
                   "freight": freight_net,
                   "order_count": sum(1 for o in orders if o.stage != "cancelled"),
                   "bill_count": sum(1 for b in bills if b.status == "issued")},
        "as_of": datetime.now(IST).date(),
    }


def base_rs(v) -> str:
    d = Decimal(str(v or 0)).quantize(Decimal("0.01"))
    s = f"{d:,.2f}"
    return "₹" + (s[:-3] if s.endswith(".00") else s)


# ----------------------------------------------------------------------------- downloads

def excel(db: Session, user: User, phone: str) -> tuple[bytes, str]:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    data = ledger(db, user, phone)
    c, t = data["client"], data["totals"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Ledger"
    bold = Font(bold=True)
    head_fill = PatternFill("solid", fgColor="1E3A8A")
    ws.append([f"Client ledger — {c['name']}"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"Phone: {c['phone'] or ''}" + (f"   GSTIN: {c['gstin']}" if c["gstin"] else "")])
    ws.append([f"As of {data['as_of'].strftime('%d %b %Y')}"])
    ws.append([])
    for label, v in (("Orders", t["orders"]), ("Bills without an order", t["bills_without_order"]),
                     ("Total", t["debit"]), ("Received", t["received"]), ("  of which verified", t["verified"]),
                     ("  waiting for check", t["waiting_check"]), ("Outstanding", t["outstanding"]),
                     ("Outstanding (verified payments only)", t["outstanding_verified"])):
        ws.append([label, float(v)])
        ws.cell(ws.max_row, 2).number_format = "#,##0.00"
        if label.startswith("Outstanding"):
            ws.cell(ws.max_row, 1).font = bold
            ws.cell(ws.max_row, 2).font = bold
    ws.append([])
    hdr = ["Date", "Type", "Reference", "Details", "Status", "Debit (₹)", "Credit (₹)", "Balance (₹)"]
    ws.append(hdr)
    for i in range(1, len(hdr) + 1):
        cell = ws.cell(ws.max_row, i)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
    for e in data["entries"]:
        ws.append([e["date"], {"order": "Order", "bill": "Bill", "payment": "Payment"}[e["kind"]], e["ref"], e["details"],
                   e["status"], float(e["debit"]) or None, float(e["credit"]) or None, float(e["balance"])])
        r = ws.max_row
        ws.cell(r, 1).number_format = "DD-MM-YYYY"
        for col in (6, 7, 8):
            ws.cell(r, col).number_format = "#,##0.00"
    for col, w in zip("ABCDEFGH", (12, 10, 18, 52, 22, 14, 14, 14)):
        ws.column_dimensions[col].width = w

    ws2 = wb.create_sheet("Orders")
    hdr2 = ["Order", "Date", "Type", "Products", "Stage", "Amount (₹)", "Received (₹)", "Balance (₹)", "Bill no."]
    ws2.append(hdr2)
    for i in range(1, len(hdr2) + 1):
        cell = ws2.cell(1, i)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), head_fill
    for o in data["orders"]:
        ws2.append([o["order_code"], o["date"], o["type"], o["product"], o["stage"],
                    float(o["amount"]) if o["amount"] is not None else None, float(o["received"]),
                    float(o["balance"]) if o["balance"] is not None else None, o["bill_no"]])
        r = ws2.max_row
        ws2.cell(r, 2).number_format = "DD-MM-YYYY"
        for col in (6, 7, 8):
            ws2.cell(r, col).number_format = "#,##0.00"
    for col, w in zip("ABCDEFGHI", (12, 12, 18, 40, 24, 14, 14, 14, 20)):
        ws2.column_dimensions[col].width = w
    for w in (ws, ws2):
        for row in w.iter_rows():
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=cell.column_letter == "D")
    buf = io.BytesIO()
    wb.save(buf)
    from app.services.order_pdf import party_filename

    return buf.getvalue(), party_filename(f"Ledger {c['name']}", fallback="ledger").replace(".pdf", ".xlsx")


def pdf(db: Session, user: User, phone: str) -> tuple[bytes, str]:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.services.estimates import _fonts
    from app.services.order_pdf import PRINT_INK, PRINT_LINES, PRINT_MUTED, party_filename

    data = ledger(db, user, phone)
    c, t = data["client"], data["totals"]
    font, bold = _fonts()
    rupee = "₹" if font.startswith("CT-") else "Rs. "
    ink, muted = colors.HexColor(PRINT_INK), colors.HexColor(PRINT_MUTED)
    line, brand = colors.HexColor(PRINT_LINES), colors.HexColor("#1e3a8a")

    def rs(v) -> str:
        d = Decimal(str(v or 0)).quantize(Decimal("0.01"))
        return f"{'-' if d < 0 else ''}{rupee}{abs(d):,.2f}"

    def st(size=8.5, b=False, color=ink, align=0):
        return ParagraphStyle("s", fontName=bold if b else font, fontSize=size, leading=size * 1.3, textColor=color,
                              alignment=align)

    def para(txt, **kw):
        return Paragraph(escape(str(txt or "")).replace("\n", "<br/>"), st(**kw))

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm,
                            bottomMargin=12 * mm, title=f"Client ledger — {c['name']}")
    W = A4[0] - 24 * mm
    story = [para("CLIENT LEDGER", size=14, b=True, color=brand), Spacer(1, 2 * mm),
             para(c["name"], size=11, b=True)]
    for x in (f"Phone: {c['phone']}" if c["phone"] else None, f"GSTIN: {c['gstin']}" if c["gstin"] else None,
              c["address"], f"As of {data['as_of'].strftime('%d %b %Y')}"):
        if x:
            story.append(para(x, size=8.5, color=muted))
    story.append(Spacer(1, 3 * mm))
    summ = [[para(k, size=8, color=muted), para(rs(v), size=9.5, b=b, align=TA_RIGHT)] for k, v, b in (
        ("Orders", t["orders"], False), ("Bills without an order", t["bills_without_order"], False),
        ("Received", t["received"], False), ("Waiting for check", t["waiting_check"], False),
        ("Outstanding", t["outstanding"], True))]
    st_tbl = Table(summ, colWidths=[45 * mm, 35 * mm])
    st_tbl.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, line), ("LINEABOVE", (0, -1), (-1, -1), 0.6, line),
                                ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story += [st_tbl, Spacer(1, 4 * mm)]
    hdr = ("Date", "Reference", "Details", "Debit", "Credit", "Balance")
    rows = [[para(h, size=8, b=True, color=colors.white, align=TA_RIGHT if i >= 3 else 0) for i, h in enumerate(hdr)]]
    for e in data["entries"]:
        det = e["details"] + (f" ({e['status']})" if e["kind"] != "order" or e["status"] == "Cancelled" else "")
        rows.append([para(e["date"].strftime("%d-%m-%Y")), para(e["ref"]), para(det),
                     para(rs(e["debit"]) if e["debit"] else "", align=TA_RIGHT),
                     para(rs(e["credit"]) if e["credit"] else "", align=TA_RIGHT),
                     para(rs(e["balance"]), align=TA_RIGHT)])
    tbl = Table(rows, colWidths=[18 * mm, 26 * mm, W - 116 * mm, 24 * mm, 24 * mm, 24 * mm], repeatRows=1)
    tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), brand), ("GRID", (0, 0), (-1, -1), 0.4, line),
                             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 2),
                             ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story.append(tbl)
    doc.build(story)
    return buf.getvalue(), party_filename(f"Ledger {c['name']}", fallback="ledger")
