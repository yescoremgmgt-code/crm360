"""v2.98 (Boss, 28 Dec 2026): record a bill made in other software (e.g. Tax Invoice 3685 of 05-11-2026).

Flow (the Boss, Satish Sir, Lallan Sir — management):
Digital Marketing bills only for now (a printing bill would need its production steps).

1. read: upload the bill's PDF. The CRM reads number, date, party, GSTIN, address, lines, GST and totals, and finds
   the party if it is already in the CRM (same GSTIN, or a similar name) so the bill joins that party's ledger.
2. record: after checking the form, the CRM makes
   - a Digital Marketing sales order for it, already submitted and waiting for payment, with the
     chosen salesperson (or the person recording it) and the original PDF attached; and
   - the bill itself under ITS OWN number (it never takes a number from the CRM's 3861 series), marked
     "From other software", linked to that order.
   The balance shows in the client ledger; payments are added on the order as usual. A Digital Marketing order is
   completed once the payments cover it.
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from datetime import date, datetime, time, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Invoice, OrderFile, SalesOrder, User
from app.services import billing, order_items
from app.services import orders as base
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, ServiceError
from app.services.notifications import active_admin_ids, notify
from app.services.order_import import DATE_RE, GSTIN_RE, MONEY_RE, PHONE_RE, _date, _find, _lines, _num, _region

MAX_PDF = 10 * 1024 * 1024
IST = ZoneInfo("Asia/Kolkata")
NUMBER_RE = re.compile(r"^[A-Za-z0-9/_.-]{1,30}$")


def can_use(user: User) -> bool:
    return billing.is_manager(user)


def _need(user: User) -> None:
    if not can_use(user):
        raise ForbiddenError("Only the Boss, Satish Sir and Lallan Sir can record bills from other software.")


# ----------------------------------------------------------------------------- reading the PDF

def _items(words: list[dict]) -> list[dict]:
    """Lines of a "Tax Invoice": # | Item name | (HSN) | Quantity | Unit | Price/ Unit | GST | Amount."""
    head = _find(words, "Item", "name") or _find(words, "Item") or _find(words, "Particulars") \
        or _find(words, "Description")
    if head is None:
        return []
    band = [w for w in words if abs(w["top"] - head["top"]) <= 6]
    cols: dict[str, float] = {}
    for w in sorted(band, key=lambda w: w["x0"]):
        t = w["text"].lower().rstrip(":")
        if t in ("quantity", "qty") and "qty" not in cols:
            cols["qty"] = w["x0"]
        elif t in ("hsn", "hsn/sac", "sac") and "hsn" not in cols:
            cols["hsn"] = w["x0"]
        elif t.startswith("price") or t == "rate":
            cols.setdefault("rate", w["x0"])
        elif t == "unit" and "rate" not in cols and "unit" not in cols:
            cols["unit"] = w["x0"]
        elif t in ("gst", "tax") and "gst" not in cols:
            cols["gst"] = w["x0"]
        elif t == "amount":
            cols["amount"] = w["x0"]
    if "qty" not in cols:
        return []
    name_end = min(v for v in cols.values()) - 4
    header_bottom = max(w["bottom"] for w in band)
    total = next((w for w in sorted(words, key=lambda w: w["top"])
                  if w["text"].lower() == "total" and w["top"] > header_bottom and w["x0"] < name_end), None)
    end = total["top"] - 2 if total else header_bottom + 400
    body = [w for w in words if header_bottom < w["top"] < end]
    anchors = sorted((w for w in body if w["x1"] < head["x0"] + 2 and re.fullmatch(r"\d{1,3}\.?", w["text"])),
                     key=lambda w: w["top"])
    if not anchors:
        return []
    rows: list[list[dict]] = [[] for _ in anchors]
    for w in body:
        if w in anchors:
            continue
        i = min(range(len(anchors)), key=lambda k: abs(anchors[k]["top"] - w["top"]))
        rows[i].append(w)
    order = sorted(cols.items(), key=lambda kv: kv[1])

    def col_of(w: dict) -> str:
        if w["x1"] <= name_end + 2:
            return "item"
        mid = (w["x0"] + w["x1"]) / 2
        key = order[0][0]
        for k, x in order:  # the last column that starts left of the word's middle (headers are near-aligned)
            if x - 18 <= mid:
                key = k
        return key

    out = []
    for r in rows:
        cell: dict[str, list[dict]] = {}
        for w in r:
            cell.setdefault(col_of(w), []).append(w)
        txt = {k: " ".join(x["text"] for x in sorted(v, key=lambda w: (round(w["top"]), w["x0"]))).strip()
               for k, v in cell.items()}
        desc = " ".join(txt.get("item", "").split())
        if not desc:
            continue
        qty_unit = txt.get("qty", "") + " " + txt.get("unit", "")
        m = re.search(r"(\d+(?:\.\d+)?)", qty_unit.replace(",", ""))
        qty = Decimal(m.group(1)) if m else None
        unit = re.sub(r"[\d.,]+", "", qty_unit).strip() or "pcs"
        money = re.findall(MONEY_RE, txt.get("rate", ""))
        rate = _num(money[0]) if money else None
        g = re.search(r"\((\d+(?:\.\d+)?)\s*%\)", " ".join(txt.values())) or re.search(r"(\d+(?:\.\d+)?)\s*%",
                                                                                    txt.get("gst", ""))
        gst = Decimal(g.group(1)) if g else None
        amt = re.findall(MONEY_RE, txt.get("amount", ""))
        out.append({"description": desc[:1000], "hsn": (txt.get("hsn") or "").strip()[:10] or None,
                    "quantity": qty, "unit": unit[:20], "rate": rate,
                    "gst_rate": int(gst) if gst is not None else None,
                    "line_total": _num(amt[-1]) if amt else None})
    return out


