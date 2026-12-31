"""GST bills (tax invoices), v2.7.

- One billing profile per business (seller details), set by the Boss.
- A bill can be made from a sales order (customer and product filled in) or on its own (other businesses).
- GST: same state as the seller → CGST + SGST (half each); another state → IGST. The customer's state comes from
  their GSTIN (first two digits) when given, otherwise from the chosen state.
- Numbers: PREFIX/2026-27/0001, per business per financial year (April–March), never repeated or reused.
- An issued bill is never edited (the database refuses it). Mistakes: cancel with a reason, then make a new one.
- Who: the Boss and management see and make all bills; a salesperson makes and sees bills for their own orders
  (and bills they made). Only the Boss and management can cancel.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import BillEditRequest, BillingProfile, Invoice, InvoiceItem, InvoiceVersion, SalesOrder, User
from app.models.enums import UserRole
from app.services import orders as order_svc
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify

BUSINESSES = {
    "yes_print": "Yes Print",
    "yce_network": "YCE Network",
    "yes_to_pharma": "Yes To Pharma",
    "topfivebestrated": "topfivebestrated.com",
    "other": "Other",
}
GST_RATES = (0, 5, 12, 18, 28)
# GST state codes
STATES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka",
    "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry",
    "35": "Andaman and Nicobar Islands", "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh",
}
GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z0-9]{10}[0-9A-Z]Z[0-9A-Z]$")
CENT = Decimal("0.01")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def money(v) -> Decimal:
    return Decimal(str(v)).quantize(CENT, rounding=ROUND_HALF_UP)


def fy_of(d: date) -> str:
    start = d.year if d.month >= 4 else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def state_code_for(name: str | None) -> str | None:
    if not name:
        return None
    n = re.sub(r"[^a-z]", "", name.lower())
    for code, label in STATES.items():
        if re.sub(r"[^a-z]", "", label.lower()) == n:
            return code
    aliases = {"jk": "01", "hp": "02", "pb": "03", "chd": "04", "uk": "05", "hr": "06", "newdelhi": "07", "ncr": "07",
               "rj": "08", "up": "09", "mp": "23", "mh": "27", "orissa": "21", "pondicherry": "34", "tn": "33",
               "ap": "37", "ts": "36", "wb": "19", "ka": "29", "gj": "24"}
    return aliases.get(n)


# ----------------------------------------------------------------------------- amount in words (Indian system)

_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n: int) -> str:
    return _ONES[n] if n < 20 else (_TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else ""))


def _three(n: int) -> str:
    h, r = divmod(n, 100)
    return " ".join(x for x in ((_ONES[h] + " Hundred") if h else "", _two(r) if r else "") if x)


def amount_in_words(amount: Decimal) -> str:
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    if rupees == 0 and paise == 0:
        return "Rupees Zero Only"
    parts = []
    crore, rupees = divmod(rupees, 10_000_000)
    lakh, rupees = divmod(rupees, 100_000)
    thousand, rest = divmod(rupees, 1000)
    if crore:
        parts.append((amount_in_words(Decimal(crore)).replace("Rupees ", "").replace(" Only", "") if crore > 99 else _two(crore)) + " Crore")
    if lakh:
        parts.append(_two(lakh) + " Lakh")
    if thousand:
        parts.append(_two(thousand) + " Thousand")
    if rest:
        parts.append(_three(rest))
    words = "Rupees " + " ".join(parts) if parts else "Rupees Zero"
    if paise:
        words += f" and {_two(paise)} Paise"
    return words + " Only"


# ----------------------------------------------------------------------------- permissions

def is_boss(u: User) -> bool:
    return u.role == UserRole.ADMIN.value


def is_manager(u: User) -> bool:
    return is_boss(u) or "management" in (u.work_roles or [])


def can_make_bills(u: User) -> bool:
    return is_manager(u) or "salesperson" in (u.work_roles or [])


def can_bill_order(u: User, o: SalesOrder) -> bool:
    return is_manager(u) or o.salesperson_id == u.id


def can_view(u: User, inv: Invoice, order: SalesOrder | None) -> bool:
    return is_manager(u) or inv.created_by_id == u.id or (order is not None and order.salesperson_id == u.id)


# ----------------------------------------------------------------------------- billing profiles (Boss)

PROFILE_FIELDS = ("legal_name", "trade_name", "address", "state", "state_code", "gstin", "pan", "phone", "email",
                  "bank_name", "account_name", "account_no", "ifsc", "branch", "upi_id", "invoice_prefix",
                  "default_hsn", "default_gst", "terms", "estimate_terms", "is_active",
                  "theme_design", "theme_color", "show_bank")  # v2.71
THEME_DESIGNS = ("classic", "modern", "bold")
THEME_PRESETS = {  # v2.71: ready-made bill colours
    "Navy": "#1e3a8a", "Royal blue": "#2563eb", "Teal": "#0f766e", "Emerald": "#047857", "Purple": "#6d28d9",
    "Magenta": "#be185d", "Red": "#b91c1c", "Orange": "#c2410c", "Charcoal": "#334155",
}


def profiles(db: Session) -> list[BillingProfile]:
    return list(db.scalars(select(BillingProfile)))


def save_profile(db: Session, admin: User, business: str, data: dict, *, ip: str | None) -> BillingProfile:
    if not is_boss(admin):
        raise ForbiddenError("Only the Boss can change billing details.")
    if business not in BUSINESSES:
        raise NotFoundError("Unknown business.")
    data = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items() if k in PROFILE_FIELDS}
    for k in ("trade_name", "gstin", "pan", "phone", "email", "bank_name", "account_name", "account_no", "ifsc",
              "branch", "upi_id", "default_hsn", "terms", "estimate_terms"):
        if k in data and not data[k]:
            data[k] = None
    if data.get("gstin"):
        data["gstin"] = data["gstin"].upper()
        if not GSTIN_RE.match(data["gstin"]):
            raise ServiceError("The GSTIN doesn't look right (15 characters, e.g. 03ABCDE1234F1Z5).", field="gstin")
        data["state_code"] = data["gstin"][:2]
    if data.get("state") and not data.get("state_code"):
        data["state_code"] = state_code_for(data["state"]) or ""
    if data.get("state_code") and data["state_code"] in STATES:
        data["state"] = STATES[data["state_code"]]
    if data.get("invoice_prefix"):
        data["invoice_prefix"] = data["invoice_prefix"].upper()
        if not re.fullmatch(r"[A-Z0-9-]{1,10}", data["invoice_prefix"]):
            raise ServiceError("Prefix: up to 10 capital letters, numbers or dashes (e.g. YP).", field="invoice_prefix")
    if data.get("ifsc"):
        data["ifsc"] = data["ifsc"].upper()
    if "theme_design" in data and data["theme_design"] not in THEME_DESIGNS:  # v2.71
        raise ServiceError("Choose Classic, Modern or Bold.", field="theme_design")
    if data.get("theme_color"):
        data["theme_color"] = data["theme_color"].lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", data["theme_color"]):
            raise ServiceError("Pick a colour.", field="theme_color")
    elif "theme_color" in data:
        data["theme_color"] = None
    if "show_bank" in data and data["show_bank"] is None:
        del data["show_bank"]
    if "theme_design" in data and data["theme_design"] is None:
        del data["theme_design"]
    if "default_gst" in data and int(Decimal(str(data["default_gst"]))) not in GST_RATES:
        raise ServiceError("GST rate must be 0, 5, 12, 18 or 28.", field="default_gst")
    p = db.get(BillingProfile, business)
    before = {k: getattr(p, k) for k in PROFILE_FIELDS} if p else None
    if p is None:
        for req, label in (("legal_name", "company name"), ("address", "address"), ("state_code", "state"),
                           ("invoice_prefix", "invoice prefix")):
            if not data.get(req):
                raise ServiceError(f"Enter the {label}.", field=req)
        p = BillingProfile(business=business, updated_at=utcnow())
        db.add(p)
    for k, v in data.items():
        setattr(p, k, v)
    if not p.state_code or p.state_code not in STATES:
        raise ServiceError("Choose the state.", field="state")
    other = db.scalar(select(BillingProfile).where(BillingProfile.invoice_prefix == p.invoice_prefix,
                                                   BillingProfile.business != business))
    if other:
        raise ServiceError(f"The prefix {p.invoice_prefix} is already used by {BUSINESSES[other.business]}.", field="invoice_prefix")
    p.updated_at, p.updated_by_id = utcnow(), admin.id
    db.flush()
    after = {k: getattr(p, k) for k in PROFILE_FIELDS}
    changed = {k: {"from": str(before[k]) if before else None, "to": str(after[k])}
               for k in PROFILE_FIELDS if not before or before[k] != after[k]}
    log_activity(db, actor_id=admin.id, action="billing.profile_saved", entity_type="billing_profile", entity_id=None,
                 details={"business": BUSINESSES[business], "changes": changed}, ip_address=ip)
    return p


def profile_out(p: BillingProfile) -> dict:
    out = {k: getattr(p, k) for k in PROFILE_FIELDS}
    out.update(business=p.business, business_label=BUSINESSES[p.business], logo_file=p.logo_file)
    return out


# ----------------------------------------------------------------------------- bills

def _rate_for(taxable, qty) -> tuple[Decimal | None, Decimal]:
    """v2.14: a per-unit rate (2 decimals) and a tiny discount so quantity × rate − discount is exactly the
    product's price before GST — the bill then comes to the same total as the order."""
    if taxable is None or not qty:
        return None, Decimal("0")
    from decimal import ROUND_CEILING

    rate = (Decimal(taxable) / Decimal(qty)).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    return rate, money(rate * qty) - Decimal(taxable)


