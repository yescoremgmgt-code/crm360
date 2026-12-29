"""v2.18: Ad Accounts — YCE Network clients whose ads we run.

- Who: the Boss always; anyone else only when the Boss switches "Ad Accounts" on for them (users.ads_enabled).
  Everyone allowed sees all ad clients.
- Each client has a passbook of entries:
    spend   — ad money spent on a platform (Meta, Google, YouTube, LinkedIn, Other)
    payment — money the client gave us
    fee     — our management fee
  Balance = opening balance + payments - spend - fees.
  Plus  = the client has an advance with us.  Minus = the client owes us.
- Nothing is lost: an edit or delete is written to ad_entry_history (frozen) with who, when, before and after.
  Deleted entries stay in the table (deleted_at) and no longer count.
"""
from __future__ import annotations

import io
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.sax.saxutils import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AdClient, AdEntry, AdEntryHistory, User
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

KINDS = {"spend": "Ad spend", "payment": "Payment received", "fee": "Our fee"}
PLATFORMS = {"meta": "Meta (Facebook / Instagram)", "google": "Google Ads", "youtube": "YouTube",
             "linkedin": "LinkedIn", "other": "Other"}
MODES = {"upi": "UPI", "bank": "Bank transfer", "cash": "Cash", "cheque": "Cheque", "card": "Card", "other": "Other"}
PROOF_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif", "application/pdf"}
CENT = Decimal("0.01")
ZERO = Decimal("0")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_boss(user: User) -> bool:
    return getattr(user.role, "value", user.role) == "admin"


def can_use(user: User) -> bool:
    return is_boss(user) or bool(getattr(user, "ads_enabled", False))


def _require(user: User) -> None:
    if not can_use(user):
        raise ForbiddenError("Ad Accounts is not switched on for you. Ask the Boss.")


def files_dir(client_id: int) -> Path:
    return Path(get_settings().storage_dir) / "ads" / str(int(client_id))


def _money(v) -> Decimal:
    try:
        d = Decimal(str(v)).quantize(CENT)
    except (InvalidOperation, ValueError, TypeError):
        raise ServiceError("Enter a valid amount.", field="amount") from None
    return d


def _s(v, n: int) -> str | None:
    v = (v or "").strip() if isinstance(v, str) else v
    return (v[:n] if isinstance(v, str) else v) or None


def signed(e: AdEntry) -> Decimal:
    """What an entry does to the balance: payments add, spend and fees subtract."""
    return e.amount if e.kind == "payment" else -e.amount


def balance_label(b: Decimal) -> str:
    if b > 0:
        return "advance"
    if b < 0:
        return "owes"
    return "settled"


# ----------------------------------------------------------------------------- clients

def _totals(db: Session, client_ids: list[int] | None = None, start: date | None = None,
            end: date | None = None) -> dict[int, dict[str, Decimal]]:
    q = (select(AdEntry.client_id, AdEntry.kind, func.sum(AdEntry.amount))
         .where(AdEntry.deleted_at.is_(None)).group_by(AdEntry.client_id, AdEntry.kind))
    if client_ids is not None:
        q = q.where(AdEntry.client_id.in_(client_ids))
    if start:
        q = q.where(AdEntry.entry_date >= start)
    if end:
        q = q.where(AdEntry.entry_date <= end)
    out: dict[int, dict[str, Decimal]] = {}
    for cid, kind, total in db.execute(q).all():
        out.setdefault(cid, {"spend": ZERO, "payment": ZERO, "fee": ZERO})[kind] = Decimal(total or 0)
    return out


def client_out(c: AdClient, t: dict[str, Decimal] | None = None) -> dict:
    t = t or {"spend": ZERO, "payment": ZERO, "fee": ZERO}
    bal = Decimal(c.opening_balance or 0) + t["payment"] - t["spend"] - t["fee"]
    return {"id": c.id, "name": c.name, "business_name": c.business_name, "phone": c.phone, "city": c.city,
            "business_type": c.business_type, "handled_by_id": c.handled_by_id,
            "handled_by": c.handled_by.full_name if c.handled_by else None,
            "opening_balance": str(c.opening_balance or ZERO), "default_fee": str(c.default_fee) if c.default_fee is not None else None,
            "notes": c.notes, "is_active": c.is_active,
            "total_spend": str(t["spend"]), "total_paid": str(t["payment"]), "total_fee": str(t["fee"]),
            "balance": str(bal), "balance_status": balance_label(bal),
            # v2.102 (Boss, 29 Dec 2026): what the client owes for ads actually spent, after their payments
            # (our fee is billed separately, so it is not in here). Negative = advance with us.
            "to_collect": str(to_collect(c, t))}


