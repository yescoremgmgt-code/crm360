"""v2.44: each marketing client's funds account — the old Ad Accounts ledger, merged into Marketing (Boss, 3 Dec 2026).

- Everyone handling the client sees the funds and can record a payment received or our fee.
- Ad spend is deducted automatically from each campaign's "funds consumed" (one ledger entry per campaign, kept in step
  when the campaign changes or is deleted). Old Ad Accounts spend entries stay and can still be edited.
- Balance = opening balance + payments − ad spend − fees. Minus means we are spending our own money.
- Alert: when the balance drops below the client's "warn below" amount (default ₹0), the Boss and the Ads person
  (or everyone handling the client if there is no Ads person) are notified — once per drop.
- Only the Boss changes the opening balance.
"""
from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AdClient, AdEntry, MkCampaign, MkClient, User
from app.models.enums import UserRole
from app.services import ad_accounts as ads
from app.services import marketing as mk
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

ZERO = Decimal("0")


def account(db: Session, c: MkClient, *, create: bool = True) -> AdClient | None:
    a = db.scalars(select(AdClient).where(AdClient.mk_client_id == c.id)).first()
    if a is not None or not create:
        return a
    name, n = c.name, 2
    while db.scalar(select(AdClient.id).where(AdClient.name.ilike(name), AdClient.business_name.is_(None))):
        name, n = f"{c.name[:150]} #{n}", n + 1
    a = AdClient(name=name, phone=c.phone, city=c.city, mk_client_id=c.id, opening_balance=ZERO, is_active=True,
                 alert_below=ZERO, alert_sent=False, created_by_id=c.created_by_id)
    db.add(a)
    db.flush()
    return a


def sync_details(db: Session, c: MkClient) -> None:
    """Keep the funds account's name / phone / city in step with the marketing client."""
    a = account(db, c, create=False)
    if a is not None:
        a.name, a.phone, a.city, a.is_active = c.name[:160], c.phone, c.city, c.is_active


def balance_of(db: Session, a: AdClient) -> Decimal:
    t = ads._totals(db, [a.id]).get(a.id) or {"spend": ZERO, "payment": ZERO, "fee": ZERO}
    return Decimal(a.opening_balance or 0) + t["payment"] - t["spend"] - t["fee"]


def balances(db: Session, client_ids: list[int]) -> dict[int, dict]:
    """Marketing client id -> {balance, alert_below, low} for the list page."""
    if not client_ids:
        return {}
    accts = list(db.scalars(select(AdClient).where(AdClient.mk_client_id.in_(client_ids))))
    tot = ads._totals(db, [a.id for a in accts]) if accts else {}
    out = {}
    for a in accts:
        t = tot.get(a.id) or {"spend": ZERO, "payment": ZERO, "fee": ZERO}
        b = Decimal(a.opening_balance or 0) + t["payment"] - t["spend"] - t["fee"]
        out[a.mk_client_id] = {"balance": b, "alert_below": a.alert_below, "low": b < Decimal(a.alert_below or 0),
                               "to_collect": ads.to_collect(a, t)}  # v2.102
    return out


def check_alert(db: Session, c: MkClient, a: AdClient, actor: User) -> None:
    from app.services.notifications import notify

    bal, limit = balance_of(db, a), Decimal(a.alert_below or 0)
    if bal >= limit:
        a.alert_sent = False
        return
    if a.alert_sent:
        return
    a.alert_sent = True
    bosses = set(db.scalars(select(User.id).where(User.role == UserRole.ADMIN.value, User.is_active.is_(True))))
    ads_person = {h.user_id for h in c.handlers if h.area == "ads"}
    people = bosses | (ads_person or {h.user_id for h in c.handlers})
    what = f"₹{-bal:,.2f} in minus" if bal < 0 else f"only ₹{bal:,.2f} left"
    for uid in people:
        notify(db, [uid], type="marketing.funds_low", urgent=bal < 0,
               title=f"Ad funds low: {c.name}",
               body=f"{c.name} has {what} (warn below ₹{limit:,.2f}). Ask for a top-up or pause the ads.",
               link=f"/{'admin' if uid in bosses else 'employee'}/marketing/{c.id}?tab=funds", tag=f"mkfunds:{c.id}")


