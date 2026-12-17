"""v2.8: import old sale orders from the billing software's "Sale Order" PDFs.

Flow (Boss / management):
1. preview: upload many PDFs (or one zip). Each is read, matched to a salesperson by "Order By", and checked.
   Nothing is saved to orders yet; the files wait in storage/order_import/<token>/ for up to a day.
2. commit: every good PDF becomes an OLD sales order, already submitted, waiting at Management Review in that
   salesperson's account, with the original PDF attached. No alert per order; one summary notification.
   An old order number is never imported twice.

Old orders then follow the normal stages (Satish / Lallan Sir assign a designer, and so on) but get no 30-minute
call timer, no delay alerts, and are left out of performance reports.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import time
import uuid
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import OrderFile, SalesOrder, User
from app.services import order_items
from app.services import orders as base
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify

MAX_FILES = 1000
MAX_PDF_BYTES = 10 * 1024 * 1024
DATE_RE = r"(\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4})"
MONEY_RE = r"([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
PHONE_RE = re.compile(r"(?<!\d)(\+?91[\s-]?)?([6-9]\d{4}[\s-]?\d{5})(?!\d)")
GSTIN_RE = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z])\b")


def can_import(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "management")


def import_root() -> Path:
    return Path(get_settings().storage_dir) / "order_import"


# ----------------------------------------------------------------------------- reading one PDF

def _num(s: str | None) -> Decimal | None:
    if not s:
        return None
    try:
        return Decimal(s.replace(",", "").replace("₹", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _date(s: str | None) -> date | None:
    if not s:
        return None
    s = s.strip().replace("/", "-").replace(".", "-")
    for fmt in ("%d-%m-%Y", "%d-%m-%y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def _lines(words: list[dict], tol: float = 3.0) -> list[str]:
    """Group words into text lines (top to bottom, left to right)."""
    rows: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) <= tol:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [" ".join(x["text"] for x in sorted(r, key=lambda w: w["x0"])).strip() for r in rows]


def _find(words: list[dict], *seq: str) -> dict | None:
    """First word starting a sequence of words on the same line, e.g. _find(words, "Order", "From")."""
    low = [w["text"].lower().rstrip(":") for w in words]
    for i, w in enumerate(words):
        if low[i] != seq[0].lower():
            continue
        ok, j = True, i
        for s in seq[1:]:
            j += 1
            if j >= len(words) or low[j] != s.lower() or abs(words[j]["top"] - w["top"]) > 4:
                ok = False
                break
        if ok:
            return w
    return None


HEADER_KEYS = [
    # (key, words that start the column header)
    ("item", ("item", "particulars", "description")),
    ("hsn", ("hsn", "hsn/sac", "sac")),
    ("colour", ("colour", "color")),
    ("material", ("materia", "material")),
    ("gsm", ("paper", "gsm")),
    ("sides", ("single", "side", "sided")),
    ("size", ("size",)),
    ("qty", ("quantity", "qty")),
    ("unit", ("unit",)),
    ("rate", ("price/", "price", "rate")),
    ("amount", ("amount",)),
]


def _items(words: list[dict]) -> list[dict]:
    head = _find(words, "Item", "name") or _find(words, "Item")
    if head is None:
        return []
    band = [w for w in words if head["top"] - 16 <= w["top"] <= head["top"] + 18]
    cols: dict[str, list[dict]] = {}
    price_x = None
    for w in sorted(band, key=lambda w: w["x0"]):
        t = w["text"].lower()
        if t.startswith("price"):
            price_x = w["x0"]
    for w in band:
        t = w["text"].lower()
        if t in ("name", "l", "print") and cols:
            # continuation of a header ("Item name", "Materia-l", "side print")
            pass
        key = None
        if t == "unit" and price_x is not None and abs(w["x0"] - price_x) < 25:
            key = "rate"
        else:
            for k, starts in HEADER_KEYS:
                if t in starts:
                    key = k
                    break
        if t == "name" and "item" in cols:
            key = "item"
        if t == "print" and "sides" in cols:
            key = "sides"
        if key:
            cols.setdefault(key, []).append(w)
    if "item" not in cols:
        return []
    spans = {k: (min(w["x0"] for w in v), max(w["x1"] for w in v)) for k, v in cols.items()}
    centers = {k: (a + b) / 2 for k, (a, b) in spans.items() if k != "item"}
    item_x0 = spans["item"][0]
    first_other = min((a for k, (a, _) in spans.items() if k != "item"), default=10_000)
    header_bottom = max(w["bottom"] for w in band)
    total = next((w for w in sorted(words, key=lambda w: w["top"])
                  if w["text"] == "Total" and w["top"] > header_bottom and w["x0"] < first_other), None)
    end = total["top"] - 2 if total else header_bottom + 400
    body = [w for w in words if header_bottom + 1 < w["top"] < end and w["text"] != "₹"]
    anchors = sorted((w for w in body if w["x1"] < item_x0 + 2 and re.fullmatch(r"\d{1,3}\.?", w["text"])),
                     key=lambda w: w["top"])
    if not anchors:
        return []
    rows: list[dict[str, list[dict]]] = [{} for _ in anchors]
    for w in body:
        if w in anchors:
            continue
        i = min(range(len(anchors)), key=lambda k: abs(anchors[k]["top"] - w["top"]))
        if w["x0"] >= item_x0 - 3 and w["x1"] <= first_other - 2:
            key = "item"
        elif centers:
            mid = (w["x0"] + w["x1"]) / 2
            key = min(centers, key=lambda k: abs(centers[k] - mid))
        else:
            continue
        if key == "gsm" and not re.search(r"\d", w["text"]) and "material" in spans:
            key = "material"  # a word that spilled over from the paper-type column
        rows[i].setdefault(key, []).append(w)
    out = []
    for r in rows:
        cell = {k: " ".join(x["text"] for x in sorted(v, key=lambda w: (round(w["top"]), w["x0"]))).strip()
                for k, v in r.items()}
        if not cell.get("item"):
            continue
        out.append(cell)
    return out


def _region(words: list[dict], x0: float, x1: float, top: float, bottom: float) -> list[str]:
    return [ln for ln in _lines([w for w in words if x0 <= w["x0"] < x1 and top < w["top"] < bottom]) if ln]


def parse_pdf(data: bytes) -> dict:
    """Read a "Sale Order" PDF. Returns the fields found plus 'errors' (can't import) and 'warnings'."""
    import pdfplumber  # imported here so the rest of the app runs even before `pip install pdfplumber`

    errors: list[str] = []
    warnings: list[str] = []
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            if not pdf.pages:
                return {"errors": ["The PDF has no pages."], "warnings": []}
            page = pdf.pages[0]
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False)
            text = page.extract_text() or ""
            width = page.width
            if len(pdf.pages) > 1:
                for p in pdf.pages[1:]:
                    text += "\n" + (p.extract_text() or "")
                warnings.append("More than one page: only the first page's items were read.")
    except Exception:  # noqa: BLE001
        return {"errors": ["This file couldn't be read as a PDF."], "warnings": []}
    if len(words) < 10:
        return {"errors": ["No text found (a scanned PDF?). Enter this order by hand."], "warnings": []}

    def rx(pattern: str, flags: int = 0) -> str | None:
        m = re.search(pattern, text, flags)
        return m.group(1).strip() if m else None

    out: dict = {}
    out["old_order_no"] = rx(r"Order No\.?\s*:?\s*([A-Za-z0-9/-]+)")
    due_txt = rx(r"Due Date\s*:?\s*" + DATE_RE)
    out["due_date"] = _date(due_txt)
    out["old_order_date"] = _date(rx(r"(?<!Due )\bDate\s*:?\s*" + DATE_RE))
    out["order_by"] = rx(r"Order By\s*:?\s*([^\n]+)")

    # Customer ("Order From"), transport (middle column)
    of = _find(words, "Order", "From")
    tr = _find(words, "Transportation")
    od = _find(words, "Order", "Details")
    head = _find(words, "Item", "name") or _find(words, "Item")
    bottom = head["top"] - 18 if head else (of["top"] + 120 if of else 0)
    if of:
        left_end = tr["x0"] - 4 if tr else width * 0.38
        cust = _region(words, of["x0"] - 2, left_end, of["bottom"] + 1, bottom)
        if cust:
            out["customer_name"] = cust[0][:160]
            rest = []
            for ln in cust[1:]:
                ph = PHONE_RE.search(ln.replace(" ", "")) or PHONE_RE.search(ln)
                gst = GSTIN_RE.search(ln.upper())
                if gst and not out.get("gstin"):
                    out["gstin"] = gst.group(1)
                elif ph and not out.get("customer_phone") and re.search(r"(ph|mob|contact|tel|\d{10})", ln, re.I):
                    out["customer_phone"] = re.sub(r"[\s-]", "", ph.group(2))
                elif re.match(r"state\s*:", ln, re.I):
                    out["state"] = re.sub(r"^state\s*:\s*(\d{2}\s*-\s*)?", "", ln, flags=re.I).strip()[:80]
                elif re.match(r"email\s*:", ln, re.I):
                    pass
                else:
                    rest.append(ln)
            if rest:
                out["billing_address"] = "\n".join(rest)[:2000]
    if tr:
        mid_end = od["x0"] - 4 if od else width * 0.7
        mid = " ".join(_region(words, tr["x0"] - 2, min(mid_end, width * 0.62), tr["bottom"] + 1, bottom))
        m = re.search(r"Transport Name\s*:?\s*(.*?)(?=Delivery Location|$)", mid)
        if m and m.group(1).strip():
            out["delivery_mode"] = m.group(1).strip()[:40]
        m = re.search(r"Delivery Location\s*:?\s*(.*)$", mid)
        if m and m.group(1).strip():
            out["shipping_address"] = m.group(1).strip()[:2000]
    if not out.get("customer_name"):
        errors.append("Customer name (Order From) not found.")

    # Items
    items = _items(words)
    if not items:
        errors.append("No item lines found.")
    parsed_items = []
    for it in items:
        g = it.get("gsm") or ""
        m = re.search(r"\d{2,4}", g)
        if m and m.group(0) != g.strip():  # e.g. "paper130": keep the number, the word goes to paper type
            extra = re.sub(r"\d{2,4}|gsm", "", g, flags=re.I).strip()
            it["gsm"] = m.group(0)
            if extra:
                it["material"] = f"{it.get('material') or ''} {extra}".strip()
        qty = _num(it.get("qty"))
        parsed_items.append({
            "name": re.sub(r"\.$", "", it.get("item", "")).strip(), "colour": it.get("colour"),
            "material": it.get("material"), "gsm": it.get("gsm"), "sides": it.get("sides"), "size": it.get("size"),
            "qty": qty, "unit": (it.get("unit") or "pcs").lower()[:20], "rate": _num(it.get("rate")),
            "amount": _num(it.get("amount")), "hsn": it.get("hsn"),
        })
    out["items"] = parsed_items

    # Totals
    cur = r"\s*[^\d\s]{0,2}\s*"  # the ₹ sign (sometimes missing or another symbol in the PDF text)
    totals = re.findall(r"(?:^|\s)Total" + cur + MONEY_RE + r"(?=\s|$)", text)
    out["amount_total"] = _num(totals[-1]) if totals else None
    out["advance"] = _num(rx(r"Advance" + cur + MONEY_RE)) or (Decimal("0") if out["amount_total"] is not None else None)
    out["balance"] = _num(rx(r"Balance" + cur + MONEY_RE))

    # Description (left column under "Description")
    de = _find(words, "Description")
    stop = _find(words, "Order", "Amount") or _find(words, "Pay", "To")
    desc: list[str] = []
    if de:
        right = _find(words, "Sub", "Total")
        desc = _region(words, de["x0"] - 2, (right["x0"] - 4) if right else width * 0.5, de["bottom"] + 1,
                       stop["top"] - 2 if stop else de["top"] + 120)
    out["description"] = desc

    # Checks
    if not out.get("old_order_no"):
        errors.append("Order No. not found.")
    if not out.get("order_by"):
        errors.append("'Order By' (salesperson) not found.")
    if parsed_items and not parsed_items[0]["qty"]:
        errors.append("Quantity not found on the first item.")
    if len(parsed_items) > 1:
        warnings.append(f"{len(parsed_items)} products: each is added as its own product on the order.")
    if out.get("amount_total") is not None and out.get("advance") is not None and out["advance"] > out["amount_total"]:
        warnings.append("Advance is more than the total; the advance was left empty.")
        out["advance"] = None
    if not out.get("customer_phone"):
        warnings.append("No customer phone on the PDF.")
    out["errors"], out["warnings"] = errors, warnings
    return out