def to_collect(c: AdClient, t: dict[str, Decimal] | None) -> Decimal:
    t = t or {"spend": ZERO, "payment": ZERO, "fee": ZERO}
    return t["spend"] - t["payment"] - Decimal(c.opening_balance or 0)


def _client(db: Session, client_id: int) -> AdClient:
    c = db.get(AdClient, client_id)
    if c is None:
        raise NotFoundError("Ad client not found.")
    return c


def list_clients(db: Session, user: User, *, q: str | None = None, include_inactive: bool = False) -> list[dict]:
    _require(user)
    stmt = select(AdClient).order_by(func.lower(AdClient.name))
    if not include_inactive:
        stmt = stmt.where(AdClient.is_active.is_(True))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(func.lower(AdClient.name).like(like) | func.lower(func.coalesce(AdClient.business_name, "")).like(like)
                          | func.coalesce(AdClient.phone, "").like(like) | func.lower(func.coalesce(AdClient.city, "")).like(like))
    rows = db.scalars(stmt).all()
    tot = _totals(db, [c.id for c in rows]) if rows else {}
    return [client_out(c, tot.get(c.id)) for c in rows]


def _client_values(db: Session, values: dict, c: AdClient | None) -> dict:
    name = _s(values.get("name"), 160)
    if not name or len(name) < 2:
        raise ServiceError("Enter the client's name.", field="name")
    out = {"name": name, "business_name": _s(values.get("business_name"), 200), "phone": _s(values.get("phone"), 40),
           "city": _s(values.get("city"), 80), "business_type": _s(values.get("business_type"), 80),
           "notes": _s(values.get("notes"), 4000)}
    hid = values.get("handled_by_id")
    if hid:
        h = db.get(User, int(hid))
        if h is None or not h.is_active:
            raise ServiceError("Choose an active team member.", field="handled_by_id")
        out["handled_by_id"] = h.id
    else:
        out["handled_by_id"] = None
    ob = values.get("opening_balance")
    out["opening_balance"] = _money(ob) if ob not in (None, "") else ZERO
    if abs(out["opening_balance"]) >= Decimal("1000000000"):
        raise ServiceError("The opening balance is too large.", field="opening_balance")
    fee = values.get("default_fee")
    out["default_fee"] = _money(fee) if fee not in (None, "") else None
    if out["default_fee"] is not None and out["default_fee"] < 0:
        raise ServiceError("The fee can't be negative.", field="default_fee")
    if "is_active" in values and values["is_active"] is not None:
        out["is_active"] = bool(values["is_active"])
    same = db.scalar(select(AdClient.id).where(func.lower(AdClient.name) == name.lower(),
                                               func.lower(func.coalesce(AdClient.business_name, "")) == (out["business_name"] or "").lower()))
    if same and (c is None or same != c.id):
        raise ServiceError("A client with this name is already in Ad Accounts.", field="name")
    return out


def _hist(db: Session, user: User, *, client_id: int, entry_id: int | None, action: str,
          before: dict | None = None, after: dict | None = None, reason: str | None = None) -> None:
    db.add(AdEntryHistory(client_id=client_id, entry_id=entry_id, action=action, before_data=before, after_data=after,
                          reason=reason, user_id=user.id, user_name=user.full_name))


def _client_snap(c: AdClient) -> dict:
    return {"name": c.name, "business_name": c.business_name, "phone": c.phone, "city": c.city,
            "business_type": c.business_type, "handled_by_id": c.handled_by_id,
            "opening_balance": str(c.opening_balance or ZERO),
            "default_fee": str(c.default_fee) if c.default_fee is not None else None, "is_active": c.is_active}