def parse(data: bytes) -> dict:
    import pdfplumber

    errors: list[str] = []
    warnings: list[str] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if not pdf.pages:
                return {"errors": ["The PDF has no pages."], "warnings": [], "items": []}
            page = pdf.pages[0]
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            text = page.extract_text() or ""
            width = page.width
            if len(pdf.pages) > 1:
                warnings.append("More than one page: only the first page's lines were read — check them.")
    except Exception:  # noqa: BLE001
        return {"errors": ["This file couldn't be read as a PDF."], "warnings": [], "items": []}
    if len(words) < 10:
        return {"errors": ["No text found (a scanned PDF?). Fill the form by hand."], "warnings": [], "items": []}

    def rx(pattern: str) -> str | None:
        m = re.search(pattern, text, re.I)
        return m.group(1).strip() if m else None

    out: dict = {"seller": (_lines(words)[0] if words else "")[:200]}
    out["invoice_no"] = rx(r"(?:Invoice|Bill)\s*No\.?\s*:?\s*([A-Za-z0-9/_.-]+)")
    out["invoice_date"] = _date(rx(r"(?<!Due )\bDate\s*:?\s*" + DATE_RE))

    # The party ("Bill To" / "Billed To" / "Buyer"), left column down to the lines table
    bt = _find(words, "Bill", "To") or _find(words, "Billed", "To") or _find(words, "Buyer")
    head = _find(words, "Item", "name") or _find(words, "Item")
    if bt:
        right = [w for w in words if abs(w["top"] - bt["top"]) <= 4 and w["x0"] > bt["x0"] + 60]
        x_end = min((w["x0"] for w in right), default=width * 0.38) - 4
        bottom = head["top"] - 4 if head and head["top"] > bt["top"] else bt["top"] + 140
        block = _region(words, bt["x0"] - 2, x_end, bt["bottom"] + 1, bottom)
        if block:
            out["customer_name"] = block[0][:200]
            addr = []
            for ln in block[1:]:
                gst = GSTIN_RE.search(ln.upper().replace(" ", ""))
                ph = PHONE_RE.search(ln)
                if gst:
                    out["customer_gstin"] = gst.group(1)
                elif re.match(r"state\s*:", ln, re.I):
                    out["customer_state"] = re.sub(r"^state\s*:\s*(\d{2}\s*-\s*)?", "", ln, flags=re.I).strip()[:60]
                elif ph and re.search(r"(ph|mob|contact|tel)", ln, re.I):
                    out["customer_phone"] = re.sub(r"[\s-]", "", ph.group(2))
                elif re.match(r"email\s*:", ln, re.I):
                    pass
                else:
                    addr.append(ln)
            if addr:
                out["customer_address"] = "\n".join(addr)[:1000]
    if not out.get("customer_name"):
        errors.append("The party (Bill To) wasn't found — fill it in.")
    if not out.get("customer_gstin"):  # anywhere below the seller's own GSTIN
        found = GSTIN_RE.findall(text.upper())
        if len(found) > 1:
            out["customer_gstin"] = found[1]

    items = _items(words)
    out["items"] = items
    if not items:
        errors.append("No bill lines were found — add them by hand.")
    cur = r"\s*[^\d\s]{0,2}\s*"
    totals = re.findall(r"(?:^|\s)Total" + cur + MONEY_RE + r"(?=\s|$)", text)
    out["grand_total"] = _num(totals[-1]) if totals else None
    out["received"] = _num(rx(r"Received" + cur + MONEY_RE))
    out["balance"] = _num(rx(r"Balance" + cur + MONEY_RE))
    if not out.get("invoice_no"):
        errors.append("Bill number not found — type it in.")
    if not out.get("invoice_date"):
        errors.append("Bill date not found — choose it.")
    if out.get("received"):
        warnings.append(f"The bill shows ₹{out['received']:,} received: after saving, add that payment on the order.")
    out["errors"], out["warnings"] = errors, warnings
    return out


