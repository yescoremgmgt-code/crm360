"""v2.15: Yes Print rate calculator — file covers.

The Boss keeps the rate card (paper, printing, plate, lamination, creasing, die cutting, fitting, margin) in
Rate settings. Anyone selling gets one exact rate per file; the cost breakup is for the Boss and management.

Formula (from the Boss, Nov 2026). Two covers fit on one 18x25 sheet; two 18x25 sheets make one 25x36 sheet.
    sheets_18x25  = ceil(quantity / 2)
    full_sheets   = sheets_18x25 / 2            (fraction kept)
    paper         = full_sheets × paper rate per 25x36 sheet
    printing      = max(printing minimum, sheets_18x25 × printing per sheet)
    plate         = plate per job
    lamination    = max(rate per 1000, sheets_18x25 / 1000 × rate per 1000)      (gloss or matt)
    cutting       = clip / pocket+clip: die cutting (includes the crease) ; pocket: creasing ; plain: 0
                    each max(rate per 1000, sheets_18x25 / 1000 × rate per 1000)
    fitting       = quantity × pocket fixing (pocket, pocket+clip) + quantity × clip fixing (clip, pocket+clip)
    total cost    = paper + printing + plate + lamination + cutting + fitting
    selling       = total cost × (1 + margin % / 100)
    rate per file = selling / quantity, rounded UP to the paisa; total = rate × quantity
Rates are before GST.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.models import AppSetting, User
from app.services import orders as base
from app.services.errors import ForbiddenError, ServiceError

KEY = "rate_card_file_cover"
CENT = Decimal("0.01")

# (key, label, default) — None = not set yet (the Boss fills it in)
CARD_FIELDS: list[tuple[str, str, Decimal | None]] = [
    ("fb_board_250_full_sheet", "Paper — FB board 250 GSM, per 25×36 sheet (single side)", Decimal("14.30")),
    ("art_paper_300_full_sheet", "Paper — art paper 300 GSM, per 25×36 sheet (both sides)", Decimal("16.44")),
    ("printing_per_sheet", "Printing, single side — per 18×25 sheet", Decimal("0.70")),
    ("printing_min", "Printing, single side — minimum per job", Decimal("700")),
    ("plate_per_job", "Plate, single side — per job", Decimal("850")),
    ("both_printing_per_sheet", "Printing, both sides — per 18×25 sheet", None),
    ("both_printing_min", "Printing, both sides — minimum per job", None),
    ("both_plate_per_job", "Plates, both sides — per job", None),
    ("gloss_per_1000", "Gloss lamination — per 1,000 sheets (also the minimum)", Decimal("850")),
    ("matt_per_1000", "Matt lamination — per 1,000 sheets (also the minimum)", Decimal("1100")),
    ("creasing_per_1000", "Creasing (pocket only) — per 1,000 sheets (also the minimum)", Decimal("150")),
    ("die_cutting_per_1000", "Die cutting (clip; includes crease) — per 1,000 sheets (also the minimum)", Decimal("300")),
    ("pocket_fixing_per_piece", "Pocket fixing — per cover, incl. labour", Decimal("1.00")),
    ("clip_fixing_per_piece", "Clip fixing — per cover", Decimal("1.50")),
    ("margin_percent", "Margin %", Decimal("80")),
]
LABELS = {k: label for k, label, _ in CARD_FIELDS}
FITTINGS = {"plain": "Plain (no pocket, no clip)", "pocket": "Pocket", "clip": "Clip", "pocket_clip": "Pocket + clip"}
LAMINATIONS = {"gloss": "Gloss", "matt": "Matt"}
SIDES = {"single": "Single side", "both": "Both sides"}
MAX_QTY = 10_000_000


def can_use(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "salesperson") or base.has_role(user, "management")


def sees_costs(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "management")


def get_card(db: Session) -> dict[str, Decimal | None]:
    row = db.get(AppSetting, KEY)
    saved = (row.value or {}) if row else {}
    out: dict[str, Decimal | None] = {}
    for k, _label, default in CARD_FIELDS:
        v = saved.get(k, None if k in saved else default)
        out[k] = Decimal(str(v)) if v not in (None, "") else None
    return out


def card_out(db: Session) -> dict:
    card = get_card(db)
    row = db.get(AppSetting, KEY)
    return {
        "fields": [{"key": k, "label": label, "value": card[k]} for k, label, _ in CARD_FIELDS],
        "updated_at": row.updated_at if row else None,
    }


def set_card(db: Session, admin: User, values: dict) -> dict:
    if not base.is_admin(admin):
        raise ForbiddenError("Only the Boss can change the rate card.")
    card = get_card(db)
    for k, v in values.items():
        if k not in LABELS:
            raise ServiceError(f"Unknown rate: {k}.")
        if v in (None, ""):
            card[k] = None
            continue
        d = Decimal(str(v))
        if d < 0 or d > 1_000_000:
            raise ServiceError(f"{LABELS[k]}: enter a value between 0 and 10,00,000.", field=k)
        card[k] = d.quantize(Decimal("0.0001")).normalize()
    if card["margin_percent"] is None:
        raise ServiceError("Margin % can't be empty.", field="margin_percent")
    row = db.get(AppSetting, KEY)
    if row is None:
        row = AppSetting(key=KEY, value={})
        db.add(row)
    row.value = {k: (str(v) if v is not None else None) for k, v in card.items()}
    row.updated_at, row.updated_by_id = datetime.now(timezone.utc), admin.id
    return card_out(db)


def _need(card: dict, *keys: str) -> list[Decimal]:
    missing = [LABELS[k] for k in keys if card.get(k) is None]
    if missing:
        raise ServiceError("Not set in Rate settings yet: " + "; ".join(missing) + ". Ask the Boss to fill it in.")
    return [card[k] for k in keys]


def _r(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def file_cover(card: dict, *, quantity: int | None, sides: str | None, lamination: str | None,
               fitting: str | None) -> dict:
    """One exact rate per file cover. Missing details are asked for, never guessed."""
    missing = []
    if not quantity:
        missing.append("quantity")
    if sides not in SIDES:
        missing.append("single or both side printing")
    if lamination not in LAMINATIONS:
        missing.append("lamination (gloss or matt)")
    if fitting not in FITTINGS:
        missing.append("pocket / clip (or plain)")
    if missing:
        raise ServiceError("Tell me the " + ", ".join(missing) + " to work out the rate.")
    if quantity < 1 or quantity > MAX_QTY:
        raise ServiceError("Enter a quantity between 1 and 1,00,00,000.", field="quantity")

    qty = Decimal(quantity)
    sheets = Decimal(math.ceil(quantity / 2))          # 18x25 sheets
    full = sheets / 2                                   # 25x36 sheets, fraction kept
    per_k = sheets / 1000

    if sides == "single":
        paper_rate, print_rate, print_min, plate = _need(card, "fb_board_250_full_sheet", "printing_per_sheet",
                                                         "printing_min", "plate_per_job")
        paper_name = "FB board 250 GSM"
    else:
        paper_rate, print_rate, print_min, plate = _need(card, "art_paper_300_full_sheet", "both_printing_per_sheet",
                                                         "both_printing_min", "both_plate_per_job")
        paper_name = "Art paper 300 GSM"
    (lam_rate,) = _need(card, f"{lamination}_per_1000")
    (margin,) = _need(card, "margin_percent")

    lines: list[dict] = []

    def add(key: str, label: str, how: str, amount: Decimal) -> None:
        lines.append({"key": key, "label": label, "how": how, "amount": _r(amount)})

    add("paper", f"Paper ({paper_name})", f"{_fmt(full)} sheets of 25×36 × ₹{_fmt(paper_rate)}", full * paper_rate)
    raw = sheets * print_rate
    add("printing", "Printing", f"{_fmt(sheets)} sheets × ₹{_fmt(print_rate)} = ₹{_fmt(_r(raw))}"
        + (f" → minimum ₹{_fmt(print_min)}" if raw < print_min else ""), max(print_min, raw))
    add("plate", "Plate" if sides == "single" else "Plates", "per job", plate)
    raw = per_k * lam_rate
    add("lamination", f"{LAMINATIONS[lamination]} lamination", f"{_fmt(sheets)} sheets at ₹{_fmt(lam_rate)} per 1,000"
        + (f" → minimum ₹{_fmt(lam_rate)}" if raw < lam_rate else ""), max(lam_rate, raw))
    if fitting in ("clip", "pocket_clip"):
        (cut,) = _need(card, "die_cutting_per_1000")
        raw = per_k * cut
        add("cutting", "Die cutting (includes crease)", f"{_fmt(sheets)} sheets at ₹{_fmt(cut)} per 1,000"
            + (f" → minimum ₹{_fmt(cut)}" if raw < cut else ""), max(cut, raw))
    elif fitting == "pocket":
        (cut,) = _need(card, "creasing_per_1000")
        raw = per_k * cut
        add("cutting", "Creasing", f"{_fmt(sheets)} sheets at ₹{_fmt(cut)} per 1,000"
            + (f" → minimum ₹{_fmt(cut)}" if raw < cut else ""), max(cut, raw))
    if fitting in ("pocket", "pocket_clip"):
        (pf,) = _need(card, "pocket_fixing_per_piece")
        add("pocket", "Pocket fixing", f"{_fmt(qty)} × ₹{_fmt(pf)}", qty * pf)
    if fitting in ("clip", "pocket_clip"):
        (cf,) = _need(card, "clip_fixing_per_piece")
        add("clip", "Clip fixing", f"{_fmt(qty)} × ₹{_fmt(cf)}", qty * cf)

    cost = sum((ln["amount"] for ln in lines), Decimal("0"))
    selling = _r(cost * (1 + margin / 100))
    rate = (selling / qty).quantize(CENT, rounding=ROUND_CEILING)
    return {
        "product": "File cover", "quantity": quantity, "sides": sides, "lamination": lamination, "fitting": fitting,
        "summary": f"{quantity:,} file covers, {SIDES[sides].lower()}, {LAMINATIONS[lamination].lower()} lamination, "
                   f"{FITTINGS[fitting].lower()}",
        "sheets_18x25": int(sheets), "full_sheets": full,
        "lines": lines, "cost": cost, "margin_percent": margin, "selling": selling,
        "rate": rate, "total": _r(rate * qty), "before_gst": True,
    }


def _fmt(d: Decimal) -> str:
    d = Decimal(d)
    s = f"{d.normalize():f}"
    if "." in s:
        whole, frac = s.split(".")
    else:
        whole, frac = s, ""
    whole = f"{int(whole):,}"
    if len(frac) == 1:
        frac += "0"  # ₹14.30, not ₹14.3
    return whole + (f".{frac}" if frac else "")


def calculate(db: Session, user: User, values: dict) -> dict:
    if not can_use(user):
        raise ForbiddenError("The rate calculator is for sales and management.")
    r = file_cover(get_card(db), quantity=values.get("quantity"), sides=values.get("sides"),
                   lamination=values.get("lamination"), fitting=values.get("fitting"))
    if not sees_costs(user):  # salespeople see the price, not the costs and margin
        r = {k: v for k, v in r.items() if k not in ("lines", "cost", "margin_percent", "selling", "full_sheets",
                                                       "sheets_18x25")}
    return r