def create_client(db: Session, user: User, values: dict, *, ip: str | None) -> AdClient:
    _require(user)
    v = _client_values(db, values, None)
    c = AdClient(created_by_id=user.id, **v)
    db.add(c)
    db.flush()
    _hist(db, user, client_id=c.id, entry_id=None, action="client_added", after=_client_snap(c))
    log_activity(db, actor_id=user.id, action="ads.client_added", entity_type="ad_client", entity_id=c.id,
                 details={"name": c.name}, ip_address=ip)
    db.flush()
    return c


def update_client(db: Session, user: User, client_id: int, values: dict, *, ip: str | None) -> AdClient:
    _require(user)
    c = _client(db, client_id)
    before = _client_snap(c)
    v = _client_values(db, {**_client_snap(c), **values}, c)
    for k, val in v.items():
        setattr(c, k, val)
    db.flush()
    after = _client_snap(c)
    if before != after:
        _hist(db, user, client_id=c.id, entry_id=None, action="client_edited", before=before, after=after)
        log_activity(db, actor_id=user.id, action="ads.client_edited", entity_type="ad_client", entity_id=c.id,
                     details={"name": c.name}, ip_address=ip)
    db.flush()
    return c


# ----------------------------------------------------------------------------- entries

def entry_out(e: AdEntry, running: Decimal | None = None) -> dict:
    return {"id": e.id, "client_id": e.client_id, "kind": e.kind, "kind_label": KINDS[e.kind],
            "entry_date": e.entry_date.isoformat(), "period_to": e.period_to.isoformat() if e.period_to else None,
            "platform": e.platform, "platform_label": PLATFORMS.get(e.platform or "", None),
            "campaign": e.campaign, "amount": str(e.amount), "mode": e.mode, "mode_label": MODES.get(e.mode or ""),
            "reference": e.reference, "description": e.description, "note": e.note,
            "file_name": e.original_filename,
            "file_url": f"/api/ads/entries/{e.id}/file" if e.stored_filename else None,
            "added_by": e.created_by.full_name if e.created_by else None,
            "created_at": e.created_at.isoformat() if e.created_at else None,
            "edited": bool(e.updated_by_id),
            "running_balance": str(running) if running is not None else None,
            "from_campaign": e.mk_campaign_id}  # v2.44


def _entry_snap(e: AdEntry) -> dict:
    return {"kind": e.kind, "entry_date": e.entry_date.isoformat(), "period_to": e.period_to.isoformat() if e.period_to else None,
            "platform": e.platform, "campaign": e.campaign, "amount": str(e.amount), "mode": e.mode,
            "reference": e.reference, "description": e.description, "note": e.note, "file": e.original_filename}


def _parse_date(v, field: str) -> date | None:
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v))
    except ValueError:
        raise ServiceError("Enter a valid date.", field=field) from None


def _entry_values(values: dict) -> dict:
    from app.services.tasks import today

    kind = values.get("kind")
    if kind not in KINDS:
        raise ServiceError("Choose spend, payment or fee.", field="kind")
    d = _parse_date(values.get("entry_date"), "entry_date")
    if d is None:
        raise ServiceError("Enter the date.", field="entry_date")
    if d > today():
        raise ServiceError("The date can't be in the future.", field="entry_date")
    if d < today() - timedelta(days=3 * 366):
        raise ServiceError("That date is too old.", field="entry_date")
    amount = _money(values.get("amount"))
    if amount <= 0:
        raise ServiceError("Enter an amount more than zero.", field="amount")
    if amount >= Decimal("1000000000"):
        raise ServiceError("The amount is too large.", field="amount")
    out = {"kind": kind, "entry_date": d, "amount": amount, "note": _s(values.get("note"), 2000),
           "period_to": None, "platform": None, "campaign": None, "mode": None, "reference": None, "description": None}
    if kind == "spend":
        p = values.get("platform")
        if p not in PLATFORMS:
            raise ServiceError("Choose the platform.", field="platform")
        out["platform"] = p
        out["campaign"] = _s(values.get("campaign"), 200)
        pt = _parse_date(values.get("period_to"), "period_to")
        if pt is not None:
            if pt < d:
                raise ServiceError("The 'to' date must be on or after the 'from' date.", field="period_to")
            if pt > today():
                raise ServiceError("The 'to' date can't be in the future.", field="period_to")
        out["period_to"] = pt
    elif kind == "payment":
        m = values.get("mode")
        if m not in MODES:
            raise ServiceError("Choose how the client paid.", field="mode")
        out["mode"] = m
        out["reference"] = _s(values.get("reference"), 80)
    else:
        out["description"] = _s(values.get("description"), 200) or f"Management fee — {d.strftime('%b %Y')}"
    return out


