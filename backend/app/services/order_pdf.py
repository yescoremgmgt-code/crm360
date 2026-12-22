"""v2.13: sales order PDF — customer copy (with prices, payments received and balance).

Who can download it: the order's salesperson, the Boss, management (Satish, Lallan Sir) and Accounts.
Production staff can open orders but never get this PDF, so they don't see prices.
"""
from __future__ import annotations

import io
import re
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from sqlalchemy.orm import Session

from app.models import BillingProfile, SalesOrder, User
from app.services import order_items, order_payments
from app.services import orders as base
from app.services.errors import ForbiddenError
from app.services.estimates import ROOT, _fonts, _qty, _rs

ZERO = Decimal("0")

# ---- How dark / big the printed sales order is (v2.17.4: darker and slightly larger, so it prints clearly) ----
PRINT_INK = "#000000"       # main text (was #0f172a)
PRINT_MUTED = "#333333"     # labels and product specifications (was a light grey #64748b)
PRINT_LINES = "#9ca3af"     # table and box lines (was #cbd5e1)
PRINT_SIZE_BUMP = 0.5       # added to every font size, in points (0 = original sizes)
MODES = {"upi": "UPI", "bank": "Bank transfer", "cash": "Cash", "cheque": "Cheque", "card": "Card"}


def can_download(user: User, o: SalesOrder) -> bool:
    return (base.is_admin(user) or base.has_role(user, "management") or base.has_role(user, "accounts")
            or o.salesperson_id == user.id)


def order_date(o: SalesOrder) -> date:
    if o.old_order_date:
        return o.old_order_date
    from zoneinfo import ZoneInfo

    when = o.submitted_at or o.created_at
    return when.astimezone(ZoneInfo("Asia/Kolkata")).date()


def filename(o: SalesOrder) -> str:
    """v2.22: the file is named after the customer / party only."""
    return party_filename(o.customer_name, fallback=o.order_code)


def disposition(kind: str, name: str) -> str:
    """Content-Disposition that keeps non-English names (UTF-8) with a plain-ASCII fallback."""
    from urllib.parse import quote

    ascii_name = name.encode("ascii", "ignore").decode().strip() or "order.pdf"
    if ascii_name.lower() == ".pdf":
        ascii_name = "order.pdf"
    return f"{kind}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


def party_filename(name: str | None, *, fallback: str) -> str:
    import unicodedata

    keep = (c for c in (name or "") if c.isalnum() or c in " .-_&" or unicodedata.category(c).startswith("M"))
    safe = " ".join("".join(keep).split())[:60].strip(" .")
    return f"{safe or fallback}.pdf"