def bill_blocked(db: Session, o: SalesOrder, user: User | None = None) -> str | None:
    """v2.14: why the order's bill can't be made yet (None when it can): it must be fully paid.
    v2.54: the Boss, Satish and Lalan (management) can bill at any payment stage — the bill stays clean (no balance
    on it); what is still due shows in the client ledger."""
    from app.services import order_payments

    if o.stage == "sales":
        return "Submit the order first."
    if o.amount_total is None:
        return "The order has no amount yet."
    # v2.58: salespeople bill only after the final payment is verified.
    # v2.69 (Boss, 16 Dec 2026): the Boss, Lallan Sir and Satish Sir (management) may bill before full payment;
    # the bill stays clean and the balance stays in the client ledger.
    if user is not None and is_manager(user):
        return None
    # v2.73 (Boss, 17 Dec 2026): salespeople can bill once the full amount has been ENTERED as payments (with proof);
    # it no longer has to be verified first. Rejected payments don't count.
    paid = order_payments.summary(db, o)["received"]
    if paid < o.amount_total:
        left = o.amount_total - paid
        return (f"The bill can be made once the final payment is entered in the CRM. Balance still due ₹{left:,.2f}.")
    return None


def draft_from_order(db: Session, user: User, order_id: int) -> dict:
    o = db.get(SalesOrder, order_id)
    if o is None or not order_svc.can_view(user, o) or not can_bill_order(user, o):
        raise NotFoundError("Order not found.")
    live = db.scalar(select(Invoice).where(Invoice.order_id == o.id, Invoice.status == "issued"))
    p = db.get(BillingProfile, "yes_print")
    lines = []  # (description, quantity, unit, rate before GST, discount, GST %)
    for it in (o.items or []):  # one bill line per product of the order
        desc = it.product + (f" — {it.product_details}" if it.product_details else "")
        specs = ", ".join(x for x in (it.finished_size, it.paper_type, f"{it.gsm} GSM" if it.gsm else None) if x)
        rate, disc = _rate_for(it.taxable, it.quantity)
        lines.append((f"{desc}{f' ({specs})' if specs else ''}", it.quantity, it.unit, rate, disc,  # disc -> total
                      float(it.gst_rate) if it.gst_rate is not None else None))
    if not lines:
        desc = o.product + (f" — {o.product_details}" if o.product_details else "")
        specs = ", ".join(x for x in (o.finished_size, o.paper_type, f"{o.gsm} GSM" if o.gsm else None) if x)
        lines.append((f"{desc}{f' ({specs})' if specs else ''}", o.quantity, o.unit, None, 0, None))
    blocked = bill_blocked(db, o, user)
    from app.services import order_payments

    paid = order_payments.summary(db, o)
    if getattr(o, "order_type", "printing") == "digital":  # v2.54: Digital Marketing — billed by YCE Network
        dp = db.get(BillingProfile, "yce_network")
        lines = [(it.product + (f" — {it.product_details}" if it.product_details else ""), 1, "service",
                  *_rate_for(it.taxable, 1), float(it.gst_rate) if it.gst_rate is not None else None)
                 for it in (o.items or [])]
        p = dp
    return {
        "order_id": o.id, "order_code": o.order_code, "existing": {"id": live.id, "invoice_no": live.invoice_no} if live else None,
        "business": "yce_network" if getattr(o, "order_type", "printing") == "digital" else "yes_print",
        "customer_name": o.customer_name, "customer_company": o.customer_company,
        "customer_address": o.billing_address or o.shipping_address, "ship_to": o.shipping_address,
        "customer_gstin": o.gstin, "customer_phone": o.customer_phone,
        "customer_state": o.state or (STATES.get(o.gstin[:2]) if o.gstin else None),
        "items": [{"description": d, "hsn": p.default_hsn if p else None, "quantity": q, "unit": u,
                   "rate": float(r) if r is not None else None, "discount": 0,
                   "gst_rate": g if g is not None else (float(p.default_gst) if p else 18)}
                  for d, q, u, r, dc, g in lines],
        # v2.74: the paise left from rounding the rates up become one discount on the total
        "discount_on_total": float(sum((Decimal(str(dc)) for *_, dc, _g in lines), Decimal("0"))),
        "blocked": blocked, "order_amount": o.amount_total,
        # v2.85: a printing order needs its delivery charges before the bill (chosen on the bill page if missing)
        "delivery_charges": getattr(o, "delivery_charges", None),
        "needs_delivery_charges": o.order_type != "digital" and not getattr(o, "delivery_charges", None),
        # v2.54: shown on the bill page only (never printed on the bill)
        "received": paid["received"], "verified": paid["verified"],
        "balance": (o.amount_total - paid["received"]) if o.amount_total is not None else None,
        "order_type": getattr(o, "order_type", "printing"),
    }


