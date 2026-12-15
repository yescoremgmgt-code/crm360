"""v2.12: the products on a sales order or an estimate.

A sales order keeps its own product / quantity columns as a short summary of its products ("Visiting cards
+ 2 more", total quantity), so boards, alerts, lists and older screens keep working unchanged. With one
product the order's specification columns are that product's; with several they are left empty and each
product carries its own.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.services.errors import ServiceError

ITEM_FIELDS = (
    "product", "product_details", "finished_size", "quantity", "unit", "paper_type", "gsm", "paper_size",
    "printing_colours", "printing_sides", "lamination", "lamination_sides", "finishing", "file_options", "rate", "amount",
)
# Order columns that copy product 1 when the order has a single product.
SPEC_FIELDS = (
    "product_details", "finished_size", "paper_type", "gsm", "paper_size", "printing_colours", "printing_sides",
    "lamination", "lamination_sides", "finishing",
)
# v2.14: sales-order products also carry GST (estimates don't)
TAX_FIELDS = ("gst_rate", "taxable", "gst", "line_total")
GST_CHOICES = (Decimal("0"), Decimal("5"), Decimal("18"))  # v2.17.1: 0% added
LAMINATION_SIDES = ("Single side", "Double side")  # v2.65


def has_lamination(v: str | None) -> bool:
    return bool(v) and v.strip().lower() not in ("none", "no", "-", "without lamination")


TAX_MODES = {"inclusive": "Inclusive of tax", "exclusive": "Exclusive of tax"}
MAX_ITEMS = 30
CENT = Decimal("0.01")


def _money(v) -> str:
    d = Decimal(str(v)).quantize(CENT)
    s = f"{d:,.2f}"
    return "₹" + (s[:-3] if s.endswith(".00") else s)


def clean(items: list[dict], file_options: dict[str, str], *, gst: bool = False) -> list[dict]:
    """Check the products a person entered and work out each amount (quantity × rate unless given).
    With gst=True (sales orders) each product also gets its GST rate: 0, 5 or 18 (default 18)."""
    if not items:
        raise ServiceError("Add at least one product.", field="items")
    if len(items) > MAX_ITEMS:
        raise ServiceError(f"At most {MAX_ITEMS} products in one order.", field="items")
    out = []
    for n, raw in enumerate(items, start=1):
        it = {k: raw.get(k) for k in ITEM_FIELDS}
        for k, v in it.items():
            if isinstance(v, str):
                it[k] = v.strip() or None
        if not it["product"]:
            raise ServiceError(f"Product {n}: enter the product name.", field="items")
        if not it["quantity"] or int(it["quantity"]) < 1:
            raise ServiceError(f"Product {n} ({it['product']}): enter the quantity.", field="items")
        it["quantity"] = int(it["quantity"])
        it["unit"] = it["unit"] or "pcs"
        # v2.65: laminated products must say whether one or both sides are laminated
        if has_lamination(it["lamination"]):
            if it["lamination_sides"] not in LAMINATION_SIDES:
                raise ServiceError(
                    f"Product {n} ({it['product']}): choose Lamination sides (Single side or Double side). "
                    "If you don't see that box next to Lamination, reload the page (Ctrl+F5, or close and reopen "
                    "the app) to get the latest version.", field="items")
        else:
            it["lamination_sides"] = None
        opts = list(it["file_options"] or [])
        unknown = [x for x in opts if x not in file_options]
        if unknown:
            raise ServiceError(f"Product {n}: unknown file cover option(s) {', '.join(unknown)}.", field="items")
        it["file_options"] = [k for k in file_options if k in opts]
        for k in ("rate", "amount"):
            if it[k] is not None:
                it[k] = Decimal(str(it[k])).quantize(CENT)
                if it[k] < 0:
                    raise ServiceError(f"Product {n}: the {k} can't be negative.", field="items")
        if it["amount"] is None and it["rate"] is not None:
            it["amount"] = (it["rate"] * it["quantity"]).quantize(CENT, rounding=ROUND_HALF_UP)
        if gst:
            r = raw.get("gst_rate")
            r = Decimal("18") if r in (None, "") else Decimal(str(r))
            if r not in GST_CHOICES:
                raise ServiceError(f"Product {n} ({it['product']}): GST must be 0%, 5% or 18%.", field="items")
            it["gst_rate"] = r
        out.append(it)
    return out


def apply_tax(items: list[dict], mode: str | None) -> None:
    """v2.14: work out each product's price before tax, GST and total from the order's tax mode.

    - exclusive: the amount is before tax; GST = amount × rate; total = amount + GST.
    - inclusive: the amount already includes GST; before tax = amount × 100 / (100 + rate).
    GST is always worked out from the price before tax and rounded to paise, the same way the bill does, so a
    bill made from the order comes to the same total. Without a tax mode (a draft) the amount is used as is.
    """
    for it in items:
        r = it.get("gst_rate")
        rate = Decimal("18") if r in (None, "") else Decimal(str(r))  # 0 is a real rate, not "missing"
        it["gst_rate"] = rate
        amt = it.get("amount")
        if amt is None or mode not in TAX_MODES:
            it["taxable"] = it["gst"] = it["line_total"] = None
            continue
        amt = Decimal(str(amt))
        taxable = amt if mode == "exclusive" else (amt * 100 / (100 + rate)).quantize(CENT, rounding=ROUND_HALF_UP)
        tax = (taxable * rate / 100).quantize(CENT, rounding=ROUND_HALF_UP)
        it["taxable"], it["gst"], it["line_total"] = taxable, tax, taxable + tax


def tax_totals(items: list[dict]) -> dict:
    """Totals of the products' breakup (None when a product has no price yet)."""
    if not items or any(it.get("line_total") is None for it in items):
        return {}
    return {
        "taxable_total": sum((it["taxable"] for it in items), Decimal("0")),
        "gst_total": sum((it["gst"] for it in items), Decimal("0")),
        "amount_total": sum((it["line_total"] for it in items), Decimal("0")),
    }