def pdf(db: Session, user: User, o: SalesOrder) -> bytes:
    if not can_download(user, o):
        raise ForbiddenError("Only the salesperson, management and accounts can download the sales order PDF.")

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
    seller = "Yes Print"  # v2.14: the sales order shows Yes Print only — no company legal name or GSTIN
    ink, muted, line, brand = (colors.HexColor(PRINT_INK), colors.HexColor(PRINT_MUTED), colors.HexColor(PRINT_LINES),
                               colors.HexColor("#1e3a8a"))

    def st(size=9, b=False, color=ink, align=0):
        size = size + PRINT_SIZE_BUMP
        return ParagraphStyle("s", fontName=bold if b else font, fontSize=size, leading=size * 1.35,
                              textColor=color, alignment=align)

    def para(txt, **kw):
        txt = str(txt)
        if "<br/><font" not in txt:  # our own small markup (GST % under the amount) is kept as is
            txt = escape(txt).replace("\n", "<br/>")
        return Paragraph(txt, st(**kw))

    # v2.84 (Boss, 21 Dec 2026): product details as labelled points instead of comma-joined lines
    def point(label: str | None, value: str | None, *, level: int = 0, size: float = 8.3) -> Paragraph:
        sz = size + PRINT_SIZE_BUMP
        style = ParagraphStyle("pt", fontName=font, fontSize=sz, leading=sz * 1.35, textColor=ink,
                               leftIndent=(9 + 9 * level), bulletIndent=(1 + 9 * level), spaceBefore=0.6,
                               bulletFontName=bold, bulletFontSize=sz)
        txt = f'<font name="{bold}">{escape(label)}:</font> ' if label else ""
        txt += escape(value or "")
        return Paragraph(txt, style, bulletText="•" if level == 0 else "–")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Sales order {o.order_code}", author=seller)
    W = A4[0] - 28 * mm
    story = []

    # Header
    logo = ROOT / "frontend" / "public" / "brand" / "logo.png"
    seller_lines = [para(seller, size=15, b=True, color=brand)]
    if p:
        seller_lines.append(para(p.address, size=8.5))
        contact = " · ".join(x for x in (f"Ph: {p.phone}" if p.phone else None, p.email) if x)
        if contact:
            seller_lines.append(para(contact, size=8.5))
    left = Image(str(logo), width=22 * mm, height=22 * mm * 784 / 900) if logo.exists() else ""
    head = Table([[left, seller_lines, para("SALES ORDER", size=16, b=True, color=brand, align=TA_RIGHT)]],
                 colWidths=[26 * mm, W - 26 * mm - 50 * mm, 50 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("LINEBELOW", (0, 0), (-1, 0), 1.2, brand), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [head, Spacer(1, 5 * mm)]

    # Customer + order details
    cust = [para("Customer", size=8, color=muted), para(o.customer_name, size=10.5, b=True)]
    if o.customer_company:
        cust.append(para(o.customer_company, size=9))
    place = ", ".join(x for x in (o.city, o.state) if x) + (f" - {o.pincode}" if o.pincode else "")
    for x in (o.billing_address, place.strip(" ,-"), f"Ph: {o.customer_phone}" if o.customer_phone else None,
              o.customer_email, f"GSTIN: {o.gstin}" if o.gstin else None):
        if x:
            cust.append(para(x, size=9))
    if o.shipping_address and o.shipping_address.strip() != (o.billing_address or "").strip():
        cust += [Spacer(1, 2 * mm), para("Deliver to", size=8, color=muted), para(o.shipping_address, size=9)]
    sp = o.salesperson
    info_rows = [("Order no.", o.order_code)]
    if o.is_old and o.old_order_no:
        info_rows.append(("Old order no.", o.old_order_no))
    info_rows.append(("Order date", order_date(o).strftime("%d %b %Y")))
    if o.tax_mode:
        info_rows.append(("Prices", "Inclusive of GST" if o.tax_mode == "inclusive" else "GST extra"))
    if o.delivery_mode:
        info_rows.append(("Delivery mode", o.delivery_mode))
    if getattr(o, "delivery_charges", None):  # v2.85
        info_rows.append(("Delivery charges", base.DELIVERY_CHARGES.get(o.delivery_charges, o.delivery_charges)))
    if sp:
        info_rows.append(("Salesperson", sp.full_name + (f" ({sp.phone})" if getattr(sp, "phone", None) else "")))
    info = Table([[para(k, size=8.5, color=muted), para(v, size=9, b=k == "Order no.")] for k, v in info_rows],
                 colWidths=[25 * mm, 55 * mm])
    info.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    box = Table([[cust, info]], colWidths=[W - 82 * mm, 82 * mm])
    box.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.6, line),
                             ("LINEAFTER", (0, 0), (0, 0), 0.6, line), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [box, Spacer(1, 5 * mm)]

    # Products
    items = [order_items.item_dict(it) for it in o.items] or [order_items.from_order(o) | {"position": 1}]
    if len(items) == 1 and items[0].get("amount") is None and o.amount_total is not None and o.tax_mode != "exclusive":
        items[0]["amount"] = o.amount_total
    taxed = all(it.get("line_total") is not None for it in items)
    heads = ("#", "Product & specification", "Qty", "Rate", "Before GST", "GST", "Amount") if taxed else \
        ("#", "Product & specification", "Qty", "Rate", "Amount")
    rows = [[para(h, size=8.5, b=True, color=colors.white, align=TA_RIGHT if i >= 2 else 0)
             for i, h in enumerate(heads)]]
    for n, it in enumerate(items, start=1):
        cell = [para(it["product"], size=9.5, b=True)] + _detail_points(it, point)
        row = [para(n, size=9), cell, para(f"{_qty(it['quantity'])} {it['unit']}", size=8.5, align=TA_RIGHT),
               para(_rs(it["rate"], rupee) if it["rate"] is not None else "—", size=8.5, align=TA_RIGHT)]
        if taxed:
            pct = f"{Decimal(str(it['gst_rate'])).normalize():f}%"
            row += [para(_rs(it["taxable"], rupee), size=8.5, align=TA_RIGHT),
                    para(f"{_rs(it['gst'], rupee)}<br/><font size=7.5 color='{PRINT_MUTED}'>@ {pct}</font>", size=8.5, align=TA_RIGHT),
                    para(_rs(it["line_total"], rupee), size=8.5, align=TA_RIGHT)]
        else:
            row.append(para(_rs(it["amount"], rupee) if it["amount"] is not None else "—", size=8.5, align=TA_RIGHT))
        rows.append(row)
    if taxed:
        widths = [7 * mm, None, 20 * mm, 18 * mm, 24 * mm, 21 * mm, 25 * mm]
    else:
        widths = [8 * mm, None, 26 * mm, 24 * mm, 30 * mm]
    widths[1] = W - sum(w for w in widths if w)
    table = Table(rows, colWidths=widths, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), brand), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, line), ("BOX", (0, 0), (-1, -1), 0.6, line),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.append(table)

    # Amounts: order amount, payments received (confirmed only), balance
    pays = [x for x in order_payments.payments(db, o) if x.status == "verified"]
    received = sum((x.amount for x in pays), ZERO)
    trows = []
    if o.amount_total is not None:
        if taxed:
            by_rate: dict[Decimal, Decimal] = {}
            for it in items:
                r = Decimal(str(it["gst_rate"])).normalize()
                by_rate[r] = by_rate.get(r, ZERO) + Decimal(str(it["gst"]))
            trows.append([para("Amount before GST", size=9, align=TA_RIGHT),
                          para(_rs(sum((Decimal(str(it["taxable"])) for it in items), ZERO), rupee), size=9, align=TA_RIGHT)])
            for r, g in sorted(by_rate.items()):
                trows.append([para(f"GST @ {r:f}%", size=9, align=TA_RIGHT), para(_rs(g, rupee), size=9, align=TA_RIGHT)])
            items_sum = sum((Decimal(str(it["line_total"])) for it in items), ZERO)
        else:
            items_sum = order_items.total(items)
        if items_sum is not None and items_sum != o.amount_total:
            trows.append([para("Products total", size=9, align=TA_RIGHT), para(_rs(items_sum, rupee), size=9, align=TA_RIGHT)])
        trows.append([para("Total sales amount", size=10.5, b=True, align=TA_RIGHT),
                      para(_rs(o.amount_total, rupee), size=10.5, b=True, align=TA_RIGHT)])
    # v2.22: payment box — total, the advance typed in the order, any further payments, balance and status
    advance = Decimal(str(o.advance)) if o.advance is not None else ZERO
    paid = max(advance, received)  # the advance is normally also a recorded payment: never count it twice
    trows.append([para("Advance received", size=10, align=TA_RIGHT), para("- " + _rs(advance, rupee), size=10, align=TA_RIGHT)])
    if received > advance:
        trows.append([para("Further payments received", size=9, align=TA_RIGHT),
                      para("- " + _rs(received - advance, rupee), size=9, align=TA_RIGHT)])
    if o.amount_total is not None:
        due = o.amount_total - paid
        status = "PAID" if due <= 0 else ("PARTLY PAID" if paid > 0 else "UNPAID")
        trows.append([para(f"Balance due · {status}", size=11, b=True, align=TA_RIGHT),
                      para(_rs(max(due, ZERO), rupee), size=11, b=True, align=TA_RIGHT)])
    if trows:
        tt = Table(trows, colWidths=[W - 40 * mm, 40 * mm])
        tt.setStyle(TableStyle([("LINEABOVE", (0, -1), (-1, -1), 0.8, ink), ("TOPPADDING", (0, 0), (-1, -1), 2),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        story.append(tt)
        if o.amount_total is not None:
            story.append(para("Order amount: " + amount_in_words(Decimal(str(o.amount_total))), size=8.5, color=muted,
                              align=TA_RIGHT))
    story.append(Spacer(1, 5 * mm))

    # Notes for the customer
    notes = [("Design", o.design_requirements), ("Delivery instructions", o.delivery_instructions),
             ("Special instructions", o.special_instructions)]
    for title, text in notes:
        lines = [x.strip(" -•\t") for x in (text or "").splitlines() if x.strip(" -•\t")]
        if lines:  # v2.84: one point per line
            story += [para(title, size=9, b=True)]
            story += [point(None, x, size=8.8) for x in lines] if len(lines) > 1 else [para(lines[0], size=8.8, b=True, color=ink)]
            story += [Spacer(1, 2.5 * mm)]

    # v2.23: no customer signature on the sales order
    sign = Table([["", [para(f"For {seller}", size=9, b=True, align=TA_RIGHT), Spacer(1, 12 * mm),
                        para("Authorised signatory", size=8, color=muted, align=TA_RIGHT)]]],
                 colWidths=[W / 2, W / 2])
    story += [Spacer(1, 4 * mm), KeepTogether(sign), Spacer(1, 3 * mm),
              para("This is a sales order confirmation, not a tax invoice. The GST bill is issued after full payment.",
                   size=7.5, color=muted, align=1)]
    doc.build(story)
    return buf.getvalue()


def _split_details(text: str | None) -> list[str]:
    """v2.84: the salesperson's free text, one point per line or comma (not inside numbers like 1,000)."""
    parts = re.split(r"\n|;|,(?!\d)", text or "")
    out = [x.strip(" -•\t.") for x in parts if x.strip(" -•\t.")]
    return [x[0].upper() + x[1:] for x in out]


def _detail_points(it: dict, point) -> list:
    """The product's specification as labelled points; empty ones are left out."""
    def join(*xs) -> str | None:
        return " · ".join(str(x) for x in xs if x) or None

    lam = None
    if it.get("lamination") and it["lamination"] != "None":
        lam = it["lamination"] + (f" ({it['lamination_sides']})" if it.get("lamination_sides") else "")
    files = ", ".join(base.file_option_labels(it.get("file_options"))) or None  # v2.85: "Both pocket"
    out = [point(label, value) for label, value in (
        ("Size", it.get("finished_size")),
        ("Paper", join(it.get("paper_type"), f"{it['gsm']} GSM" if it.get("gsm") else None)),
        ("Paper size", it.get("paper_size")),
        ("Printing", join(it.get("printing_colours"), it.get("printing_sides"))),
        ("Lamination", lam),
        ("Finishing", it.get("finishing")),
        ("File cover", files),
    ) if value]
    details = _split_details(it.get("product_details"))
    if len(details) == 1:
        out.append(point("Details", details[0]))
    elif details:
        out.append(point("Details", None))
        out += [point(None, d, level=1) for d in details]
    return out