# v2.87 (Boss, 22 Dec 2026): plain numbers (3861, 3862 …), one running series per business, never reset in April
FIRST_BILL_NO = 3861


def _next_number(db: Session, business: str, fy: str | None = None) -> int:
    for _ in range(1000):
        n = db.execute(text(
            "INSERT INTO invoice_counters (business, fy, last_no) VALUES (:b, 'all', :first) "
            "ON CONFLICT (business, fy) DO UPDATE SET last_no = invoice_counters.last_no + 1 RETURNING last_no"
        ), {"b": business, "first": FIRST_BILL_NO}).scalar_one()
        # v2.98: skip a number already used by a bill recorded from other software
        if not db.scalar(select(Invoice.id).where(Invoice.business == business, Invoice.invoice_no == str(n))):
            return n
    raise ServiceError("Couldn't find a free bill number.")


def _other_seq(db: Session, business: str, number: str) -> int:
    """v2.98: a bill from other software gets a negative seq (never one of the CRM's own numbers)."""
    digits = "".join(ch for ch in number if ch.isdigit())[-9:]
    base_n = -(int(digits) if digits else 1)
    n = base_n
    while db.scalar(select(Invoice.id).where(Invoice.business == business, Invoice.seq == n)):
        n -= 1_000_000_000
    return n


def fit_rates(items: list[dict], intra: bool, target) -> dict:
    """v2.74 (Boss, 18 Dec 2026) "Set bill total": scale every line's rate in the same proportion so the bill
    (incl. GST) comes to `target`; each rate is rounded UP to 2 decimals, and the few rupees / paise over the
    target become one discount on the total (worked out by apply_total_discount mode "final")."""
    from decimal import ROUND_CEILING

    try:
        target = money(target)
    except Exception as e:  # noqa: BLE001
        raise ServiceError("Enter the bill total as a number.", field="target") from e
    if target <= 0 or target != target.quantize(Decimal("1")):
        raise ServiceError("Enter the bill total in whole rupees (e.g. 1050).", field="target")
    plain = [{**it, "discount": 0} for it in items]
    lines, _ = compute(plain, intra)
    weight = sum((ln["taxable"] * (1 + ln["gst_rate"] / 100) for ln in lines), Decimal("0"))
    if weight <= 0:
        raise ServiceError("Enter quantities and rates first.", field="target")
    factor = target / weight
    out = []
    for it in plain:
        r = Decimal(str(it.get("rate") or 0))
        new = (r * factor).quantize(Decimal("0.01"), rounding=ROUND_CEILING) if r > 0 else Decimal("0")
        out.append({**it, "rate": new})
    fitted = apply_total_discount(out, intra, {"mode": "final", "value": target})
    _, tot = compute(fitted, intra)
    disc = sum((Decimal(str(x.get("discount") or 0)) for x in fitted), Decimal("0"))
    return {"rates": [str(x["rate"]) for x in out], "discount": disc, "grand_total": tot["grand_total"]}


def apply_total_discount(items: list[dict], intra: bool, disc: dict | None) -> list[dict]:
    """v2.72 (Boss, 17 Dec 2026): a discount on the WHOLE bill instead of per line.

    disc = {"mode": "amount" | "percent" | "final", "value": ...}
      amount  — ₹ off the bill (before GST)          percent — % off the bill (before GST)
      final   — the exact amount the customer pays (whole rupees, GST included); the discount is worked out.
    The discount is spread over the lines in proportion to their value (on top of any small line discount the
    order draft put there), so each line's taxable value and GST stay correct."""
    if not disc or not disc.get("mode") or disc.get("value") in (None, ""):
        return items
    mode = disc["mode"]
    try:
        value = money(disc["value"])
    except Exception as e:  # noqa: BLE001
        raise ServiceError("The discount must be a number.", field="discount") from e
    if value <= 0:
        return items
    lines, _ = compute(items, intra)  # also validates the lines
    bases = [ln["taxable"] for ln in lines]
    base_total = sum(bases, Decimal("0"))
    if base_total <= 0:
        raise ServiceError("There's nothing to discount.", field="discount")
    out = [dict(it) for it in items]

    def spread(total_off: Decimal) -> None:
        big = max(range(len(bases)), key=lambda k: bases[k])
        given = Decimal("0")
        for k, it in enumerate(out):
            extra = money(bases[k] * total_off / base_total) if k != big else Decimal("0")
            given += extra
            it["discount"] = money(items[k].get("discount") or 0) + extra
        out[big]["discount"] = money(items[big].get("discount") or 0) + (total_off - given)

    if mode == "amount":
        if value >= base_total:
            raise ServiceError(f"The discount must be less than ₹{base_total} (the bill before GST).", field="discount")
        spread(money(value))
        return out
    if mode == "percent":
        if value >= 100:
            raise ServiceError("The discount must be less than 100%.", field="discount")
        spread(money(base_total * value / 100))
        return out
    if mode != "final":
        raise ServiceError("Choose how to give the discount.", field="discount")

    target = value
    if target != target.quantize(Decimal("1")):
        raise ServiceError("Enter the final amount in whole rupees (e.g. 1050).", field="discount")
    _, full = compute(items, intra)
    if target > full["grand_total"]:
        raise ServiceError(f"The final amount is more than the bill without discount (₹{full['grand_total']}).",
                           field="discount")
    if target == full["grand_total"]:
        return out
    weights = [ln["taxable"] * (1 + ln["gst_rate"] / 100) for ln in lines]
    w_total = sum(weights, Decimal("0"))
    off = money(base_total * (1 - target / w_total))  # first estimate (exact when all lines have the same GST)
    big = max(range(len(bases)), key=lambda k: bases[k])
    g_big = 1 + lines[big]["gst_rate"] / 100
    for _ in range(8):
        if off < 0 or off >= base_total:
            raise ServiceError("That final amount can't be reached with these lines.", field="discount")
        spread(off)
        _, tot = compute(out, intra)
        diff = tot["grand_total"] - target
        if diff == 0:
            return out
        off = money(off + diff / g_big)
    raise ServiceError("Couldn't reach that exact final amount — try a rupee more or less.", field="discount")