def total(items: list[dict]) -> Decimal | None:
    """The sum of the product amounts, or None when any product has no amount."""
    if not items or any(it.get("amount") is None for it in items):
        return None
    return sum((Decimal(str(it["amount"])) for it in items), Decimal("0"))


def summary_name(items: list[dict]) -> str:
    first = items[0]["product"]
    if len(items) == 1:
        return first[:160]
    tail = f" + {len(items) - 1} more"
    return first[: 160 - len(tail)] + tail


def order_summary(items: list[dict]) -> dict:
    """The order columns that follow from its products."""
    first = items[0]
    units = {it["unit"] for it in items}
    v = {
        "product": summary_name(items),
        "quantity": sum(it["quantity"] for it in items),
        "unit": first["unit"] if len(units) == 1 else "pcs",
    }
    single = len(items) == 1
    for f in SPEC_FIELDS:
        v[f] = first.get(f) if single else None
    v["file_options"] = list(first.get("file_options") or []) if single else []
    v["rate"] = first.get("rate") if single else None
    taxed = tax_totals(items)
    if taxed:
        v.update(taxed)  # v2.14: the order amount includes GST
    else:
        t = total(items)
        if t is not None:
            v["amount_total"] = t
        v["taxable_total"] = v["gst_total"] = None
    return v


def describe(items) -> str:
    """One line per product, for the order timeline."""
    lines = []
    for n, it in enumerate(items, start=1):
        g = (lambda k: it.get(k)) if isinstance(it, dict) else (lambda k: getattr(it, k, None))
        spec = ", ".join(x for x in (g("finished_size"), g("paper_type"), f"{g('gsm')} GSM" if g("gsm") else None,
                                     g("paper_size"),  # v2.52.1: removing an old paper size counts as a change
                                     g("printing_colours"), g("printing_sides"),
                                     f"{g('lamination')} lamination ({g('lamination_sides')})" if g("lamination") and g("lamination_sides")
                                     else g("lamination")) if x)
        price = f" @ {_money(g('rate'))}" if g("rate") is not None else ""
        amt = f" = {_money(g('amount'))}" if g("amount") is not None else ""
        rate = (it.get("gst_rate") if isinstance(it, dict) else getattr(it, "gst_rate", None))
        tax = f", GST {Decimal(str(rate)).normalize():f}%" if rate is not None else ""
        line = f"{n}. {g('product')} × {g('quantity')} {g('unit')}{price}{amt}{tax}{f' ({spec})' if spec else ''}"
        # v2.49.1: file cover options, finishing and details count as changes too (were ignored before)
        opts = list(g("file_options") or [])
        if opts:
            from app.services.orders import FILE_OPTIONS

            line += " · Options: " + ", ".join(FILE_OPTIONS.get(x, x) for x in opts)
        if g("finishing"):
            line += f" · Finishing: {g('finishing')}"
        if g("product_details"):
            line += f" · Details: {g('product_details')}"
        lines.append(line)
    return "\n".join(lines)


def item_dict(it) -> dict:
    d = {k: getattr(it, k) for k in ITEM_FIELDS} | {"position": it.position}
    if hasattr(it, "gst_rate"):  # sales-order products (v2.14)
        d.update({k: getattr(it, k) for k in TAX_FIELDS})
    return d


def from_order(o) -> dict:
    """Product 1 built from an order's own columns (orders made by older screens or tools)."""
    return {
        "product": o.product, "product_details": o.product_details, "finished_size": o.finished_size,
        "quantity": o.quantity, "unit": o.unit or "pcs", "paper_type": o.paper_type, "gsm": o.gsm,
        "paper_size": o.paper_size, "printing_colours": o.printing_colours, "printing_sides": o.printing_sides,
        "lamination": o.lamination, "lamination_sides": getattr(o, "lamination_sides", None),
        "finishing": o.finishing, "file_options": list(o.file_options or []),
        "rate": o.rate, "amount": o.amount_total, "gst_rate": Decimal("18"),
    }


def write(rows: list, items: list[dict], make) -> None:
    """Update the stored product rows in place to match `items` (`make()` creates a new row)."""
    for pos, it in enumerate(items, start=1):
        if pos <= len(rows):
            row = rows[pos - 1]
        else:
            row = make()
            rows.append(row)
        row.position = pos
        for k in ITEM_FIELDS:
            setattr(row, k, list(it[k] or []) if k == "file_options" else it[k])
        if hasattr(row, "gst_rate"):  # sales-order products (v2.14)
            for k in TAX_FIELDS:
                if k in it:
                    setattr(row, k, it[k])
    del rows[len(items):]


def sync_order(o, items: list[dict] | None) -> None:
    """Store the order's products. Without `items` (older screens, tools), product 1 follows the order's
    own columns when the order has a single product."""
    from app.models import OrderItem

    if items is not None:
        write(o.items, items, OrderItem)
    elif not o.items:
        one = [from_order(o)]
        if o.tax_mode == "exclusive":
            one[0]["amount"] = None  # the order amount includes GST; the price before tax isn't known
        apply_tax(one, o.tax_mode)
        write(o.items, one, OrderItem)
    elif len(o.items) == 1:
        # Older screens / tools changed the order's own columns: copy the description, never the prices.
        row, src = o.items[0], from_order(o)
        for k in ("product", "quantity", "unit", "file_options", *SPEC_FIELDS):
            setattr(row, k, list(src[k] or []) if k == "file_options" else src[k])