# ----------------------------------------------------------------------------- campaign spend (automatic)

def _spend_date(k: MkCampaign) -> date:
    from app.services.tasks import today

    t = today()
    last = date(k.month.year, k.month.month, calendar.monthrange(k.month.year, k.month.month)[1])
    d = min(k.end_date or last, last, t)
    return max(d, k.start_date or k.month) if (k.start_date or k.month) <= t else t


def sync_campaign(db: Session, user: User, c: MkClient, k: MkCampaign) -> None:
    """Make the ledger's ad-spend entry for this campaign match its funds consumed."""
    a = account(db, c)
    e = db.scalars(select(AdEntry).where(AdEntry.mk_campaign_id == k.id, AdEntry.deleted_at.is_(None))).first()
    spent = Decimal(k.spent or 0)
    if spent <= 0:
        if e is not None:
            ads._hist(db, user, client_id=a.id, entry_id=e.id, action="deleted", before=ads._entry_snap(e),
                      reason="Campaign funds consumed set to 0")
            e.deleted_at, e.deleted_by_id, e.delete_reason = ads.utcnow(), user.id, "Campaign funds consumed set to 0"
        check_alert(db, c, a, user)
        return
    vals = {"entry_date": _spend_date(k), "platform": k.platform, "campaign": f"{k.name}"[:200], "amount": spent,
            "period_to": None, "note": "Funds consumed on campaign (automatic)"}
    if e is None:
        e = AdEntry(client_id=a.id, kind="spend", created_by_id=user.id, mk_campaign_id=k.id, **vals)
        db.add(e)
        db.flush()
        ads._hist(db, user, client_id=a.id, entry_id=e.id, action="added", after=ads._entry_snap(e))
    else:
        before = ads._entry_snap(e)
        for f, v in vals.items():
            setattr(e, f, v)
        after = ads._entry_snap(e)
        if before != after:
            e.updated_by_id, e.updated_at = user.id, ads.utcnow()
            ads._hist(db, user, client_id=a.id, entry_id=e.id, action="edited", before=before, after=after)
    db.flush()
    check_alert(db, c, a, user)


def campaign_deleted(db: Session, user: User, c: MkClient, campaign_id: int) -> None:
    a = account(db, c, create=False)
    e = db.scalars(select(AdEntry).where(AdEntry.mk_campaign_id == campaign_id, AdEntry.deleted_at.is_(None))).first()
    if a is None or e is None:
        return
    ads._hist(db, user, client_id=a.id, entry_id=e.id, action="deleted", before=ads._entry_snap(e), reason="Campaign deleted")
    e.deleted_at, e.deleted_by_id, e.delete_reason = ads.utcnow(), user.id, "Campaign deleted"
    db.flush()
    check_alert(db, c, a, user)


# ----------------------------------------------------------------------------- funds page

def _ctx(db: Session, user: User, client_id: int) -> tuple[MkClient, AdClient]:
    mk._require(user)
    c = mk._client(db, user, client_id)  # everyone handling the client (and the Boss)
    return c, account(db, c)


def funds(db: Session, user: User, client_id: int, *, start: date | None = None, end: date | None = None) -> dict:
    c, a = _ctx(db, user, client_id)
    data = ads.statement(db, user, a.id, start=start, end=end, checked=True)
    for e in data["entries"]:
        if e["file_url"]:
            e["file_url"] = f"/api/marketing/clients/{c.id}/funds/entries/{e['id']}/file"
        e["can_edit"] = not e["from_campaign"]
    bal = Decimal(data["client"]["balance"])
    data["settings"] = {"opening_balance": str(a.opening_balance or ZERO), "alert_below": str(a.alert_below or ZERO),
                        "default_fee": str(a.default_fee) if a.default_fee is not None else None}
    data["low"] = bal < Decimal(a.alert_below or 0)
    data["is_boss"] = mk.is_boss(user)
    data["options"] = {"modes": ads.MODES, "platforms": ads.PLATFORMS}
    return data


def _own_entry(db: Session, a: AdClient, entry_id: int) -> AdEntry:
    e = db.get(AdEntry, entry_id)
    if e is None or e.client_id != a.id or e.deleted_at is not None:
        raise NotFoundError("Entry not found.")
    return e