def compute(items: list[dict], intra: bool) -> tuple[list[dict], dict]:
    """GST maths for the lines and totals (also used for the live preview)."""
    lines, tax_total, cg_t, sg_t, ig_t = [], Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")
    taxable_t = Decimal("0")
    for i, it in enumerate(items, start=1):
        try:
            qty, rate, disc = money(it["quantity"]), money(it["rate"]), money(it.get("discount") or 0)
            gst = int(Decimal(str(it["gst_rate"])))
        except Exception as e:  # noqa: BLE001
            raise ServiceError(f"Line {i}: quantity, rate and GST must be numbers.") from e
        if qty <= 0:
            raise ServiceError(f"Line {i}: quantity must be more than 0.")
        if rate < 0 or disc < 0:
            raise ServiceError(f"Line {i}: rate and discount can't be negative.")
        if gst not in GST_RATES:
            raise ServiceError(f"Line {i}: GST must be 0, 5, 12, 18 or 28 %.")
        gross = money(qty * rate)
        if disc > gross:
            raise ServiceError(f"Line {i}: discount is more than the amount.")
        taxable = gross - disc
        tax = money(taxable * gst / 100)
        if intra:
            cg = money(tax / 2)
            sg = tax - cg
            ig = Decimal("0")
        else:
            cg = sg = Decimal("0")
            ig = tax
        desc = (it.get("description") or "").strip()
        if len(desc) < 2:
            raise ServiceError(f"Line {i}: enter what is being billed.")
        lines.append({"description": desc[:1000], "hsn": (it.get("hsn") or "").strip()[:10] or None, "quantity": qty,
                      "unit": (it.get("unit") or "pcs").strip()[:20] or "pcs", "rate": rate, "discount": disc,
                      "taxable": taxable, "gst_rate": Decimal(gst), "cgst": cg, "sgst": sg, "igst": ig,
                      "total": taxable + tax})
        taxable_t += taxable
        cg_t += cg
        sg_t += sg
        ig_t += ig
        tax_total += tax
    exact = taxable_t + tax_total
    grand = exact.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return lines, {"taxable_total": taxable_t, "cgst_total": cg_t, "sgst_total": sg_t, "igst_total": ig_t,
                   "round_off": grand - exact, "grand_total": grand}


BILL_TYPES = {"printing": "Printing", "digital": "Digital Marketing"}
# v2.91 (Boss, 25 Dec 2026): how the delivery charges are printed on a printing bill
DC_PRINT = {"50_off": "50% OFF", "100_off": "FREE (100% OFF)", "client_side": "To be paid by client"}


def _bill_dc(bill_type: str, data: dict, order: SalesOrder | None, current: str | None = None) -> str | None:
    if bill_type != "printing":
        return None
    v = data.get("delivery_charges")
    if v in DC_PRINT:
        return v
    return current or (getattr(order, "delivery_charges", None) if order is not None else None)


def _bill_type(order: SalesOrder | None, data: dict, business: str, move_from: Invoice | None) -> str:
    """v2.88 (Boss, 23 Dec 2026): a bill from an order takes the order's type; a direct bill is chosen
    (Printing or Digital Marketing — any business)."""
    if order is not None:
        return "digital" if getattr(order, "order_type", "printing") == "digital" else "printing"
    t = data.get("bill_type") or (move_from.bill_type if move_from is not None else None)
    if t in BILL_TYPES:
        return t
    return "digital" if business == "yce_network" else "printing"