async def _save_proof(client_id: int, upload) -> tuple[str, str, str]:
    from app.services.attachments import store_validated_upload

    folder = files_dir(client_id)
    original, stored, _size, _sha, ctype = await store_validated_upload(upload, folder)
    if ctype not in PROOF_TYPES:
        (folder / stored).unlink(missing_ok=True)
        raise ServiceError("The proof must be a photo (JPG/PNG) or a PDF.", field="file")
    return original, stored, ctype


async def add_entry(db: Session, user: User, client_id: int, values: dict, upload, *, ip: str | None, checked: bool = False) -> AdEntry:
    if not checked:
        _require(user)
    c = _client(db, client_id)
    v = _entry_values(values)
    e = AdEntry(client_id=c.id, created_by_id=user.id, **v)
    if upload is not None and getattr(upload, "filename", None):
        e.original_filename, e.stored_filename, e.content_type = await _save_proof(c.id, upload)
    db.add(e)
    db.flush()
    e.created_by = user
    _hist(db, user, client_id=c.id, entry_id=e.id, action="added", after=_entry_snap(e))
    log_activity(db, actor_id=user.id, action=f"ads.{e.kind}_added", entity_type="ad_client", entity_id=c.id,
                 details={"client": c.name, "amount": str(e.amount), "date": e.entry_date.isoformat(),
                          "platform": e.platform}, ip_address=ip)
    db.flush()
    return e


def _entry(db: Session, entry_id: int) -> AdEntry:
    e = db.get(AdEntry, entry_id)
    if e is None or e.deleted_at is not None:
        raise NotFoundError("Entry not found.")
    return e


async def edit_entry(db: Session, user: User, entry_id: int, values: dict, upload, *, remove_file: bool = False,
                     ip: str | None, checked: bool = False) -> AdEntry:
    if not checked:
        _require(user)
    e = _entry(db, entry_id)
    before = _entry_snap(e)
    v = _entry_values({**before, **{k: val for k, val in values.items() if val is not None}, "kind": values.get("kind") or e.kind})
    for k, val in v.items():
        setattr(e, k, val)
    if upload is not None and getattr(upload, "filename", None):
        e.original_filename, e.stored_filename, e.content_type = await _save_proof(e.client_id, upload)
    elif remove_file:
        e.original_filename = e.stored_filename = e.content_type = None
    after = _entry_snap(e)
    if before != after:
        e.updated_by_id = user.id
        e.updated_at = utcnow()
        _hist(db, user, client_id=e.client_id, entry_id=e.id, action="edited", before=before, after=after)
        log_activity(db, actor_id=user.id, action="ads.entry_edited", entity_type="ad_client", entity_id=e.client_id,
                     details={"entry": e.id, "from": before.get("amount"), "to": after.get("amount")}, ip_address=ip)
    db.flush()
    return e


def delete_entry(db: Session, user: User, entry_id: int, reason: str | None, *, ip: str | None, checked: bool = False) -> None:
    if not checked:
        _require(user)
    e = _entry(db, entry_id)
    reason = _s(reason, 300)
    if not reason or len(reason) < 3:
        raise ServiceError("Write why this entry is being deleted.", field="reason")
    e.deleted_at = utcnow()
    e.deleted_by_id = user.id
    e.delete_reason = reason
    _hist(db, user, client_id=e.client_id, entry_id=e.id, action="deleted", before=_entry_snap(e), reason=reason)
    log_activity(db, actor_id=user.id, action="ads.entry_deleted", entity_type="ad_client", entity_id=e.client_id,
                 details={"entry": e.id, "kind": e.kind, "amount": str(e.amount), "reason": reason}, ip_address=ip)
    db.flush()