def to_order_values(p: dict) -> tuple[dict, list[str]]:
    """Map what was read from the PDF onto sales order fields."""
    notes: list[str] = []
    first = p["items"][0]
    v: dict = {
        "customer_name": p.get("customer_name"), "customer_phone": p.get("customer_phone") or "",
        "billing_address": p.get("billing_address"), "shipping_address": p.get("shipping_address"),
        "state": p.get("state"), "gstin": p.get("gstin"), "delivery_mode": p.get("delivery_mode"),
        "product": first["name"][:160] or "Item", "quantity": int(first["qty"]), "unit": first["unit"] or "pcs",
        "printing_colours": (first.get("colour") or None) and first["colour"][:40],
        "paper_type": (first.get("material") or None) and first["material"][:80],
        "gsm": (first.get("gsm") or None) and first["gsm"][:20],
        "finished_size": (first.get("size") or None) and first["size"][:80],
        "rate": first.get("rate") if len(p["items"]) == 1 else None,
        "amount_total": p.get("amount_total"), "advance": p.get("advance"),
        "delivery_date": p.get("due_date"), "design_type": "new_design",
    }
    sides = (first.get("sides") or "").strip().lower()
    if sides in ("yes", "y", "single", "single side"):
        v["printing_sides"] = "Single side"
    elif sides in ("no", "n", "both", "double", "both sides"):
        v["printing_sides"] = "Both sides"
    lines = []
    for i, it in enumerate(p["items"], start=1):
        spec = ", ".join(x for x in (it.get("colour"), it.get("material"), f"{it['gsm']} gsm" if it.get("gsm") else None,
                                     it.get("size")) if x)
        price = f" @ ₹{it['rate']}" if it.get("rate") is not None else ""
        amt = f" = ₹{it['amount']:,}" if it.get("amount") is not None else ""
        lines.append(f"{i}. {it['name']}{f' ({spec})' if spec else ''} — {it['qty'] or '?'} {it['unit']}{price}{amt}")
    v["product_details"] = "\n".join(lines)[:5000]
    desc = p.get("description") or []
    joined = " ".join(desc).lower()
    lam = re.search(r"(gloss|glossy|matt|matte|velvet)\s*(?:\+\s*spot\s*uv)?\s*lamination", joined)
    if lam:
        kind = {"glossy": "Gloss", "gloss": "Gloss", "matte": "Matt", "matt": "Matt", "velvet": "Velvet"}[lam.group(1)]
        v["lamination"] = kind + (" + Spot UV" if "spot uv" in joined and kind in ("Gloss", "Matt") else "")
    elif "lamination" in joined and "without lamination" not in joined and "no lamination" not in joined:
        notes.append("Lamination mentioned but its type wasn't clear.")
    opts = []
    if "pocket" in joined:
        if "left" in joined and "right" in joined or "both pocket" in joined or "two pocket" in joined:
            opts += ["left_pocket", "right_pocket"]
        elif "left" in joined:
            opts.append("left_pocket")
        else:
            opts.append("right_pocket")
            if "right" not in joined:
                notes.append("Pocket side not written: set to right pocket.")
    if "clip" in joined:
        opts.append("clip")
    if "spine" in joined:
        opts.append("spine")
    if opts:
        v["file_options"] = opts
    if desc:
        v["special_instructions"] = "From the old sale order:\n" + "\n".join(desc)
    # v2.12: every item on the PDF becomes its own product (product 1 also gets the lamination / file options).
    items = []
    for n, it in enumerate(p["items"], start=1):
        s = (it.get("sides") or "").strip().lower()
        items.append({
            "product": (it["name"] or "Item")[:160], "quantity": int(it["qty"] or 1), "unit": it["unit"] or "pcs",
            "printing_colours": (it.get("colour") or None) and it["colour"][:40],
            "paper_type": (it.get("material") or None) and it["material"][:80],
            "gsm": (it.get("gsm") or None) and it["gsm"][:20],
            "finished_size": (it.get("size") or None) and it["size"][:80],
            "printing_sides": "Single side" if s in ("yes", "y", "single", "single side")
            else "Both sides" if s in ("no", "n", "both", "double", "both sides") else None,
            "lamination": v.get("lamination") if n == 1 else None,
            "file_options": v.get("file_options") if n == 1 else None,
            "rate": it.get("rate"), "amount": it.get("amount"),
        })
    v["items"] = items
    return {k: x for k, x in v.items() if x not in (None, "") or k == "customer_phone"}, notes