async def add_entry(db: Session, user: User, client_id: int, values: dict, upload, *, ip: str | None) -> AdEntry:
    c, a = _ctx(db, user, client_id)
    if values.get("kind") == "spend":
        raise ServiceError("Ad spend comes from the campaigns automatically — record it on the campaign.", field="kind")
    e = await ads.add_entry(db, user, a.id, values, upload, ip=ip, checked=True)
    check_alert(db, c, a, user)
    return e


async def edit_entry(db: Session, user: User, client_id: int, entry_id: int, values: dict, upload, *,
                     remove_file: bool, ip: str | None) -> AdEntry:
    c, a = _ctx(db, user, client_id)
    e = _own_entry(db, a, entry_id)
    if e.mk_campaign_id:
        raise ServiceError("This spend comes from a campaign — change it on the campaign.")
    if values.get("kind") == "spend" and e.kind != "spend":
        raise ServiceError("Ad spend comes from the campaigns automatically.", field="kind")
    e = await ads.edit_entry(db, user, e.id, values, upload, remove_file=remove_file, ip=ip, checked=True)
    check_alert(db, c, a, user)
    return e


def delete_entry(db: Session, user: User, client_id: int, entry_id: int, reason: str | None, *, ip: str | None) -> None:
    c, a = _ctx(db, user, client_id)
    e = _own_entry(db, a, entry_id)
    if e.mk_campaign_id:
        raise ServiceError("This spend comes from a campaign — change or delete the campaign instead.")
    ads.delete_entry(db, user, e.id, reason, ip=ip, checked=True)
    check_alert(db, c, a, user)


def entry_file(db: Session, user: User, client_id: int, entry_id: int):
    _c, a = _ctx(db, user, client_id)
    e = db.get(AdEntry, entry_id)
    if e is None or e.client_id != a.id:
        raise NotFoundError("No proof attached.")
    return ads.entry_file(db, user, entry_id, checked=True)


def save_settings(db: Session, user: User, client_id: int, v: dict, *, ip: str | None) -> dict:
    c, a = _ctx(db, user, client_id)
    if v.get("opening_balance") not in (None, ""):
        ob = ads._money(v["opening_balance"])
        if ob != Decimal(a.opening_balance or 0):
            if not mk.is_boss(user):
                raise ForbiddenError("Only the Boss changes the opening balance.")
            if abs(ob) >= Decimal("1000000000"):
                raise ServiceError("The opening balance is too large.", field="opening_balance")
            ads._hist(db, user, client_id=a.id, entry_id=None, action="client_edited",
                      before={"opening_balance": str(a.opening_balance)}, after={"opening_balance": str(ob)})
            a.opening_balance = ob
    if v.get("alert_below") not in (None, ""):
        a.alert_below = ads._money(v["alert_below"])
        a.alert_sent = False  # re-check against the new amount
    if "default_fee" in v:
        fee = v.get("default_fee")
        a.default_fee = ads._money(fee) if fee not in (None, "") else None
        if a.default_fee is not None and a.default_fee < 0:
            raise ServiceError("The fee can't be negative.", field="default_fee")
    db.flush()
    check_alert(db, c, a, user)
    return {"ok": True}


def statement_pdf(db: Session, user: User, client_id: int, *, start: date | None, end: date | None):
    _c, a = _ctx(db, user, client_id)
    return ads.statement_pdf(db, user, a.id, start=start, end=end, checked=True)


def month_summary(db: Session, user: User, client_id: int, month: date) -> dict | None:
    """For the monthly report: opening, received, spend, fee and closing for the month."""
    c = mk._client(db, user, client_id)
    a = account(db, c, create=False)
    if a is None:
        return None
    last = date(month.year, month.month, calendar.monthrange(month.year, month.month)[1])
    p = ads.statement(db, user, a.id, start=month, end=last, checked=True)["period"]
    if not any(Decimal(p[k]) for k in ("opening", "paid", "spend", "fee", "closing")):
        return None
    return {k: Decimal(p[k]) for k in ("opening", "paid", "spend", "fee", "closing")}