def matches(db: Session, gstin: str | None, name: str | None) -> list[dict]:
    """Parties already in the CRM with the same GSTIN or a similar name (one per phone number)."""
    from app.services.client_ledger import digits10

    conds = []
    if gstin:
        conds.append(func.upper(SalesOrder.gstin) == gstin.upper())
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name or "") if len(w) >= 3
             and w.lower() not in ("pvt", "ltd", "private", "limited", "the", "and", "llp")]
    if words:
        conds.append(SalesOrder.customer_name.ilike(f"%{words[0]}%"))
    if not conds:
        return []
    found: dict[str, dict] = {}
    for o in db.scalars(select(SalesOrder).where(or_(*conds), SalesOrder.stage != "cancelled", SalesOrder.parent_id.is_(None))
                        .order_by(SalesOrder.created_at.desc()).limit(100)):
        key = digits10(o.customer_phone)
        if len(key) < 7:
            continue
        same_gst = bool(gstin and o.gstin and o.gstin.upper() == gstin.upper())
        c = found.setdefault(key, {"phone": o.customer_phone, "name": o.customer_name, "gstin": o.gstin,
                                   "address": o.billing_address, "city": o.city, "orders": 0,
                                   "same_gstin": same_gst, "last_order": o.order_code})
        c["orders"] += 1
        c["same_gstin"] = c["same_gstin"] or same_gst
        c["gstin"] = c["gstin"] or o.gstin
    bconds = []
    if gstin:
        bconds.append(func.upper(Invoice.customer_gstin) == gstin.upper())
    if words:
        bconds.append(Invoice.customer_name.ilike(f"%{words[0]}%"))
    for inv in db.scalars(select(Invoice).where(or_(*bconds), Invoice.status == "issued").limit(50)):
        key = digits10(inv.customer_phone)
        if len(key) < 7 or key in found:
            continue
        found[key] = {"phone": inv.customer_phone, "name": inv.customer_name, "gstin": inv.customer_gstin,
                      "address": inv.customer_address, "city": None, "orders": 0,
                      "same_gstin": bool(gstin and inv.customer_gstin and inv.customer_gstin.upper() == gstin.upper()),
                      "last_order": None}
    return sorted(found.values(), key=lambda c: (not c["same_gstin"], -c["orders"]))[:10]


def read(db: Session, user: User, data: bytes) -> dict:
    _need(user)
    if not data or len(data) > MAX_PDF:
        raise ServiceError("Upload the bill's PDF (up to 10 MB).")
    if not data.startswith(b"%PDF"):
        raise ServiceError("That isn't a PDF file.")
    p = parse(data)
    p["parties"] = matches(db, p.get("customer_gstin"), p.get("customer_name"))
    if p.get("invoice_no"):
        dup = db.scalar(select(Invoice).where(Invoice.invoice_no == p["invoice_no"], Invoice.status == "issued"))
        if dup is not None:
            p["warnings"].append(f"A bill no. {dup.invoice_no} is already in the CRM ({billing.BUSINESSES[dup.business]}, "
                                 f"{dup.customer_name}) — check you aren't recording it twice.")
    return p


