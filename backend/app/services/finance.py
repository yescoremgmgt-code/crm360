"""v2.38: the Boss's private Expenses section (agreed with the Boss, 2 Dec 2026).

Strictly the Boss alone. Money accounts (starts with Cash), his own categories, income and expenses, transfers between
accounts, and optional ledgers for parties / persons. No GST for now.

Party balance is "what you owe them": + you owe them, - they owe you.
    bill    (they gave you a bill)          +amount
    income  linked to them (they paid you)  +amount
    expense linked to them (you paid them)  -amount
    charge  (they owe you, e.g. an advance)  -amount
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import FinAccount, FinCategory, FinEntry, FinParty, User
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

KINDS = {"expense": "Expense", "income": "Income", "transfer": "Transfer", "bill": "Bill (you owe them)",
         "charge": "They owe you"}
ACCOUNT_KINDS = {"cash": "Cash", "bank": "Bank", "other": "Other"}
MAX = Decimal("1000000000")


def require_boss(user: User) -> None:
    if user.role != UserRole.ADMIN.value:
        raise ForbiddenError("Expenses are for the Boss only.")


def files_dir() -> Path:
    d = Path(get_settings().storage_dir) / "expenses"
    d.mkdir(parents=True, exist_ok=True)
    return d


def money(v, *, field: str = "amount", allow_zero: bool = False, allow_negative: bool = False) -> Decimal:
    try:
        q = Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        raise ServiceError("Write the amount as a number.", field=field) from None
    if not q.is_finite() or abs(q) >= MAX:
        raise ServiceError("That amount isn't valid.", field=field)
    q = q.quantize(Decimal("0.01"))
    if (q == 0 and not allow_zero) or (q < 0 and not allow_negative):
        raise ServiceError("The amount must be more than 0.", field=field)
    return q


def _name(v, field: str, n: int) -> str:
    s = " ".join(str(v or "").split())[:n]
    if len(s) < 2:
        raise ServiceError("Write a name.", field=field)
    return s


def _today() -> date:
    from app.services.order_production import base_today

    return base_today()


# ----------------------------------------------------------------------------- balances

def account_balances(db: Session) -> dict[int, Decimal]:
    out: dict[int, Decimal] = {a.id: Decimal(a.opening_balance or 0) for a in db.scalars(select(FinAccount))}
    for kind, acc, to, amt in db.execute(select(FinEntry.kind, FinEntry.account_id, FinEntry.to_account_id,
                                                func.sum(FinEntry.amount))
                                         .where(FinEntry.kind.in_(("expense", "income", "transfer")))
                                         .group_by(FinEntry.kind, FinEntry.account_id, FinEntry.to_account_id)):
        amt = Decimal(amt or 0)
        if kind == "income":
            out[acc] = out.get(acc, Decimal(0)) + amt
        elif kind == "expense":
            out[acc] = out.get(acc, Decimal(0)) - amt
        else:
            out[acc] = out.get(acc, Decimal(0)) - amt
            out[to] = out.get(to, Decimal(0)) + amt
    return out


def _party_sign():
    return case((FinEntry.kind.in_(("bill", "income")), FinEntry.amount), else_=-FinEntry.amount)


def party_balances(db: Session) -> dict[int, Decimal]:
    out: dict[int, Decimal] = {p.id: Decimal(p.opening_balance or 0) for p in db.scalars(select(FinParty))}
    for pid, amt in db.execute(select(FinEntry.party_id, func.sum(_party_sign()))
                               .where(FinEntry.party_id.is_not(None), FinEntry.kind != "transfer")
                               .group_by(FinEntry.party_id)):
        out[pid] = out.get(pid, Decimal(0)) + Decimal(amt or 0)
    return out


# ----------------------------------------------------------------------------- setup lists

def account_out(a: FinAccount, bal: Decimal | None = None) -> dict:
    return {"id": a.id, "name": a.name, "kind": a.kind, "kind_label": ACCOUNT_KINDS.get(a.kind, a.kind),
            "opening_balance": a.opening_balance, "note": a.note, "is_active": a.is_active,
            "balance": bal if bal is not None else a.opening_balance}


def party_out(p: FinParty, bal: Decimal | None = None) -> dict:
    return {"id": p.id, "name": p.name, "phone": p.phone, "note": p.note, "opening_balance": p.opening_balance,
            "is_active": p.is_active, "balance": bal if bal is not None else p.opening_balance}


def category_out(c: FinCategory) -> dict:
    return {"id": c.id, "name": c.name, "kind": c.kind, "is_active": c.is_active}


def setup(db: Session, user: User) -> dict:
    require_boss(user)
    ab, pb = account_balances(db), party_balances(db)
    return {
        "accounts": [account_out(a, ab.get(a.id)) for a in db.scalars(select(FinAccount).order_by(FinAccount.id))],
        "categories": [category_out(c) for c in db.scalars(select(FinCategory).order_by(func.lower(FinCategory.name)))],
        "parties": [party_out(p, pb.get(p.id)) for p in db.scalars(select(FinParty).order_by(func.lower(FinParty.name)))],
        "kinds": KINDS, "account_kinds": ACCOUNT_KINDS,
    }


def _unique(db: Session, model, name: str, exclude: int | None, what: str) -> None:
    q = select(model).where(func.lower(model.name) == name.lower())
    if exclude:
        q = q.where(model.id != exclude)
    if db.scalars(q).first():
        raise ServiceError(f"There is already {what} called \"{name}\".", field="name")


def save_account(db: Session, user: User, account_id: int | None, v: dict, *, ip: str | None) -> FinAccount:
    require_boss(user)
    a = db.get(FinAccount, account_id) if account_id else FinAccount()
    if account_id and a is None:
        raise NotFoundError("Account not found.")
    if v.get("name") is not None or not account_id:
        name = _name(v.get("name"), "name", 80)
        _unique(db, FinAccount, name, account_id, "an account")
        a.name = name
    if v.get("kind") is not None:
        if v["kind"] not in ACCOUNT_KINDS:
            raise ServiceError("Choose cash, bank or other.", field="kind")
        a.kind = v["kind"]
    elif not account_id:
        a.kind = "bank"
    if v.get("opening_balance") is not None:
        a.opening_balance = money(v["opening_balance"], field="opening_balance", allow_zero=True, allow_negative=True)
    if "note" in v:
        a.note = (v.get("note") or "").strip()[:300] or None
    if v.get("is_active") is not None:
        a.is_active = bool(v["is_active"])
    if not account_id:
        db.add(a)
    db.flush()
    log_activity(db, actor_id=user.id, action="finance.account_saved", entity_type="fin_account", entity_id=a.id,
                 details={"name": a.name}, ip_address=ip)
    return a


def save_category(db: Session, user: User, cat_id: int | None, v: dict, *, ip: str | None) -> FinCategory:
    require_boss(user)
    c = db.get(FinCategory, cat_id) if cat_id else FinCategory()
    if cat_id and c is None:
        raise NotFoundError("Category not found.")
    if v.get("name") is not None or not cat_id:
        name = _name(v.get("name"), "name", 80)
        _unique(db, FinCategory, name, cat_id, "a category")
        c.name = name
    if v.get("kind") is not None:
        if v["kind"] not in ("expense", "income", "both"):
            raise ServiceError("Choose expense, income or both.", field="kind")
        c.kind = v["kind"]
    elif not cat_id:
        c.kind = "expense"
    if v.get("is_active") is not None:
        c.is_active = bool(v["is_active"])
    if not cat_id:
        db.add(c)
    db.flush()
    return c


def save_party(db: Session, user: User, party_id: int | None, v: dict, *, ip: str | None) -> FinParty:
    require_boss(user)
    p = db.get(FinParty, party_id) if party_id else FinParty()
    if party_id and p is None:
        raise NotFoundError("Party not found.")
    if v.get("name") is not None or not party_id:
        name = _name(v.get("name"), "name", 120)
        _unique(db, FinParty, name, party_id, "a party")
        p.name = name
    if "phone" in v:
        p.phone = (v.get("phone") or "").strip()[:20] or None
    if "note" in v:
        p.note = (v.get("note") or "").strip()[:300] or None
    if v.get("opening_balance") is not None:
        p.opening_balance = money(v["opening_balance"], field="opening_balance", allow_zero=True, allow_negative=True)
    if v.get("is_active") is not None:
        p.is_active = bool(v["is_active"])
    if not party_id:
        db.add(p)
    db.flush()
    log_activity(db, actor_id=user.id, action="finance.party_saved", entity_type="fin_party", entity_id=p.id,
                 details={"name": p.name}, ip_address=ip)
    return p


# ----------------------------------------------------------------------------- entries

def entry_out(e: FinEntry) -> dict:
    return {
        "id": e.id, "kind": e.kind, "kind_label": KINDS[e.kind], "entry_date": e.entry_date, "amount": e.amount,
        "account": {"id": e.account.id, "name": e.account.name} if e.account else None,
        "to_account": {"id": e.to_account.id, "name": e.to_account.name} if e.to_account else None,
        "category": {"id": e.category.id, "name": e.category.name} if e.category else None,
        "party": {"id": e.party.id, "name": e.party.name} if e.party else None,
        "note": e.note, "file_name": e.file_name, "file_type": e.file_type,
        "file_url": f"/api/expenses/entries/{e.id}/file" if e.file_stored else None,
    }


def _clean_entry(db: Session, v: dict, old: FinEntry | None) -> dict:
    kind = v.get("kind") or (old.kind if old else None)
    if kind not in KINDS:
        raise ServiceError("Choose what this is: expense, income, transfer, bill or they-owe-you.", field="kind")
    d = v.get("entry_date") or (old.entry_date if old else None) or _today()
    if isinstance(d, str):
        d = date.fromisoformat(d)
    if d > _today():
        raise ServiceError("The date can't be in the future.", field="entry_date")
    amount = money(v["amount"]) if v.get("amount") is not None else (old.amount if old else money(None))

    def get(model, key, label, *, need=False):
        raw = v.get(key) if key in v else (getattr(old, key) if old else None)
        if raw in (None, "", 0):
            if need:
                raise ServiceError(f"Choose the {label}.", field=key)
            return None
        obj = db.get(model, int(raw))
        if obj is None:
            raise ServiceError(f"Choose the {label} from the list.", field=key)
        return obj.id

    out = {"kind": kind, "entry_date": d, "amount": amount,
           "note": ((v.get("note") if "note" in v else (old.note if old else "")) or "").strip()[:500] or None}
    if kind in ("expense", "income"):
        out["account_id"] = get(FinAccount, "account_id", "account", need=True)
        out["to_account_id"] = None
        out["category_id"] = get(FinCategory, "category_id", "category")
        out["party_id"] = get(FinParty, "party_id", "party / person")
    elif kind == "transfer":
        out["account_id"] = get(FinAccount, "account_id", "account the money goes out of", need=True)
        out["to_account_id"] = get(FinAccount, "to_account_id", "account the money goes into", need=True)
        if out["account_id"] == out["to_account_id"]:
            raise ServiceError("Choose two different accounts.", field="to_account_id")
        out["category_id"] = out["party_id"] = None
    else:  # bill / charge: only the party ledger
        out["party_id"] = get(FinParty, "party_id", "party / person", need=True)
        out["account_id"] = out["to_account_id"] = None
        out["category_id"] = get(FinCategory, "category_id", "category")
    return out


async def add_entry(db: Session, user: User, v: dict, upload, *, ip: str | None) -> FinEntry:
    require_boss(user)
    vals = _clean_entry(db, v, None)
    e = FinEntry(created_by_id=user.id, **vals)
    if upload is not None and getattr(upload, "filename", None):
        await _attach(e, upload)
    db.add(e)
    db.flush()
    log_activity(db, actor_id=user.id, action="finance.entry_added", entity_type="fin_entry", entity_id=e.id,
                 details={"kind": e.kind, "amount": str(e.amount), "date": e.entry_date.isoformat()}, ip_address=ip)
    return e


async def _attach(e: FinEntry, upload) -> None:
    from app.services.attachments import store_validated_upload

    original, stored, _size, _sha, ctype = await store_validated_upload(upload, files_dir())
    if e.file_stored:
        (files_dir() / e.file_stored).unlink(missing_ok=True)
    e.file_name, e.file_stored, e.file_type = original, stored, ctype


async def edit_entry(db: Session, user: User, entry_id: int, v: dict, upload, *, ip: str | None) -> FinEntry:
    require_boss(user)
    e = db.get(FinEntry, entry_id)
    if e is None:
        raise NotFoundError("Entry not found.")
    before = entry_out(e)
    for k, val in _clean_entry(db, v, e).items():
        setattr(e, k, val)
    if upload is not None and getattr(upload, "filename", None):
        await _attach(e, upload)
    db.flush()
    db.refresh(e)
    log_activity(db, actor_id=user.id, action="finance.entry_edited", entity_type="fin_entry", entity_id=e.id,
                 details={"before": {"kind": before["kind"], "amount": str(before["amount"]),
                                     "date": before["entry_date"].isoformat()},
                          "after": {"kind": e.kind, "amount": str(e.amount), "date": e.entry_date.isoformat()}},
                 ip_address=ip)
    return e


def delete_entry(db: Session, user: User, entry_id: int, *, ip: str | None) -> None:
    require_boss(user)
    e = db.get(FinEntry, entry_id)
    if e is None:
        raise NotFoundError("Entry not found.")
    log_activity(db, actor_id=user.id, action="finance.entry_deleted", entity_type="fin_entry", entity_id=e.id,
                 details={"kind": e.kind, "amount": str(e.amount), "date": e.entry_date.isoformat(), "note": e.note},
                 ip_address=ip)
    if e.file_stored:
        (files_dir() / e.file_stored).unlink(missing_ok=True)
    db.delete(e)
    db.flush()


def entry_file(db: Session, user: User, entry_id: int) -> tuple[Path, FinEntry]:
    require_boss(user)
    e = db.get(FinEntry, entry_id)
    if e is None or not e.file_stored:
        raise NotFoundError("No file on this entry.")
    path = files_dir() / e.file_stored
    if not path.is_file():
        raise NotFoundError("The file is missing on the server.")
    return path, e


def _filtered(f: dict):
    stmt = select(FinEntry).options(selectinload(FinEntry.account), selectinload(FinEntry.to_account),
                                    selectinload(FinEntry.category), selectinload(FinEntry.party))
    if f.get("start"):
        stmt = stmt.where(FinEntry.entry_date >= f["start"])
    if f.get("end"):
        stmt = stmt.where(FinEntry.entry_date <= f["end"])
    if f.get("kind"):
        stmt = stmt.where(FinEntry.kind == f["kind"])
    if f.get("account_id"):
        stmt = stmt.where(or_(FinEntry.account_id == f["account_id"], FinEntry.to_account_id == f["account_id"]))
    if f.get("category_id"):
        stmt = stmt.where(FinEntry.category_id == f["category_id"])
    if f.get("party_id"):
        stmt = stmt.where(FinEntry.party_id == f["party_id"])
    if f.get("q"):
        stmt = stmt.where(func.lower(func.coalesce(FinEntry.note, "")).like(f"%{f['q'].strip().lower()[:60]}%"))
    return stmt


def entries(db: Session, user: User, f: dict) -> dict:
    require_boss(user)
    rows = list(db.scalars(_filtered(f).order_by(FinEntry.entry_date.desc(), FinEntry.id.desc()).limit(2000)))
    tot = {"expense": Decimal(0), "income": Decimal(0), "transfer": Decimal(0), "bill": Decimal(0), "charge": Decimal(0)}
    by_cat: dict[str, dict] = {}
    by_acc: dict[str, dict] = {}
    for e in rows:
        tot[e.kind] += e.amount
        if e.kind in ("expense", "income"):
            c = by_cat.setdefault(e.category.name if e.category else "No category", {"expense": Decimal(0), "income": Decimal(0)})
            c[e.kind] += e.amount
            a = by_acc.setdefault(e.account.name if e.account else "?", {"expense": Decimal(0), "income": Decimal(0)})
            a[e.kind] += e.amount
    return {
        "entries": [entry_out(e) for e in rows], "totals": tot, "net": tot["income"] - tot["expense"],
        "by_category": [{"name": k, **v} for k, v in sorted(by_cat.items(), key=lambda x: -(x[1]["expense"] + x[1]["income"]))],
        "by_account": [{"name": k, **v} for k, v in sorted(by_acc.items())],
        "truncated": len(rows) >= 2000,
    }


def party_ledger(db: Session, user: User, party_id: int) -> dict:
    require_boss(user)
    p = db.get(FinParty, party_id)
    if p is None:
        raise NotFoundError("Party not found.")
    rows = list(db.scalars(_filtered({"party_id": p.id}).order_by(FinEntry.entry_date, FinEntry.id)))
    bal = Decimal(p.opening_balance or 0)
    out = []
    for e in rows:
        change = e.amount if e.kind in ("bill", "income") else -e.amount
        bal += change
        out.append(entry_out(e) | {"change": change, "balance": bal})
    out.reverse()
    return {"party": party_out(p, bal), "entries": out}


def csv_export(db: Session, user: User, f: dict) -> str:
    require_boss(user)
    rows = db.scalars(_filtered(f).order_by(FinEntry.entry_date, FinEntry.id)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Type", "Amount", "Account", "To account", "Category", "Party / person", "Note"])
    for e in rows:
        w.writerow([e.entry_date.isoformat(), KINDS[e.kind], f"{e.amount:.2f}",
                    e.account.name if e.account else "", e.to_account.name if e.to_account else "",
                    e.category.name if e.category else "", e.party.name if e.party else "", e.note or ""])
    return buf.getvalue()