def create(db: Session, user: User, data: dict, *, ip: str | None, move_from: Invoice | None = None,
           other: dict | None = None) -> Invoice:
    """other (v2.98): a bill made in other software — {"invoice_no", "original_file_id"}: keeps its own number."""
    if not can_make_bills(user) and move_from is None:
        raise ForbiddenError("Only salespeople, management and the Boss can make bills.")
    business = data.get("business")
    p = db.get(BillingProfile, business) if business else None
    if p is None or not p.is_active:
        raise ServiceError("This business's billing details aren't set up yet. The Boss can add them in "
                           "Settings → Billing businesses.", field="business")
    order = None
    if data.get("order_id"):
        order = db.get(SalesOrder, data["order_id"])
        if order is None or not order_svc.can_view(user, order):
            raise NotFoundError("Order not found.")
        if not can_bill_order(user, order) and move_from is None:  # a move is allowed by the edit rules instead
            raise ForbiddenError("Only the order's salesperson, management or the Boss can bill this order.")
        if order.stage == "cancelled":
            raise ServiceError("This order was cancelled.")
        if order.parent_id is not None:  # v2.108: a part is billed on its main order
            raise ServiceError("This is a part of a bigger order. Make the bill on the main order.")
        dc = data.get("delivery_charges")
        if dc and dc in order_svc.DELIVERY_CHARGES and dc != order.delivery_charges:  # v2.85: chosen on the bill page
            old_dc = order.delivery_charges
            order.delivery_charges = dc
            order_svc._event(db, order, user, "order.edited", ip=ip,
                             remarks=f"Delivery charges set to {order_svc.DELIVERY_CHARGES[dc]} while making the bill",
                             changes=[{"field": "delivery_charges", "label": "Delivery charges",
                                       "old": order_svc._fmt(old_dc), "new": order_svc._fmt(dc)}])
        if (order.order_type != "digital" and not getattr(order, "delivery_charges", None)
                and move_from is None):  # v2.85 (Boss, 21 Dec 2026); an older bill being moved is exempt
            raise ServiceError("Choose the order's Delivery charges (50% OFF, 100% OFF or Client side) before making "
                               "the bill — edit the order, Delivery section.", field="order_id")
        if db.scalar(select(Invoice.id).where(Invoice.order_id == order.id, Invoice.status == "issued")):
            raise ServiceError("This order already has a bill. Cancel it first if it needs to be made again.")
        why = bill_blocked(db, order, user) if move_from is None else None  # a moved bill was already allowed
        if why:
            raise ServiceError(why)
    elif not is_manager(user) and "salesperson" not in (user.work_roles or []) and move_from is None:
        raise ForbiddenError("Not allowed.")

    name = (data.get("customer_name") or "").strip()
    if len(name) < 2:
        raise ServiceError("Enter the customer's name.", field="customer_name")
    gstin = (data.get("customer_gstin") or "").strip().upper() or None
    if gstin and not GSTIN_RE.match(gstin):
        raise ServiceError("The customer's GSTIN doesn't look right (15 characters).", field="customer_gstin")
    code = gstin[:2] if gstin else state_code_for(data.get("customer_state"))
    if not code or code not in STATES:
        raise ServiceError("Choose the customer's state (it decides CGST + SGST or IGST).", field="customer_state")
    intra = code == p.state_code
    items = data.get("items") or []
    if not items or len(items) > 30:
        raise ServiceError("Add 1 to 30 lines.", field="items")
    items = apply_total_discount(items, intra, data.get("total_discount"))  # v2.72
    lines, tot = compute(items, intra)
    inv_date = data.get("invoice_date") or today()
    if isinstance(inv_date, str):
        inv_date = date.fromisoformat(inv_date)
    if inv_date > today():
        raise ServiceError("The bill date can't be in the future.", field="invoice_date")
    if (today() - inv_date).days > 30 and not is_boss(user) and move_from is None and other is None:
        raise ServiceError("Bills can be dated at most 30 days back.", field="invoice_date")
    fy = fy_of(inv_date)
    if other is not None:
        number = other["invoice_no"]
        seq = _other_seq(db, business, number)
    else:
        seq = _next_number(db, business, fy)
        number = str(seq)
    inv = Invoice(
        invoice_no=number, business=business, fy=fy, seq=seq, invoice_date=inv_date,
        source="other" if other is not None else "crm",
        original_file_id=other.get("original_file_id") if other is not None else None,
        order_id=order.id if order else None, replaces_id=move_from.id if move_from else None,
        bill_type=_bill_type(order, data, business, move_from),
        delivery_charges=_bill_dc(_bill_type(order, data, business, move_from), data, order,
                                  move_from.delivery_charges if move_from is not None else None),
        seller={**{k: (str(v) if isinstance(v, Decimal) else v) for k, v in profile_out(p).items()},
                "discount_on_total": True},  # v2.74: the bill shows one discount on the total (no per-line column)
        customer_name=name[:200], customer_company=(data.get("customer_company") or "").strip()[:200] or None,
        customer_address=(data.get("customer_address") or "").strip() or None, customer_gstin=gstin,
        customer_phone=(data.get("customer_phone") or "").strip()[:40] or None,
        customer_state=STATES[code], customer_state_code=code,
        ship_to=(data.get("ship_to") or "").strip() or None, supply_type="intra" if intra else "inter",
        amount_in_words=amount_in_words(tot["grand_total"]), notes=(data.get("notes") or "").strip()[:2000] or None,
        status="issued", created_by_id=user.id, created_at=utcnow(), **tot,
    )
    db.add(inv)
    db.flush()
    unpaid = None  # v2.69: billed before full payment (management only) — noted in the log
    if order is not None and order.amount_total is not None:
        from app.services import order_payments

        left = order.amount_total - order_payments.summary(db, order)["received"]
        if left > 0:
            unpaid = str(left)
    for pos, ln in enumerate(lines):
        db.add(InvoiceItem(invoice_id=inv.id, position=pos, **ln))
    db.flush()

    if move_from is not None or other is not None:
        return inv  # v2.86: move_business() logs and notifies; v2.98: other_bills.record() does
    log_activity(db, actor_id=user.id, action="billing.invoice_created", entity_type="invoice", entity_id=inv.id,
                 details={"invoice_no": inv.invoice_no, "business": BUSINESSES[business], "customer": name,
                          "order": order.order_code if order else None, "grand_total": str(inv.grand_total),
                          "unpaid_at_billing": unpaid}, ip_address=ip)
    if order is not None:
        # v2.16: the bill is its own record — nothing on the order changes; the timeline just notes it.
        order_svc._event(db, order, user, "order.billed", ip=ip,
                         details={"invoice_no": inv.invoice_no, "amount": str(inv.grand_total)})
        from app.services import dm_services  # v2.54: a billed, fully paid Digital Marketing order is completed

        dm_services.maybe_complete(db, user, order)
    who = [i for i in active_admin_ids(db) if i != user.id]
    notify(db, who, type="billing.invoice", title=f"Bill {inv.invoice_no} · ₹{inv.grand_total:,}",
           body=f"{name}{f' · {order.order_code}' if order else ''} · by {user.full_name}", actor_id=user.id,
           for_admin=True, link=f"/admin/bills/{inv.id}")
    return inv


# ----------------------------------------------------------------------------- v2.16: editing a bill

def is_dispatched(o: SalesOrder | None) -> bool:
    return o is not None and (o.dispatch_status in ("dispatched", "in_transit", "delivered") or o.stage == "completed")


def _approved_request(db: Session, user: User, inv: Invoice) -> BillEditRequest | None:
    return db.scalar(select(BillEditRequest).where(
        BillEditRequest.invoice_id == inv.id, BillEditRequest.requested_by_id == user.id,
        BillEditRequest.status == "approved").order_by(BillEditRequest.id.desc()))


def edit_rule(db: Session, user: User, inv: Invoice, order: SalesOrder | None) -> dict:
    """Who may edit a bill.
    Before the order is dispatched (or a bill without an order): the order's salesperson, whoever made the bill,
    management (Satish, Lallan Sir) and the Boss. After dispatch: only the Boss directly; Satish / Lallan Sir need
    the Boss's permission (one edit per approval); salespeople can't."""
    out = {"can_edit": False, "needs_permission": False, "pending_request": False, "why": None}
    if inv.status != "issued":
        out["why"] = "A cancelled bill can't be edited."
        return out
    if not is_dispatched(order):
        if is_manager(user) or inv.created_by_id == user.id or (order is not None and order.salesperson_id == user.id):
            out["can_edit"] = True
        else:
            out["why"] = "Only the salesperson, management or the Boss can edit this bill."
        return out
    if is_boss(user):
        out["can_edit"] = True
    elif is_manager(user):
        if _approved_request(db, user, inv):
            out["can_edit"] = True
        else:
            out["needs_permission"] = True
            out["pending_request"] = bool(db.scalar(select(BillEditRequest.id).where(
                BillEditRequest.invoice_id == inv.id, BillEditRequest.requested_by_id == user.id,
                BillEditRequest.status == "pending")))
            out["why"] = "The order has been dispatched: ask the Boss for permission to edit this bill."
    else:
        out["why"] = "The order has been dispatched: only Satish Sir, Lallan Sir or the Boss can edit this bill now."
    return out