# ----------------------------------------------------------------------------- matching salespeople

def _norm(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def salespeople(db: Session) -> list[User]:
    return [u for u in base.people_with_role(db, "salesperson") if u.is_active]


def match_salesperson(name: str | None, people: list[User]) -> User | None:
    n = _norm(name or "")
    if not n:
        return None
    for test in (lambda u: _norm(u.full_name) == n, lambda u: _norm(u.username) == n,
                 lambda u: _norm(u.full_name.split()[0]) == n if u.full_name else False):
        hits = [u for u in people if test(u)]
        if len(hits) == 1:
            return hits[0]
    return None


# ----------------------------------------------------------------------------- preview / commit

def _cleanup_old() -> None:
    root = import_root()
    if not root.is_dir():
        return
    for d in root.iterdir():
        try:
            if d.is_dir() and time.time() - d.stat().st_mtime > 86_400:
                shutil.rmtree(d, ignore_errors=True)
        except OSError:
            pass


def _collect(files: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Unpack zips; keep PDFs only."""
    out: list[tuple[str, bytes]] = []
    for name, data in files:
        if name.lower().endswith(".zip"):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for info in z.infolist():
                        if info.is_dir() or not info.filename.lower().endswith(".pdf"):
                            continue
                        if info.file_size > MAX_PDF_BYTES:
                            out.append((Path(info.filename).name, b""))
                            continue
                        out.append((Path(info.filename).name, z.read(info)))
            except zipfile.BadZipFile as e:
                raise ServiceError(f"{name} is not a valid zip file.") from e
        else:
            out.append((name, data))
        if len(out) > MAX_FILES:
            raise ServiceError(f"At most {MAX_FILES} PDFs at a time.")
    return out


def _row(db: Session, i: int, name: str, data: bytes, people: list[User], seen: set[str]) -> dict:
    row: dict = {"index": i, "filename": name, "errors": [], "warnings": []}
    if not data or not data.startswith(b"\x25PDF"):  # "%PDF"
        row["errors"].append("Not a PDF (or larger than 10 MB).")
        return row
    p = parse_pdf(data)
    row["errors"] += p.get("errors", [])
    row["warnings"] += p.get("warnings", [])
    sp = match_salesperson(p.get("order_by"), people)
    row.update({
        "old_order_no": p.get("old_order_no"), "old_order_date": p.get("old_order_date"),
        "due_date": p.get("due_date"), "customer_name": p.get("customer_name"), "customer_phone": p.get("customer_phone"),
        "order_by": p.get("order_by"), "salesperson_id": sp.id if sp else None,
        "salesperson": sp.full_name if sp else None,
        "product": p["items"][0]["name"] if p.get("items") else None,
        "quantity": int(p["items"][0]["qty"]) if p.get("items") and p["items"][0]["qty"] else None,
        "unit": p["items"][0]["unit"] if p.get("items") else None, "items": len(p.get("items") or []),
        "amount_total": p.get("amount_total"), "advance": p.get("advance"),
        "description": p.get("description") or [],
    })
    if not row["errors"]:
        vals, notes = to_order_values(p)
        row["warnings"] += notes
        row["lamination"] = vals.get("lamination")
        row["file_options"] = vals.get("file_options")
    row["draft"] = draft(p)  # v2.20: what the edit form starts from
    no = row.get("old_order_no")
    if no:
        if no in seen:
            row["errors"].append(f"Order No. {no} appears twice in this upload.")
        elif db.scalar(select(SalesOrder.order_code).where(SalesOrder.old_order_no == no)):
            row["duplicate"] = True
            row["errors"].append(f"Order No. {no} was already imported.")
        seen.add(no)
    if not sp and not row["errors"]:
        row["warnings"].append(f"'Order By: {p.get('order_by')}' doesn't match a salesperson — choose one.")
    return row


# ----------------------------------------------------------------------------- v2.20: correcting before import

EDIT_FIELDS = ("customer_name", "customer_company", "customer_phone", "billing_address", "shipping_address", "city",
               "state", "pincode", "gstin", "delivery_mode", "special_instructions", "amount_total", "advance")
ITEM_FIELDS = ("product", "quantity", "unit", "finished_size", "paper_type", "gsm", "printing_colours",
               "printing_sides", "lamination", "lamination_sides", "file_options", "rate", "amount", "product_details")


def draft(p: dict) -> dict:
    """Everything the CRM read from one PDF, in the shape of the edit form (works even when reading failed)."""
    if p.get("items"):
        try:
            vals, _ = to_order_values(p)
        except Exception:  # noqa: BLE001 — a half-read PDF still gets a form
            vals = {}
    else:
        vals = {}
    d = {k: (str(vals[k]) if isinstance(vals.get(k), Decimal) else vals.get(k)) for k in EDIT_FIELDS}
    for k in ("customer_name", "customer_phone", "billing_address", "shipping_address", "state", "gstin", "delivery_mode"):
        if not d.get(k) and p.get(k):
            d[k] = p[k]
    for k in ("amount_total", "advance"):
        if d.get(k) is None and p.get(k) is not None:
            d[k] = str(p[k])
    d["items"] = [{k: (str(it[k]) if isinstance(it.get(k), Decimal) else it.get(k)) for k in ITEM_FIELDS}
                  for it in (vals.get("items") or [])]
    if not d["items"]:
        d["items"] = [{k: None for k in ITEM_FIELDS} | {"quantity": None, "unit": "pcs"}]
    od = p.get("old_order_date")
    d["old_order_no"] = p.get("old_order_no")
    d["old_order_date"] = od.isoformat() if isinstance(od, date) else od
    return d


def check_edit(db: Session, values: dict, *, other_nos: set[str] | None = None) -> tuple[dict, str, date | None]:
    """Check a corrected order the same way as a normal one. Returns (order values, old order no, old order date)."""
    from pydantic import ValidationError

    from app.schemas.orders import OrderFields

    raw = dict(values or {})
    no = " ".join(str(raw.pop("old_order_no", "") or "").split())[:30]
    od_raw = raw.pop("old_order_date", None)
    if not no:
        raise ServiceError("Enter the old order number.", field="old_order_no")
    od = None
    if od_raw:
        try:
            od = date.fromisoformat(str(od_raw)[:10])
        except ValueError:
            raise ServiceError("Enter a valid old order date.", field="old_order_date") from None
        if od > date.today():
            raise ServiceError("The old order date can't be in the future.", field="old_order_date")
    fields = {k: raw.get(k) for k in EDIT_FIELDS if k in raw}
    items = [{k: it.get(k) for k in ITEM_FIELDS if k in it} for it in (raw.get("items") or []) if isinstance(it, dict)]
    items = [it for it in items if any(v not in (None, "", []) for v in it.values())]
    if not items:
        raise ServiceError("Add at least one product.", field="items")
    try:
        clean = OrderFields(**fields, items=items).model_dump(exclude_none=True)
    except ValidationError as e:
        err = e.errors()[0]
        loc = list(err.get("loc", ()))
        names = {"customer_phone": "Phone", "gstin": "GSTIN", "pincode": "Pincode", "amount_total": "Order total",
                 "advance": "Advance", "quantity": "Quantity", "rate": "Rate", "amount": "Amount", "customer_name": "Customer name"}
        where = (f"Product {loc[1] + 1} " if len(loc) > 2 and loc[0] == "items" and isinstance(loc[1], int) else "")
        where += names.get(str(loc[-1]), str(loc[-1]).replace("_", " ").capitalize()) if loc else ""
        msg = str(err.get("msg", "")).replace("Value error, ", "")
        raise ServiceError(f"{where}: {msg}" if where else msg, field=str(loc[0]) if loc else None) from None
    if not clean.get("customer_name"):
        raise ServiceError("Enter the customer's name.", field="customer_name")
    for n, it in enumerate(clean.get("items") or [], start=1):
        if not it.get("product"):
            raise ServiceError(f"Product {n}: enter the product name.", field="items")
        if not it.get("quantity"):
            raise ServiceError(f"Product {n}: enter the quantity.", field="items")
    if clean.get("advance") is not None and clean.get("amount_total") is not None and clean["advance"] > clean["amount_total"]:
        raise ServiceError("The advance can't be more than the order total.", field="advance")
    if other_nos and no in other_nos:
        raise ServiceError(f"Order No. {no} is in this upload twice.", field="old_order_no")
    if db.scalar(select(SalesOrder.order_code).where(SalesOrder.old_order_no == no)):
        raise ServiceError(f"Order No. {no} was already imported.", field="old_order_no")
    clean.setdefault("customer_phone", "")
    clean.setdefault("design_type", "new_design")
    return clean, no, od


def _meta(user: User, token: str) -> tuple[Path, dict]:
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        raise NotFoundError("This upload has expired. Upload the PDFs again.")
    folder = import_root() / token
    meta_file = folder / "files.json"
    if not meta_file.is_file():
        raise NotFoundError("This upload has expired. Upload the PDFs again.")
    meta = json.loads(meta_file.read_text(encoding="utf-8"))
    if meta.get("user") != user.id:
        raise ForbiddenError("This upload belongs to someone else.")
    return folder, meta


def pdf_path(user: User, token: str, index: int) -> Path:
    if not can_import(user):
        raise ForbiddenError("Only the Boss and management can import old orders.")
    folder, meta = _meta(user, token)
    if str(int(index)) not in meta["names"]:
        raise NotFoundError("File not found in this upload.")
    path = folder / f"{int(index)}.pdf"
    if not path.is_file():
        raise NotFoundError("File not found in this upload.")
    return path


def page_image(path: Path, page: int = 0) -> tuple[bytes, int]:
    """One page of an uploaded PDF as a PNG (pages can't be shown in a frame on this site)."""
    import pdfplumber

    try:
        with pdfplumber.open(str(path)) as pdf:
            n = len(pdf.pages)
            if n == 0:
                raise NotFoundError("The PDF has no pages.")
            pg = pdf.pages[max(0, min(int(page), n - 1))]
            img = pg.to_image(resolution=130).original
            buf = io.BytesIO()
            img.save(buf, format="PNG", optimize=True)
            return buf.getvalue(), n
    except NotFoundError:
        raise
    except Exception:  # noqa: BLE001
        raise ServiceError("This PDF couldn't be shown. Use 'Open PDF' instead.") from None


def preview(db: Session, user: User, files: list[tuple[str, bytes]]) -> dict:
    if not can_import(user):
        raise ForbiddenError("Only the Boss and management can import old orders.")
    _cleanup_old()
    pdfs = _collect(files)
    if not pdfs:
        raise ServiceError("Choose the sale order PDFs (or one zip of them).")
    token = uuid.uuid4().hex
    folder = import_root() / token
    folder.mkdir(parents=True, exist_ok=True)
    names = {}
    for i, (name, data) in enumerate(pdfs):
        (folder / f"{i}.pdf").write_bytes(data)
        names[i] = name
    (folder / "files.json").write_text(json.dumps({"user": user.id, "names": names}), encoding="utf-8")
    people = salespeople(db)
    seen: set[str] = set()
    rows = [_row(db, i, name, data, people, seen) for i, (name, data) in enumerate(pdfs)]
    return {
        "token": token, "rows": rows,
        "ready": sum(1 for r in rows if not r["errors"] and r["salesperson_id"]),
        "needs_salesperson": sum(1 for r in rows if not r["errors"] and not r["salesperson_id"]),
        "problems": sum(1 for r in rows if r["errors"]),
        "salespeople": [{"id": u.id, "name": u.full_name} for u in people],
    }


def commit(db: Session, user: User, token: str, overrides: dict[int, int], skip: set[int], *, ip: str | None,
           edits: dict[int, dict] | None = None) -> dict:
    if not can_import(user):
        raise ForbiddenError("Only the Boss and management can import old orders.")
    folder, meta = _meta(user, token)
    edits = edits or {}
    people = {u.id: u for u in salespeople(db)}
    created: list[SalesOrder] = []
    skipped: list[dict] = []
    seen: set[str] = set()
    for key, name in meta["names"].items():
        i = int(key)
        if i in skip:
            continue
        data = (folder / f"{i}.pdf").read_bytes()
        edited = i in edits
        if edited:
            # v2.20: the corrected values from the edit form are used instead of what was read
            if not data.startswith(b"\x25PDF"):
                skipped.append({"filename": name, "reason": "Not a PDF."})
                continue
            try:
                vals, old_no, old_date = check_edit(db, edits[i], other_nos=seen)
            except ServiceError as e:
                skipped.append({"filename": name, "reason": str(e)})
                continue
            seen.add(old_no)
            sp_id = overrides.get(i)
            if not sp_id:
                found = match_salesperson(parse_pdf(data).get("order_by"), list(people.values()))
                sp_id = found.id if found else None
            if not sp_id or sp_id not in people:
                skipped.append({"filename": name, "reason": "No salesperson chosen"})
                continue
            pdf_total = vals.get("amount_total")
        else:
            row = _row(db, i, name, data, list(people.values()), seen)
            sp_id = overrides.get(i) or row.get("salesperson_id")
            if row["errors"] or not sp_id or sp_id not in people:
                skipped.append({"filename": name, "reason": "; ".join(row["errors"]) or "No salesperson chosen"})
                continue
            p = parse_pdf(data)
            vals, _notes = to_order_values(p)
            old_no, old_date = p["old_order_no"], p.get("old_order_date")
            pdf_total = p.get("amount_total")
        sp = people[sp_id]
        o = SalesOrder(salesperson_id=sp.id, created_by_id=user.id, customer_name="", customer_phone="", product="",
                       quantity=1, is_old=True, old_order_no=old_no, old_order_date=old_date)
        vals["tax_mode"] = "inclusive"  # v2.14: old sale orders' prices are taken as including 18% GST
        items = base._take_items(vals)
        if pdf_total is not None:
            vals["amount_total"] = pdf_total  # the PDF's (or corrected) total wins (it may include extras)
        base._apply(o, vals)
        db.add(o)
        db.flush()
        db.refresh(o)
        order_items.sync_order(o, items)
        db.flush()
        base._event(db, o, user, "order.created", frm=("", ""), ip=ip,
                    details={"salesperson_id": sp.id, "imported_from": name, "old_order_no": o.old_order_no,
                             "corrected_before_import": edited})
        # Submit straight to Management Review (as the salesperson's order), without the per-order alert.
        before = (o.stage, o.stage_status)
        o.stage, o.stage_status = "management", "pending"
        o.submitted_at = base.utcnow()
        o.submit_count += 1
        note = f"Old order no. {o.old_order_no} imported"
        if edited:
            note += f" · details corrected during import by {user.full_name}"
        base._event(db, o, user, "order.submitted", frm=before, ip=ip, remarks=note)
        # Keep the original PDF with the order.
        stored = f"{uuid.uuid4().hex}.pdf"
        d = base.order_dir(o.id)
        d.mkdir(parents=True, exist_ok=True)
        (d / stored).write_bytes(data)
        db.add(OrderFile(order_id=o.id, category="order", original_filename=name[:255], stored_filename=stored,
                         content_type="application/pdf", size_bytes=len(data),
                         sha256=hashlib.sha256(data).hexdigest(), uploaded_by_id=user.id))
        if o.advance and o.advance > 0:
            # v2.9: the advance on the old sale order counts as payment 1 (already received).
            from app.models import OrderPayment

            db.add(OrderPayment(order_id=o.id, checkpoint="advance", amount=o.advance, mode="other",
                                paid_on=o.old_order_date or base.utcnow().date(), status="verified",
                                note=f"Advance from the old sale order {o.old_order_no}", added_by_id=user.id,
                                added_at=base.utcnow(), verified_by_id=user.id, verified_at=base.utcnow()))
        created.append(o)
    db.flush()
    if created:
        codes = [o.order_code for o in created]
        log_activity(db, actor_id=user.id, action="order.old_imported", entity_type="sales_order", entity_id=None,
                     details={"count": len(created), "orders": codes[:500], "skipped": len(skipped)}, ip_address=ip)
        by_sp: dict[int, int] = {}
        for o in created:
            by_sp[o.salesperson_id] = by_sp.get(o.salesperson_id, 0) + 1
        admins = set(active_admin_ids(db))
        mgmt = {u.id for u in base.people_with_role(db, "management")} - admins
        title = f"{len(created)} old orders imported — waiting for review"
        body = "They are under Sales Orders → Needs review (filter: Old orders). No alerts or delay warnings for these."
        notify(db, list(admins), type="order.old_imported", title=title, body=body, actor_id=user.id,
               for_admin=True, link="/admin/orders?scope=review&old=only")
        notify(db, list(mgmt), type="order.old_imported", title=title, body=body, actor_id=user.id,
               link="/employee/orders?scope=review&old=only")
        for sp_id, n in by_sp.items():
            notify(db, [sp_id], type="order.old_imported", title=f"{n} of your old orders were added",
                   body="Imported from the old sale order PDFs. Please fill in any missing phone numbers.",
                   actor_id=user.id, link="/employee/orders?scope=mine&old=only")
    shutil.rmtree(folder, ignore_errors=True)
    return {"created": len(created), "skipped": skipped,
            "orders": [{"id": o.id, "order_code": o.order_code, "customer_name": o.customer_name} for o in created[:50]]}