def entry_file(db: Session, user: User, entry_id: int, *, checked: bool = False) -> tuple[Path, AdEntry]:
    if not checked:
        _require(user)
    e = db.get(AdEntry, entry_id)
    if e is None or not e.stored_filename:
        raise NotFoundError("No proof attached.")
    path = files_dir(e.client_id) / e.stored_filename
    if not path.exists():
        raise NotFoundError("The file is missing on the server.")
    return path, e


# ----------------------------------------------------------------------------- passbook

def statement(db: Session, user: User, client_id: int, *, start: date | None = None, end: date | None = None,
              platform: str | None = None, kind: str | None = None,
              checked: bool = False) -> dict:
    """The client's passbook. The running balance always counts every entry before the period too,
    so it matches the real balance; filters by platform/kind only hide rows."""
    if not checked:
        _require(user)
    c = _client(db, client_id)
    rows = db.scalars(select(AdEntry).where(AdEntry.client_id == c.id, AdEntry.deleted_at.is_(None))
                      .order_by(AdEntry.entry_date, AdEntry.id)).all()
    bal = Decimal(c.opening_balance or 0)
    opening = bal
    shown: list[dict] = []
    period = {"spend": ZERO, "payment": ZERO, "fee": ZERO}
    by_platform: dict[str, Decimal] = {}
    for e in rows:
        if start and e.entry_date < start:
            bal += signed(e)
            opening = bal
            continue
        if end and e.entry_date > end:
            continue
        bal += signed(e)
        if (platform and e.platform != platform) or (kind and e.kind != kind):
            continue
        period[e.kind] += e.amount
        if e.kind == "spend":
            by_platform[e.platform or "other"] = by_platform.get(e.platform or "other", ZERO) + e.amount
        shown.append(entry_out(e, bal))
    tot = _totals(db, [c.id]).get(c.id)
    out = client_out(c, tot)
    history = db.scalars(select(AdEntryHistory).where(AdEntryHistory.client_id == c.id)
                         .order_by(AdEntryHistory.created_at.desc()).limit(200)).all()
    return {"client": out, "entries": list(reversed(shown)),
            "period": {"start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
                       "opening": str(opening), "closing": str(bal),
                       "spend": str(period["spend"]), "paid": str(period["payment"]), "fee": str(period["fee"]),
                       "by_platform": [{"platform": p, "label": PLATFORMS[p], "amount": str(a)}
                                       for p, a in sorted(by_platform.items(), key=lambda x: -x[1])]},
            "history": [{"id": h.id, "entry_id": h.entry_id, "action": h.action, "before": h.before_data,
                         "after": h.after_data, "reason": h.reason, "user_name": h.user_name,
                         "created_at": h.created_at.isoformat()} for h in history]}


def summary(db: Session, user: User, *, start: date | None = None, end: date | None = None) -> dict:
    _require(user)
    q = (select(AdEntry.kind, AdEntry.platform, func.sum(AdEntry.amount)).where(AdEntry.deleted_at.is_(None))
         .group_by(AdEntry.kind, AdEntry.platform))
    if start:
        q = q.where(AdEntry.entry_date >= start)
    if end:
        q = q.where(AdEntry.entry_date <= end)
    spend = paid = fee = ZERO
    by_platform: dict[str, Decimal] = {}
    for k, p, total in db.execute(q).all():
        t = Decimal(total or 0)
        if k == "spend":
            spend += t
            by_platform[p or "other"] = by_platform.get(p or "other", ZERO) + t
        elif k == "payment":
            paid += t
        else:
            fee += t
    # Balances are always "as of now" (all entries), whatever the period.
    clients = db.scalars(select(AdClient).where(AdClient.is_active.is_(True))).all()
    tot = _totals(db, [c.id for c in clients]) if clients else {}
    owed = advance = ZERO
    n_owe = n_adv = 0
    for c in clients:
        t = tot.get(c.id) or {"spend": ZERO, "payment": ZERO, "fee": ZERO}
        b = Decimal(c.opening_balance or 0) + t["payment"] - t["spend"] - t["fee"]
        if b < 0:
            owed += -b
            n_owe += 1
        elif b > 0:
            advance += b
            n_adv += 1
    return {"spend": str(spend), "paid": str(paid), "fee": str(fee),
            "by_platform": [{"platform": p, "label": PLATFORMS[p], "amount": str(a)}
                            for p, a in sorted(by_platform.items(), key=lambda x: -x[1])],
            "clients_owe_total": str(owed), "clients_owe_count": n_owe,
            "advance_total": str(advance), "advance_count": n_adv, "clients": len(clients)}