def _snapshot(inv: Invoice) -> dict:  # v2.88: includes bill_type
    d = invoice_out(inv)
    return {k: (str(v) if isinstance(v, (Decimal, date, datetime)) else v) for k, v in d.items() if k != "items"} | {
        "items": [{k: (str(v) if isinstance(v, Decimal) else v) for k, v in it.items()} for it in d["items"]]}


def edit(db: Session, user: User, inv_id: int, data: dict, reason: str, *, ip: str | None) -> Invoice:
    """Change an issued bill: customer, date, lines, amounts, notes. The number stays; the old version is kept."""
    inv = db.get(Invoice, inv_id)
    if inv is None:
        raise NotFoundError("Bill not found.")
    order = db.get(SalesOrder, inv.order_id) if inv.order_id else None
    if not can_view(user, inv, order):
        raise NotFoundError("Bill not found.")
    rule = edit_rule(db, user, inv, order)
    if not rule["can_edit"]:
        raise ForbiddenError(rule["why"] or "Not allowed.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ServiceError("Write why the bill is being changed.", field="reason")
    if data.get("business") and data["business"] != inv.business:  # v2.86
        return move_business(db, user, inv, order, data, reason, ip=ip)
    p = db.get(BillingProfile, inv.business)

    name = (data.get("customer_name") or "").strip()
    if len(name) < 2:
        raise ServiceError("Enter the customer's name.", field="customer_name")
    gstin = (data.get("customer_gstin") or "").strip().upper() or None
    if gstin and not GSTIN_RE.match(gstin):
        raise ServiceError("The customer's GSTIN doesn't look right (15 characters).", field="customer_gstin")
    code = gstin[:2] if gstin else state_code_for(data.get("customer_state"))
    if not code or code not in STATES:
        raise ServiceError("Choose the customer's state (it decides CGST + SGST or IGST).", field="customer_state")
    seller_code = (inv.seller or {}).get("state_code") or (p.state_code if p else None)
    intra = code == seller_code
    items = data.get("items") or []
    if not items or len(items) > 30:
        raise ServiceError("Add 1 to 30 lines.", field="items")
    items = apply_total_discount(items, intra, data.get("total_discount"))  # v2.72
    lines, tot = compute(items, intra)
    inv_date = data.get("invoice_date") or inv.invoice_date
    if isinstance(inv_date, str):
        inv_date = date.fromisoformat(inv_date)
    if inv_date > today():
        raise ServiceError("The bill date can't be in the future.", field="invoice_date")
    # v2.87: numbers run on across years, so a bill's date may move into another financial year

    old_total = inv.grand_total
    db.add(InvoiceVersion(invoice_id=inv.id, version=inv.version, snapshot=_snapshot(inv), replaced_by_id=user.id,
                          replaced_at=utcnow(), reason=reason[:1000]))
    db.execute(text("SET LOCAL ct360.bill_edit = 'on'"))
    inv.invoice_date = inv_date
    inv.customer_name = name[:200]
    inv.customer_company = (data.get("customer_company") or "").strip()[:200] or None
    inv.customer_address = (data.get("customer_address") or "").strip() or None
    inv.customer_gstin = gstin
    inv.customer_phone = (data.get("customer_phone") or "").strip()[:40] or None
    inv.customer_state, inv.customer_state_code = STATES[code], code
    inv.ship_to = (data.get("ship_to") or "").strip() or None
    inv.supply_type = "intra" if intra else "inter"
    for k, v in tot.items():
        setattr(inv, k, v)
    inv.amount_in_words = amount_in_words(tot["grand_total"])
    inv.notes = (data.get("notes") or "").strip()[:2000] or None
    if data.get("bill_type") in BILL_TYPES and inv.order_id is None:  # v2.88: an order's bill follows the order
        inv.bill_type = data["bill_type"]
    if "delivery_charges" in data:  # v2.91
        inv.delivery_charges = data["delivery_charges"] if (data["delivery_charges"] in DC_PRINT
                                                            and inv.bill_type == "printing") else None
    inv.version += 1
    inv.edited_at, inv.edited_by_id = utcnow(), user.id
    for it in list(inv.items):
        db.delete(it)
    db.flush()
    for pos, ln in enumerate(lines):
        db.add(InvoiceItem(invoice_id=inv.id, position=pos, **ln))
    db.flush()
    db.execute(text("SET LOCAL ct360.bill_edit = 'off'"))
    db.expire(inv, ["items"])

    req = _approved_request(db, user, inv) if is_dispatched(order) and not is_boss(user) else None
    if req is not None:
        req.status, req.used_at = "used", utcnow()
    log_activity(db, actor_id=user.id, action="billing.invoice_edited", entity_type="invoice", entity_id=inv.id,
                 details={"invoice_no": inv.invoice_no, "version": inv.version, "reason": reason,
                          "old_total": str(old_total), "new_total": str(inv.grand_total)}, ip_address=ip)
    who = [i for i in active_admin_ids(db) if i != user.id]
    notify(db, who, type="billing.edited", title=f"Bill {inv.invoice_no} edited · ₹{inv.grand_total:,}",
           body=f"{user.full_name}: {reason}" + (f" (was ₹{old_total:,})" if old_total != inv.grand_total else ""),
           actor_id=user.id, for_admin=True, link=f"/admin/bills/{inv.id}")
    return inv


def move_business(db: Session, user: User, inv: Invoice, order: SalesOrder | None, data: dict, reason: str,
                  *, ip: str | None) -> Invoice:
    """v2.86 (Boss, 22 Dec 2026): a bill moved to another business. A bill's number and business are locked
    (GST), so the old bill is cancelled ("Moved to …") and a new one is made in the other business's series,
    with the same order and whatever else was changed in the same edit. Both point to each other."""
    new_business = data["business"]
    if new_business not in BUSINESSES:
        raise ServiceError("Choose a business.", field="business")
    if getattr(inv, "source", "crm") == "other":  # v2.98
        raise ServiceError("A bill from other software keeps its business. Cancel it and record it again instead.",
                           field="business")
    p = db.get(BillingProfile, new_business)
    if p is None or not p.is_active:
        raise ServiceError(f"{BUSINESSES[new_business]}'s billing details aren't set up yet. The Boss can add them in "
                           "Settings → Billing businesses.", field="business")
    old_no = inv.invoice_no
    inv.status, inv.cancelled_at, inv.cancelled_by_id = "cancelled", utcnow(), user.id
    inv.cancel_reason = f"Moved to {BUSINESSES[new_business]}: {reason}"[:1000]
    db.flush()
    new = create(db, user, {**data, "business": new_business, "order_id": inv.order_id,
                            "invoice_date": data.get("invoice_date") or inv.invoice_date}, ip=ip, move_from=inv)
    req = _approved_request(db, user, inv) if is_dispatched(order) and not is_boss(user) else None
    if req is not None:
        req.status, req.used_at = "used", utcnow()
    log_activity(db, actor_id=user.id, action="billing.invoice_moved", entity_type="invoice", entity_id=new.id,
                 details={"from": old_no, "to": new.invoice_no, "from_business": BUSINESSES[inv.business],
                          "to_business": BUSINESSES[new_business], "reason": reason,
                          "old_total": str(inv.grand_total), "new_total": str(new.grand_total)}, ip_address=ip)
    if order is not None:
        order_svc._event(db, order, user, "order.bill_cancelled", ip=ip,
                         remarks=f"Bill {old_no} moved to {BUSINESSES[new_business]} as {new.invoice_no}: {reason}",
                         details={"invoice_no": old_no, "replaced_by": new.invoice_no})
        order_svc._event(db, order, user, "order.billed", ip=ip,
                         details={"invoice_no": new.invoice_no, "amount": str(new.grand_total), "replaces": old_no})
    who = [i for i in active_admin_ids(db) if i != user.id]
    notify(db, who, type="billing.edited", title=f"Bill {old_no} moved to {BUSINESSES[new_business]} → {new.invoice_no}",
           body=f"{user.full_name}: {reason}", actor_id=user.id, for_admin=True, link=f"/admin/bills/{new.id}")
    if inv.created_by_id != user.id:
        notify(db, [inv.created_by_id], type="billing.cancelled",
               title=f"Bill {old_no} moved to {BUSINESSES[new_business]} as {new.invoice_no}", body=reason,
               actor_id=user.id, link=f"/employee/bills/{new.id}")
    return new


def request_edit(db: Session, user: User, inv_id: int, reason: str) -> BillEditRequest:
    inv = db.get(Invoice, inv_id)
    order = db.get(SalesOrder, inv.order_id) if inv and inv.order_id else None
    if inv is None or not can_view(user, inv, order):
        raise NotFoundError("Bill not found.")
    rule = edit_rule(db, user, inv, order)
    if not rule["needs_permission"]:
        raise ServiceError(rule["why"] or "You can edit this bill without asking.")
    if rule["pending_request"]:
        raise ServiceError("You've already asked the Boss; wait for the answer.")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Write what needs changing and why.", field="reason")
    r = BillEditRequest(invoice_id=inv.id, requested_by_id=user.id, reason=reason[:1000], status="pending",
                        created_at=utcnow())
    db.add(r)
    db.flush()
    notify(db, active_admin_ids(db), type="billing.edit_request",
           title=f"Permission to edit bill {inv.invoice_no}?", body=f"{user.full_name}: {reason}",
           actor_id=user.id, for_admin=True, link=f"/admin/bills/{inv.id}")
    return r


def decide_request(db: Session, user: User, request_id: int, approve: bool, note: str | None) -> BillEditRequest:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can give permission to edit a dispatched order's bill.")
    r = db.get(BillEditRequest, request_id)
    if r is None or r.status != "pending":
        raise ServiceError("This request has already been answered.")
    r.status = "approved" if approve else "refused"
    r.decided_by_id, r.decided_at, r.decision_note = user.id, utcnow(), (note or "").strip()[:1000] or None
    inv = db.get(Invoice, r.invoice_id)
    notify(db, [r.requested_by_id], type="billing.edit_request",
           title=f"Bill {inv.invoice_no}: {'you can edit it now (one edit)' if approve else 'edit not allowed'}",
           body=r.decision_note or "", actor_id=user.id, link=f"/employee/bills/{inv.id}")
    return r


def edit_info(db: Session, user: User, inv: Invoice) -> dict:
    """For the bill page: may this person edit, the version history, and open permission requests."""
    order = db.get(SalesOrder, inv.order_id) if inv.order_id else None
    versions = db.scalars(select(InvoiceVersion).where(InvoiceVersion.invoice_id == inv.id)
                          .order_by(InvoiceVersion.version.desc())).all()
    reqs = db.scalars(select(BillEditRequest).where(BillEditRequest.invoice_id == inv.id)
                      .order_by(BillEditRequest.id.desc())).all()
    return {
        "edit": edit_rule(db, user, inv, order),
        "dispatched": is_dispatched(order),
        "version": inv.version, "edited_at": inv.edited_at,
        "edited_by": inv.edited_by.full_name if inv.edited_by_id and inv.edited_by else None,
        "history": [{"version": v.version, "replaced_at": v.replaced_at, "reason": v.reason,
                     "by": v.replaced_by.full_name if v.replaced_by else None,
                     "grand_total": v.snapshot.get("grand_total"), "invoice_date": v.snapshot.get("invoice_date"),
                     "customer_name": v.snapshot.get("customer_name"), "items": v.snapshot.get("items", [])}
                    for v in versions],
        "requests": [{"id": r.id, "by": r.requested_by.full_name if r.requested_by else None, "reason": r.reason,
                      "status": r.status, "created_at": r.created_at, "decided_at": r.decided_at,
                      "decision_note": r.decision_note,
                      "can_decide": is_boss(user) and r.status == "pending"} for r in reqs],
        "order_amount": order.amount_total if order is not None else None,
        # v2.22: printed on the bill — the advance typed in the order
        "order_advance": order.advance if order is not None else None,
    }


def cancel(db: Session, user: User, inv_id: int, reason: str, *, ip: str | None) -> Invoice:
    if not is_manager(user):
        raise ForbiddenError("Only the Boss or management can cancel a bill.")
    inv = db.get(Invoice, inv_id)
    if inv is None:
        raise NotFoundError("Bill not found.")
    if inv.status == "cancelled":
        raise ServiceError("This bill is already cancelled.")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Write why the bill is being cancelled.", field="reason")
    inv.status, inv.cancelled_at, inv.cancelled_by_id, inv.cancel_reason = "cancelled", utcnow(), user.id, reason[:1000]
    if inv.order_id:
        o = db.get(SalesOrder, inv.order_id)
        if o:
            order_svc._event(db, o, user, "order.bill_cancelled", remarks=reason, ip=ip,
                             details={"invoice_no": inv.invoice_no})
    log_activity(db, actor_id=user.id, action="billing.invoice_cancelled", entity_type="invoice", entity_id=inv.id,
                 details={"invoice_no": inv.invoice_no, "reason": reason}, ip_address=ip)
    if inv.created_by_id != user.id:
        notify(db, [inv.created_by_id], type="billing.cancelled", title=f"Bill {inv.invoice_no} was cancelled",
               body=reason, actor_id=user.id, link=f"/employee/bills/{inv.id}")
    return inv


def get(db: Session, user: User, inv_id: int) -> Invoice:
    inv = db.scalar(select(Invoice).where(Invoice.id == inv_id)
                    .options(selectinload(Invoice.items), selectinload(Invoice.created_by), selectinload(Invoice.cancelled_by)))
    if inv is None:
        raise NotFoundError("Bill not found.")
    order = db.get(SalesOrder, inv.order_id) if inv.order_id else None
    if not can_view(user, inv, order):
        raise NotFoundError("Bill not found.")
    return inv


def listing(db: Session, user: User, *, q: str | None, business: str | None, start: date | None, end: date | None,
            status: str | None, page: int, page_size: int, bill_type: str | None = None) -> tuple[list[Invoice], int]:
    from sqlalchemy import func

    stmt = select(Invoice)
    if not is_manager(user):
        mine = select(SalesOrder.id).where(SalesOrder.salesperson_id == user.id)
        stmt = stmt.where(or_(Invoice.created_by_id == user.id, Invoice.order_id.in_(mine)))
    if business:
        stmt = stmt.where(Invoice.business == business)
    if status in ("issued", "cancelled"):
        stmt = stmt.where(Invoice.status == status)
    if start:
        stmt = stmt.where(Invoice.invoice_date >= start)
    if end:
        stmt = stmt.where(Invoice.invoice_date <= end)
    if bill_type in BILL_TYPES:  # v2.88
        stmt = stmt.where(Invoice.bill_type == bill_type)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Invoice.invoice_no.ilike(like), Invoice.old_invoice_no.ilike(like),
                              Invoice.customer_name.ilike(like),
                              Invoice.customer_company.ilike(like), Invoice.customer_gstin.ilike(like)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(stmt.order_by(Invoice.invoice_date.desc(), Invoice.id.desc())
                      .offset((page - 1) * page_size).limit(page_size).options(selectinload(Invoice.created_by))).all()
    return list(rows), total


def unbilled_orders(db: Session, user: User) -> list[SalesOrder]:
    """For the salesperson's dashboard: their approved orders that have no bill yet."""
    stmt = select(SalesOrder).where(
        SalesOrder.stage.notin_(("sales", "management", "cancelled")), SalesOrder.parent_id.is_(None),  # v2.108: parts are billed on the main order
        ~SalesOrder.id.in_(select(Invoice.order_id).where(Invoice.status == "issued", Invoice.order_id.is_not(None))),
    )
    if not is_manager(user):
        stmt = stmt.where(SalesOrder.salesperson_id == user.id)
    return list(db.scalars(stmt.order_by(SalesOrder.created_at.desc()).limit(50)))


def _move_links(inv: Invoice) -> dict:
    """v2.86: "Replaces" / "Replaced by" when a bill was moved to another business."""
    from sqlalchemy.orm import object_session

    db = object_session(inv)
    if db is None or inv.id is None:
        return {"replaces": None, "replaced_by": None}
    rep = db.get(Invoice, inv.replaces_id) if inv.replaces_id else None
    by = db.scalar(select(Invoice).where(Invoice.replaces_id == inv.id).order_by(Invoice.id.desc()))
    return {"replaces": {"id": rep.id, "invoice_no": rep.invoice_no} if rep else None,
            "replaced_by": {"id": by.id, "invoice_no": by.invoice_no} if by else None}


def invoice_out(inv: Invoice, order_code: str | None = None) -> dict:
    return {
        "id": inv.id, "invoice_no": inv.invoice_no, "old_invoice_no": getattr(inv, "old_invoice_no", None),
        "source": getattr(inv, "source", "crm"), "original_file_id": getattr(inv, "original_file_id", None),  # v2.98
        "bill_type": inv.bill_type, "bill_type_label": BILL_TYPES.get(inv.bill_type, "Printing"),
        "delivery_charges": inv.delivery_charges, "delivery_charges_label": DC_PRINT.get(inv.delivery_charges or ""),
        "business": inv.business, "business_label": BUSINESSES[inv.business],
        "invoice_date": inv.invoice_date, "order_id": inv.order_id, "order_code": order_code, "seller": inv.seller,
        "customer_name": inv.customer_name, "customer_company": inv.customer_company,
        "customer_address": inv.customer_address, "customer_gstin": inv.customer_gstin,
        "customer_phone": inv.customer_phone, "customer_state": inv.customer_state,
        "customer_state_code": inv.customer_state_code, "ship_to": inv.ship_to, "supply_type": inv.supply_type,
        "taxable_total": inv.taxable_total, "cgst_total": inv.cgst_total, "sgst_total": inv.sgst_total,
        "igst_total": inv.igst_total, "round_off": inv.round_off, "grand_total": inv.grand_total,
        "amount_in_words": inv.amount_in_words, "notes": inv.notes, "status": inv.status,
        "cancelled_at": inv.cancelled_at, "cancel_reason": inv.cancel_reason,
        **_move_links(inv),  # v2.86
        "cancelled_by": inv.cancelled_by.full_name if inv.cancelled_by_id and inv.cancelled_by else None,
        "created_by": inv.created_by.full_name if inv.created_by else None, "created_at": inv.created_at,
        "items": [{"description": it.description, "hsn": it.hsn, "quantity": it.quantity, "unit": it.unit, "rate": it.rate,
                   "discount": it.discount, "taxable": it.taxable, "gst_rate": it.gst_rate, "cgst": it.cgst,
                   "sgst": it.sgst, "igst": it.igst, "total": it.total} for it in (inv.items or [])],
    }