# ----------------------------------------------------------------------------- saving

def _clean_phone(v: str | None) -> str:
    v = re.sub(r"[^\d+]", "", v or "")
    if len(re.sub(r"\D", "", v)) < 10:
        raise ServiceError("Enter the party's phone number (10 digits) — the client ledger is kept by phone.",
                           field="customer_phone")
    return v[:20]


def record(db: Session, user: User, data: dict, pdf: bytes, filename: str, *, ip: str | None) -> dict:
    _need(user)
    if not pdf or not pdf.startswith(b"%PDF") or len(pdf) > MAX_PDF:
        raise ServiceError("Attach the bill's PDF (up to 10 MB).")
    business = data.get("business") or ""
    if business not in billing.BUSINESSES:
        raise ServiceError("Choose the business the bill belongs to.", field="business")
    number = " ".join((data.get("invoice_no") or "").split())
    if not NUMBER_RE.match(number):
        raise ServiceError("Enter the bill number exactly as on the bill (letters, digits, / - only).",
                           field="invoice_no")
    if db.scalar(select(Invoice.id).where(Invoice.business == business, Invoice.invoice_no == number)):
        raise ServiceError(f"Bill no. {number} of {billing.BUSINESSES[business]} is already in the CRM.",
                           field="invoice_no")
    inv_date = data.get("invoice_date")
    if isinstance(inv_date, str):
        inv_date = date.fromisoformat(inv_date)
    if not inv_date:
        raise ServiceError("Choose the bill date.", field="invoice_date")
    if inv_date > billing.today():
        raise ServiceError("The bill date can't be in the future.", field="invoice_date")
    order_type = "digital"  # Digital Marketing bills only for now (Boss, 28 Dec 2026)
    phone = _clean_phone(data.get("customer_phone"))
    name = " ".join((data.get("customer_name") or "").split())
    if len(name) < 2:
        raise ServiceError("Enter the party's name.", field="customer_name")
    lines = data.get("items") or []
    if not lines or len(lines) > 30:
        raise ServiceError("Add 1 to 30 bill lines.", field="items")
    gstin = (data.get("customer_gstin") or "").strip().upper() or None

    # The salesperson: chosen, or the person recording it
    sp = user
    if data.get("salesperson_id"):
        sp = db.get(User, int(data["salesperson_id"]))
        if sp is None or not sp.is_active or "salesperson" not in (sp.work_roles or []):
            raise ServiceError("Choose an active salesperson.", field="salesperson_id")

    # Check the bill's maths before anything is saved
    code = gstin[:2] if gstin else billing.state_code_for(data.get("customer_state"))
    prof = db.get(billing.BillingProfile, business)
    if prof is None or not prof.is_active:
        raise ServiceError(f"{billing.BUSINESSES[business]}'s billing details aren't set up yet (Settings → Billing "
                           "businesses).", field="business")
    if not code or code not in billing.STATES:
        raise ServiceError("Choose the party's state (it decides CGST + SGST or IGST).", field="customer_state")
    bill_items = [{"description": ln.get("description"), "hsn": ln.get("hsn"), "quantity": ln.get("quantity"),
                   "unit": ln.get("unit") or ("Month" if order_type == "digital" else "pcs"), "rate": ln.get("rate"),
                   "discount": 0, "gst_rate": ln.get("gst_rate")} for ln in lines]
    computed, tot = billing.compute(bill_items, code == prof.state_code)
    expected = data.get("expected_total")
    if expected not in (None, ""):
        if abs(Decimal(str(expected)) - tot["grand_total"]) > Decimal("1"):
            raise ServiceError(f"These lines come to ₹{tot['grand_total']:,} but the bill's total is "
                               f"₹{Decimal(str(expected)):,}. Check quantity, rate and GST.", field="items")

    # 1. The sales order
    values: dict = {
        "customer_name": name[:200], "customer_phone": phone, "gstin": gstin,
        "billing_address": (data.get("customer_address") or "").strip()[:2000] or None,
        "state": billing.STATES.get(code), "tax_mode": "exclusive",
        "items": [{"product": (ln.get("service") or ln.get("description") or "").strip()[:160],
                   "product_details": (ln.get("description") or "").strip()[:5000],
                   "quantity": max(int(Decimal(str(c["quantity"]))), 1) if order_type == "printing" else 1,
                   "unit": c["unit"] if order_type == "printing" else None,
                   "amount": c["taxable"], "gst_rate": c["gst_rate"]}
                  for ln, c in zip(lines, computed)],
        "special_instructions": f"Bill no. {number} of {inv_date:%d-%m-%Y} made in other software"
                                f"{' (' + data['seller'] + ')' if data.get('seller') else ''}.",
    }
    if order_type == "digital":
        from app.services import dm_services

        dm_services.prepare(values)
    items = base._take_items(values)
    o = SalesOrder(salesperson_id=sp.id, created_by_id=user.id, customer_name="", customer_phone="", product="",
                   quantity=1)
    o.order_type = order_type
    base._apply(o, values)
    when = datetime.combine(inv_date, time(10, 0), IST).astimezone(timezone.utc)
    o.created_at = when  # the order belongs to the bill's month
    db.add(o)
    db.flush()
    db.refresh(o)
    order_items.sync_order(o, items)
    db.flush()
    base._event(db, o, user, "order.created", frm=("", ""), ip=ip,
                details={"salesperson_id": sp.id, "from_other_bill": number,
                         **({"order_type": "Digital Marketing"} if order_type == "digital" else {})})
    before = (o.stage, o.stage_status)
    o.stage, o.stage_status = "billing", "awaiting_bill"
    o.submitted_at = when
    o.submit_count += 1
    base._event(db, o, user, "order.submitted", frm=before, ip=ip,
                remarks=f"Recorded from bill no. {number} made in other software")

    # The original PDF, kept with the order
    stored = f"{uuid.uuid4().hex}.pdf"
    d = base.order_dir(o.id)
    d.mkdir(parents=True, exist_ok=True)
    (d / stored).write_bytes(pdf)
    f = OrderFile(order_id=o.id, category="bill", original_filename=(filename or f"Bill {number}.pdf")[:255],
                  stored_filename=stored, content_type="application/pdf", size_bytes=len(pdf),
                  sha256=hashlib.sha256(pdf).hexdigest(), uploaded_by_id=user.id)
    db.add(f)
    db.flush()

    # 2. The bill, under its own number
    inv = billing.create(db, user, {
        "business": business, "order_id": o.id, "invoice_date": inv_date, "customer_name": name,
        "customer_address": data.get("customer_address"), "customer_gstin": gstin, "customer_phone": phone,
        "customer_state": billing.STATES.get(code), "items": bill_items,
        "notes": (data.get("notes") or "").strip() or None,
    }, ip=ip, other={"invoice_no": number, "original_file_id": f.id})
    base._event(db, o, user, "order.billed", ip=ip,
                details={"invoice_no": inv.invoice_no, "amount": str(inv.grand_total), "other_software": True})
    if order_type == "digital":
        from app.services import dm_services

        dm_services.maybe_complete(db, user, o)
    log_activity(db, actor_id=user.id, action="billing.other_recorded", entity_type="invoice", entity_id=inv.id,
                 details={"invoice_no": number, "business": billing.BUSINESSES[business], "customer": name,
                          "order": o.order_code, "grand_total": str(inv.grand_total)}, ip_address=ip)
    who = [i for i in active_admin_ids(db) if i != user.id]
    notify(db, who, type="billing.invoice", title=f"Bill {number} (other software) recorded · ₹{inv.grand_total:,}",
           body=f"{name} · {o.order_code} · by {user.full_name}", actor_id=user.id, for_admin=True,
           link=f"/admin/bills/{inv.id}")
    if sp.id != user.id:
        notify(db, [sp.id], type="billing.invoice", title=f"Bill {number} recorded on your order {o.order_code}",
               body=f"{name} · ₹{inv.grand_total:,} · made in other software", actor_id=user.id,
               link=f"/employee/orders/{o.id}")
    return {"bill_id": inv.id, "invoice_no": inv.invoice_no, "order_id": o.id, "order_code": o.order_code,
            "grand_total": inv.grand_total}