def options(db: Session, user: User) -> dict:
    _require(user)
    people = db.scalars(select(User).where(User.is_active.is_(True)).order_by(func.lower(User.full_name))).all()
    return {"kinds": KINDS, "platforms": PLATFORMS, "modes": MODES,
            "people": [{"id": u.id, "full_name": u.full_name} for u in people]}


# ----------------------------------------------------------------------------- PDF statement

def statement_pdf(db: Session, user: User, client_id: int, *, start: date | None = None, end: date | None = None,
                  checked: bool = False) -> tuple[bytes, str]:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from app.models import BillingProfile
    from app.services.estimates import _fonts, _rs
    from app.services.order_pdf import PRINT_INK, PRINT_LINES, PRINT_MUTED

    data = statement(db, user, client_id, start=start, end=end, checked=checked)
    c, period = data["client"], data["period"]
    entries = list(reversed(data["entries"]))  # oldest first on paper
    font, bold = _fonts()
    rupee = "₹" if font.startswith("CT-") else "Rs. "
    prof = db.get(BillingProfile, "yce_network")
    seller = (prof.trade_name or prof.legal_name) if prof else "YCE Network"
    ink, muted = colors.HexColor(PRINT_INK), colors.HexColor(PRINT_MUTED)
    line, brand = colors.HexColor(PRINT_LINES), colors.HexColor("#1e3a8a")

    def st(size=9, b=False, color=ink, align=0):
        return ParagraphStyle("s", fontName=bold if b else font, fontSize=size, leading=size * 1.35, textColor=color,
                              alignment=align)

    def para(txt, **kw):
        return Paragraph(escape(str(txt or "")).replace("\n", "<br/>"), st(**kw))

    def bal_text(v: str) -> str:
        d = Decimal(v)
        if d > 0:
            return f"{_rs(d, rupee)} advance"
        if d < 0:
            return f"{_rs(-d, rupee)} due"
        return f"{rupee}0.00"

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm,
                            bottomMargin=14 * mm, title=f"Ad account statement — {c['name']}", author=seller)
    W = A4[0] - 28 * mm
    story = []
    lines = [para(seller, size=15, b=True, color=brand)]
    if prof:
        lines.append(para(prof.address, size=8.5))
        contact = " · ".join(x for x in (f"Ph: {prof.phone}" if prof.phone else None, prof.email) if x)
        if contact:
            lines.append(para(contact, size=8.5))
    # No logo: the only logo on file is Yes Print's, and this statement is from YCE Network.
    head = Table([[lines, para("AD ACCOUNT\nSTATEMENT", size=13, b=True, color=brand, align=TA_RIGHT)]],
                 colWidths=[W - 50 * mm, 50 * mm])
    head.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("LINEBELOW", (0, 0), (-1, 0), 1.2, brand), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [head, Spacer(1, 4 * mm)]

    who = [para("Client", size=8, color=muted), para(c["name"], size=10.5, b=True)]
    for x in (c["business_name"], c["city"], f"Ph: {c['phone']}" if c["phone"] else None):
        if x:
            who.append(para(x, size=9))
    fmt = lambda s: date.fromisoformat(s).strftime("%d %b %Y")  # noqa: E731
    span = (f"{fmt(period['start']) if period['start'] else 'Start'} to "
            f"{fmt(period['end']) if period['end'] else date.today().strftime('%d %b %Y')}")
    info = Table([[para(k, size=8.5, color=muted), para(v, size=9, b=b)] for k, v, b in (
        ("Period", span, False), ("Opening balance", bal_text(period["opening"]), False),
        ("Closing balance", bal_text(period["closing"]), True))], colWidths=[28 * mm, 52 * mm])
    info.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 1),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    box = Table([[who, info]], colWidths=[W - 84 * mm, 84 * mm])
    box.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.6, line),
                             ("LINEAFTER", (0, 0), (0, 0), 0.6, line), ("LEFTPADDING", (0, 0), (-1, -1), 6),
                             ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story += [box, Spacer(1, 4 * mm)]

    hdr = ("Date", "Details", "Spend / fee", "Received", "Balance")
    rows = [[para(h, size=8.5, b=True, color=colors.white, align=TA_RIGHT if i >= 2 else 0) for i, h in enumerate(hdr)]]
    first = period["start"] and fmt(period["start"])
    rows.append([para(first or "", size=8.5), para("Opening balance", size=9, b=True), "", "",
                 para(bal_text(period["opening"]), size=8.5, align=TA_RIGHT)])
    for e in entries:
        d = fmt(e["entry_date"]) + (f"\nto {fmt(e['period_to'])}" if e["period_to"] else "")
        if e["kind"] == "spend":
            det = [para(f"Ad spend — {e['platform_label']}", size=9, b=True)]
            if e["campaign"]:
                det.append(para(e["campaign"], size=8, color=muted))
        elif e["kind"] == "payment":
            det = [para("Payment received", size=9, b=True),
                   para(" · ".join(x for x in (e["mode_label"], e["reference"]) if x), size=8, color=muted)]
        else:
            det = [para(e["description"] or "Our fee", size=9, b=True)]
        out = _rs(e["amount"], rupee) if e["kind"] != "payment" else ""
        inn = _rs(e["amount"], rupee) if e["kind"] == "payment" else ""
        rows.append([para(d, size=8.5), det, para(out, size=9, align=TA_RIGHT), para(inn, size=9, align=TA_RIGHT),
                     para(bal_text(e["running_balance"]), size=8.5, align=TA_RIGHT)])
    if not entries:
        rows.append([para(""), para("No entries in this period.", size=9, color=muted), "", "", ""])
    t = Table(rows, colWidths=[24 * mm, W - 24 * mm - 28 * mm - 28 * mm - 34 * mm, 28 * mm, 28 * mm, 34 * mm], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), brand), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("LINEBELOW", (0, 1), (-1, -1), 0.4, line), ("BOX", (0, 0), (-1, -1), 0.6, line),
                           ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))
    story.append(t)

    tots = [("Ad spend in this period", _rs(period["spend"], rupee)), ("Our fee in this period", _rs(period["fee"], rupee)),
            ("Received in this period", _rs(period["paid"], rupee))]
    tt = Table([[para(k, size=9, align=TA_RIGHT), para(v, size=9, align=TA_RIGHT)] for k, v in tots]
               + [[para("Closing balance", size=11, b=True, align=TA_RIGHT),
                   para(bal_text(period["closing"]), size=11, b=True, align=TA_RIGHT)]],
               colWidths=[W - 50 * mm, 50 * mm])
    tt.setStyle(TableStyle([("LINEABOVE", (0, -1), (-1, -1), 0.8, ink), ("TOPPADDING", (0, 0), (-1, -1), 2),
                            ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    story += [Spacer(1, 3 * mm), tt, Spacer(1, 4 * mm)]
    closing = Decimal(period["closing"])
    if closing < 0 and prof and (prof.upi_id or prof.account_no):
        pay = [f"Amount due: {_rs(-closing, rupee)}. Please pay to:"]
        if prof.account_no:
            pay.append(f"{prof.account_name or seller} · A/c {prof.account_no} · IFSC {prof.ifsc or ''} · {prof.bank_name or ''}")
        if prof.upi_id:
            pay.append(f"UPI: {prof.upi_id}")
        story.append(para("\n".join(pay), size=9))
    story += [Spacer(1, 4 * mm), para("Advance = money you have with us for ads. Due = amount to be paid to us.",
                                      size=7.5, color=muted, align=1)]
    doc.build(story)
    safe = "".join(ch for ch in c["name"] if ch.isalnum() or ch in " -_").strip().replace(" ", "-") or "client"
    return buf.getvalue(), f"Ad-statement-{safe}.pdf"
