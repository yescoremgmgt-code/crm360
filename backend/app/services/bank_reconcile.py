"""v2.10: bank reconciliation.

Every day the Boss, Hitesh or Accounts upload the bank statement (the .xls / .xlsx / .csv from net banking).
Only CREDIT lines (money received) are read. Each salesperson's payment proof is matched to a bank line when:
  - the reference number they entered (UPI Ref No. / UTR / cheque no.) is on that line, and
  - the amount is the same, and
  - the dates are within 3 days (cheques: 10 days).
One bank line can match only one payment.

A match verifies the payment automatically ("Bank confirmed"). A payment that should be in the statement by now
but isn't ("Not found in bank"), or that has no reference number, is flagged once: the Boss, management
(Satish, Lallan Sir) and the salesperson are notified. Cash and "other" payments are not matched; the Boss or
Accounts check those by hand.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AppSetting, BankLine, BankStatement, OrderPayment, SalesOrder, User
from app.services import order_payments as pay
from app.services import orders as base
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, ServiceError

MATCHABLE = ("upi", "bank", "card", "cheque")
MAX_BYTES = 10 * 1024 * 1024
DATE_WINDOW = 3
CHEQUE_WINDOW = 10
REMIND_AT = time(20, 0)
SETTING_KEY = "bank_reconcile"
BANKS = {
    "AUBL": "AU Small Finance Bank", "HDFC": "HDFC Bank", "ICIC": "ICICI Bank", "SBIN": "State Bank of India",
    "UTIB": "Axis Bank", "KKBK": "Kotak Mahindra Bank", "PUNB": "Punjab National Bank", "YESB": "Yes Bank",
    "IDFB": "IDFC First Bank", "INDB": "IndusInd Bank", "BARB": "Bank of Baroda", "CNRB": "Canara Bank",
    "UBIN": "Union Bank of India", "PSIB": "Punjab & Sind Bank",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def local_now() -> datetime:
    return datetime.now(ZoneInfo(get_settings().timezone))


def can_upload(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "accounts") or base.has_role(user, "bank_statements")


def norm(ref: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (ref or "").upper())


# ----------------------------------------------------------------------------- reading the file

class _Table(HTMLParser):
    """Some banks save an HTML table with an .xls name."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):  # noqa: ANN001
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):  # noqa: ANN001
        if tag in ("td", "th") and self._row is not None and self._cell is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):  # noqa: ANN001
        if self._cell is not None:
            self._cell.append(data)


def read_rows(data: bytes, filename: str) -> list[list]:
    name = filename.lower()
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":  # old Excel (.xls)
        try:
            import xlrd
        except ImportError as e:
            raise ServiceError("The .xls reader isn't installed on the server. Run: pip install -r requirements.txt") from e
        book = xlrd.open_workbook(file_contents=data)
        sh = book.sheet_by_index(0)
        rows = []
        for r in range(sh.nrows):
            row = []
            for c in range(sh.ncols):
                cell = sh.cell(r, c)
                if cell.ctype == xlrd.XL_CELL_DATE:
                    row.append(xlrd.xldate_as_datetime(cell.value, book.datemode).date())
                else:
                    row.append(cell.value)
            rows.append(row)
        return rows
    if data[:2] == b"PK":  # .xlsx
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheets = [[list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets]
        # v2.63: use the sheet that has the transaction columns (Paytm: 2nd sheet); keep the others' rows
        # in front so the account details on a summary sheet are still found.
        for k, sh in enumerate(sheets):
            if _header(sh) is not None:
                return [r for j, other in enumerate(sheets) if j != k for r in other][:30] + [["#SHEET"]] + sh
        return sheets[0] if sheets else []
    text = data.decode("utf-8-sig", errors="replace")
    if text.lstrip()[:1] == "<":
        t = _Table()
        t.feed(text)
        return t.rows
    if name.endswith((".csv", ".txt")) or "," in text[:2000]:
        return [r for r in csv.reader(io.StringIO(text))]
    raise ServiceError("Upload the statement as Excel (.xls / .xlsx) or CSV, as downloaded from net banking.")


def _s(v) -> str:  # noqa: ANN001
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _amount(v) -> Decimal | None:  # noqa: ANN001
    if v is None or v == "":
        return None
    if isinstance(v, (int, float, Decimal)):
        return Decimal(str(v)).quantize(Decimal("0.01"))
    t = re.sub(r"[^\d.\-]", "", str(v).replace("Cr", "").replace("CR", ""))
    if t in ("", "-", ".", "-."):
        return None
    try:
        return Decimal(t).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _date(v) -> date | None:  # noqa: ANN001
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    t = _s(v)
    if not t:
        return None
    t = t.split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2} ", t) else t
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d-%b-%Y", "%d %b %Y", "%d-%m-%y", "%d/%m/%y", "%d-%b-%y",
                "%d.%m.%Y", "%d %B %Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            pass
    return None


HEADS = {
    "date": ("trans date", "txn date", "transaction date", "tran date", "date"),
    "value_date": ("value date", "value dt"),
    "narration": ("description/narration", "narration", "description", "particulars", "remarks", "transaction details"),
    "ref": ("chq./ref.no.", "chq/ref no", "ref no", "reference", "chq no", "cheque no", "utr", "chq./ref.no", "upi ref no"),
    "payer": ("other transaction details",),
    "your_account": ("your account",),
    "amount": ("amount",),
    "debit": ("debit", "withdrawal", "dr"),
    "credit": ("credit", "deposit", "cr"),
    "balance": ("balance",),
}


def _header(rows: list[list]) -> tuple[int, dict[str, int]] | None:
    for i, row in enumerate(rows[:60]):
        cells = [_s(c).lower() for c in row]
        cols: dict[str, int] = {}
        for key, names in HEADS.items():
            for j, c in enumerate(cells):
                if not c or j in cols.values():
                    continue
                if key == "date" and "value" in c:
                    continue
                if any(c == n or c.startswith(n) for n in names):
                    cols.setdefault(key, j)
                    break
        if {"date", "narration"} <= cols.keys() and ("credit" in cols or "amount" in cols):
            return i, cols
    return None


def _account(rows: list[list]) -> str | None:
    for row in rows[:40]:
        cells = [_s(c) for c in row]
        for j, c in enumerate(cells):
            if re.search(r"account\s*(no|number)", c, re.I):
                for x in [c.split(":", 1)[-1]] + cells[j + 1:]:
                    digits = re.sub(r"\D", "", x.split("-")[0])
                    if len(digits) >= 8:
                        return digits
    return None


TOKEN_RE = re.compile(r"[A-Z0-9]{6,30}")


def _paytm_account(head: list[list], your_account: str) -> str:
    """Paytm hides the account number: use the masked number on the summary sheet (******0011) + the bank."""
    tail = None
    for row in head:
        for c in row:
            m = re.fullmatch(r"\*{2,}(\d{3,6})", _s(c))
            if m:
                tail = m.group(1)
                break
        if tail:
            break
    bank = your_account.split(" - ")[0].strip() or "Paytm"
    return f"{bank} XX{tail}" if tail else f"PAYTM {your_account}"


def parse_statement(data: bytes, filename: str) -> dict:
    rows = read_rows(data, filename)
    h = _header(rows)
    if h is None:
        raise ServiceError("Couldn't find the statement's columns (Date, Narration, Credit). Is this the "
                           "account statement downloaded from net banking?")
    start, cols = h
    account = _account(rows[:start]) or "unknown"
    paytm = "your_account" in cols and "credit" not in cols  # v2.63: Paytm UPI statement (one signed Amount column)
    lines: list[dict] = []
    bank = None
    for row in rows[start + 1:]:
        def cell(key: str):  # noqa: ANN202
            j = cols.get(key)
            return row[j] if j is not None and j < len(row) else None

        d = _date(cell("date"))
        if d is None:
            continue  # totals, blank lines, footers
        if "credit" in cols:
            amt = _amount(cell("credit"))
        else:  # one signed Amount column: "+5,000.00" received, "-500.00" paid
            raw = _s(cell("amount"))
            amt = _amount(raw) if raw.startswith("+") or (paytm and not raw.startswith("-") and raw) else None
        if amt is None or amt <= 0:
            continue  # debits
        narration = _s(cell("narration"))
        if cell("payer"):
            narration = f"{narration} | {_s(cell('payer'))}"
        if paytm and account == "unknown" and cell("your_account"):
            account = _paytm_account(rows[:start], _s(cell("your_account")))
        ref = _s(cell("ref")) or None
        up = narration.upper()
        if bank is None:
            m = re.search(r"/(" + "|".join(BANKS) + r")/", up)
            bank = BANKS.get(m.group(1)) if m else None
        if paytm and bank is None and cell("your_account"):
            bank = _s(cell("your_account")).split(" - ")[0].strip() + " (Paytm)"
        kind = ("upi" if paytm or up.startswith("UPI") or "/UPI/" in up else "neft" if "NEFT" in up else "rtgs" if "RTGS" in up
                else "imps" if "IMPS" in up else "cheque" if re.search(r"\b(CHQ|CLG|CHEQUE|CLEARING)\b", up) else "other")
        # Reference-like tokens, never our own account number (it's on every line).
        tokens = {t for t in TOKEN_RE.findall(up) if sum(ch.isdigit() for ch in t) >= 6
                  and not (account != "unknown" and (account in t or t in account))}
        if ref:
            tokens.add(norm(ref))
        lines.append({"txn_date": d, "value_date": _date(cell("value_date")), "narration": narration[:2000],
                      "ref_no": ref[:80] if ref else None, "refs": " ".join(sorted(tokens))[:4000], "amount": amt,
                      "balance": _amount(cell("balance")), "kind": kind})
    if not lines:
        raise ServiceError("No money-received (credit) lines were found in this statement.")
    return {"account_no": account, "bank": bank, "lines": lines,
            "period_from": min(x["txn_date"] for x in lines), "period_to": max(x["txn_date"] for x in lines)}


# ----------------------------------------------------------------------------- matching

def _line_matches(p: OrderPayment, ln: BankLine) -> bool:
    if ln.payment_id is not None or ln.amount != p.amount:
        return False
    window = CHEQUE_WINDOW if p.mode == "cheque" else DATE_WINDOW
    if abs((ln.txn_date - p.paid_on).days) > window:
        return False
    r = norm(p.reference)
    if len(r) < 4:
        return False
    if r == norm(ln.ref_no) or r in ln.refs.split():
        return True
    # Inside the narration text, but never a piece of our own account number.
    return len(r) >= 8 and r in norm(ln.narration) and not (ln.account_no and r in norm(ln.account_no))


def try_match(db: Session, actor: User | None, p: OrderPayment) -> BankLine | None:
    """Match one payment to an unclaimed bank line; a match verifies the payment."""
    if p.mode not in MATCHABLE or p.status == "rejected" or p.bank_status == "matched" or not p.reference:
        return None
    lo = p.paid_on - timedelta(days=CHEQUE_WINDOW if p.mode == "cheque" else DATE_WINDOW)
    hi = p.paid_on + timedelta(days=CHEQUE_WINDOW if p.mode == "cheque" else DATE_WINDOW)
    for ln in db.scalars(select(BankLine).where(BankLine.payment_id.is_(None), BankLine.amount == p.amount,
                                                BankLine.txn_date.between(lo, hi)).order_by(BankLine.txn_date)):
        if _line_matches(p, ln):
            _confirm(db, actor, p, ln)
            return ln
    return None


def _confirm(db: Session, actor: User | None, p: OrderPayment, ln: BankLine) -> None:
    from types import SimpleNamespace

    now = utcnow()
    actor = actor or SimpleNamespace(id=0, full_name="System")  # 0 = automatic
    ln.payment_id, ln.matched_at = p.id, now
    was_flagged = p.bank_status in ("not_found", "no_reference")
    p.bank_status, p.bank_line_id, p.bank_checked_at = "matched", ln.id, now
    # v2.35: a cheque is matched with the bank line but still waits for the Boss / Accounts to verify it
    auto = p.status == "pending" and p.mode != "cheque"
    if auto:
        p.status, p.verified_at, p.verified_by_id = "verified", now, None  # verified by the bank statement
    db.flush()
    o = db.get(SalesOrder, p.order_id)
    if actor.id:
        base._event(db, o, actor, "order.payment_bank_matched", ip=None,
                    details={"amount": str(p.amount), "reference": p.reference, "bank_date": ln.txn_date.isoformat(),
                             "auto_verified": auto})
    if auto or was_flagged:
        base._notify(db, [o.salesperson_id], type="order.payment_verified",
                     title=f"Payment confirmed by bank — {o.order_code}: {pay._money(p.amount)}",
                     body=f"{pay.CHECKPOINTS[p.checkpoint]} for {o.customer_name}", order=o, actor=actor)
    if auto:
        pay._unlock_notices(db, actor, o)


def _covered_until(db: Session) -> tuple[date | None, date | None]:
    """The day up to which EVERY account seen in the last 45 days has a statement, and the first statement day."""
    since = local_now().date() - timedelta(days=45)
    rows = db.execute(select(BankStatement.account_no, func.max(BankStatement.period_to), func.min(BankStatement.period_from))
                      .where(BankStatement.uploaded_at >= datetime.combine(since, time(0), tzinfo=timezone.utc))
                      .group_by(BankStatement.account_no)).all()
    if not rows:
        return None, None
    return min(r[1] for r in rows if r[1]), min(r[2] for r in rows if r[2])


def _due(p: OrderPayment) -> date:
    """By which statement day the payment should be visible (cheques take up to 3 working days)."""
    if p.mode != "cheque":
        return p.paid_on + timedelta(days=1)
    d, n = p.paid_on, 0
    while n < 3:
        d += timedelta(days=1)
        if d.weekday() != 6:
            n += 1
    return d


def reconcile(db: Session, actor: User) -> dict:
    """Match every open payment; flag the ones that should be in the bank by now but aren't."""
    open_payments = list(db.scalars(select(OrderPayment).where(
        OrderPayment.mode.in_(MATCHABLE), OrderPayment.status != "rejected",
        (OrderPayment.bank_status.is_(None)) | (OrderPayment.bank_status != "matched"))))
    matched = [p for p in open_payments if try_match(db, actor, p)]
    covered, first = _covered_until(db)
    new_flags: list[OrderPayment] = []
    if covered and first:
        for p in open_payments:
            if p in matched or p.paid_on < first or _due(p) > covered:
                continue
            status = "no_reference" if not norm(p.reference) else "not_found"
            if p.bank_status != status:
                p.bank_status, p.bank_checked_at = status, utcnow()
            if p.bank_flag_notified_at is None:
                p.bank_flag_notified_at = utcnow()
                new_flags.append(p)
    db.flush()
    if new_flags:
        _notify_flags(db, actor, new_flags)
    return {"matched": matched, "flagged": new_flags}


def _notify_flags(db: Session, actor: User, flags: list[OrderPayment]) -> None:
    from app.services.notifications import active_admin_ids, notify

    orders = {o.id: o for o in db.scalars(select(SalesOrder).where(SalesOrder.id.in_({p.order_id for p in flags})))}
    lines = [f"{orders[p.order_id].order_code} {pay._money(p.amount)} "
             f"{'(no reference no.)' if p.bank_status == 'no_reference' else f'ref {p.reference}'}" for p in flags]
    title = f"Payment not found in bank — {len(flags)} order{'s' if len(flags) != 1 else ''}"
    body = "; ".join(lines[:8]) + (f" … and {len(lines) - 8} more" if len(lines) > 8 else "")
    admins = set(active_admin_ids(db))
    mgmt = {u.id for u in base.people_with_role(db, "management")} - admins
    notify(db, list(admins), type="order.payment_not_found", title=title, body=body, actor_id=actor.id,
           for_admin=True, link="/admin/reconcile")
    notify(db, list(mgmt), type="order.payment_not_found", title=title, body=body, actor_id=actor.id,
           link="/employee/orders?scope=all")
    for p in flags:
        o = orders[p.order_id]
        base._notify(db, [o.salesperson_id], type="order.payment_not_found",
                     title=f"Payment not found in bank — {o.order_code}: {pay._money(p.amount)}",
                     body=("No reference number was entered. Add a new proof with the 12-digit UPI Ref No. / UTR."
                           if p.bank_status == "no_reference" else
                           f"Reference {p.reference} with this amount isn't in the bank statement. Check it with the customer."),
                     order=o, actor=actor)
    for p in flags:
        o = orders[p.order_id]
        base._event(db, o, actor, "order.payment_not_in_bank", ip=None,
                    details={"amount": str(p.amount), "reference": p.reference, "status": p.bank_status})


# ----------------------------------------------------------------------------- upload

def upload(db: Session, user: User, filename: str, data: bytes, *, ip: str | None) -> dict:
    if not can_upload(user):
        raise ForbiddenError("Only the Boss, Accounts and the statement uploader can upload bank statements.")
    if not data:
        raise ServiceError("The file is empty.")
    if len(data) > MAX_BYTES:
        raise ServiceError("The file is too big (10 MB at most).")
    st = parse_statement(data, filename)
    ext = Path(filename).suffix.lower()[:6] or ".xls"
    stored = f"{uuid.uuid4().hex}{ext}"
    folder = Path(get_settings().storage_dir) / "bank_statements"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / stored).write_bytes(data)
    s = BankStatement(account_no=st["account_no"], bank=st["bank"], period_from=st["period_from"],
                      period_to=st["period_to"], filename=filename[:255], stored_filename=stored,
                      sha256=hashlib.sha256(data).hexdigest(), lines_read=len(st["lines"]),
                      credits_total=sum((x["amount"] for x in st["lines"]), Decimal("0")), uploaded_by_id=user.id)
    db.add(s)
    db.flush()
    new = 0
    for x in st["lines"]:
        res = db.execute(insert(BankLine).values(statement_id=s.id, account_no=st["account_no"], **x)
                         .on_conflict_do_nothing().returning(BankLine.id))
        if res.first():
            new += 1
    s.lines_new = new
    db.flush()
    result = reconcile(db, user)
    s.matched, s.flagged = len(result["matched"]), len(result["flagged"])
    db.flush()
    log_activity(db, actor_id=user.id, action="bank.statement_uploaded", entity_type="bank_statement", entity_id=s.id,
                 details={"account": s.account_no, "bank": s.bank, "from": str(s.period_from), "to": str(s.period_to),
                          "credits": s.lines_read, "new": new, "matched": s.matched, "flagged": s.flagged}, ip_address=ip)
    return {"statement": statement_out(s), "matched": [_payment_row(db, p) for p in result["matched"]],
            "flagged": [_payment_row(db, p) for p in result["flagged"]]}


# ----------------------------------------------------------------------------- views

def statement_out(s: BankStatement) -> dict:
    return {"id": s.id, "account_no": s.account_no, "account_tail": s.account_no[-4:], "bank": s.bank,
            "period_from": s.period_from, "period_to": s.period_to, "filename": s.filename,
            "lines_read": s.lines_read, "lines_new": s.lines_new, "credits_total": s.credits_total,
            "matched": s.matched, "flagged": s.flagged, "uploaded_at": s.uploaded_at,
            "uploaded_by": s.uploaded_by.full_name if s.uploaded_by else None}


def _payment_row(db: Session, p: OrderPayment) -> dict:
    o = db.get(SalesOrder, p.order_id)
    sp = db.get(User, o.salesperson_id) if o else None
    return {"payment_id": p.id, "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
            "salesperson": sp.full_name if sp else None, "amount": p.amount, "mode": pay.MODES.get(p.mode, p.mode),
            "reference": p.reference, "paid_on": p.paid_on, "bank_status": p.bank_status,
            "checkpoint": pay.CHECKPOINTS[p.checkpoint], "status": p.status}


def overview(db: Session, user: User) -> dict:
    if not can_upload(user):
        raise ForbiddenError("Only the Boss, Accounts and the statement uploader can see bank reconciliation.")
    statements = list(db.scalars(select(BankStatement).order_by(BankStatement.uploaded_at.desc()).limit(30)))
    since = local_now().date() - timedelta(days=30)
    unclaimed = db.scalars(select(BankLine).where(BankLine.payment_id.is_(None), BankLine.txn_date >= since)
                           .order_by(BankLine.txn_date.desc(), BankLine.id.desc()).limit(300)).all()
    flagged = db.scalars(select(OrderPayment).where(OrderPayment.bank_status.in_(("not_found", "no_reference")),
                                                    OrderPayment.status != "rejected")
                         .order_by(OrderPayment.paid_on.desc()).limit(200)).all()
    covered, _first = _covered_until(db)
    today = local_now().date()
    return {
        "statements": [statement_out(s) for s in statements],
        "covered_until": covered,
        "uploaded_today": any(s.uploaded_at.astimezone(ZoneInfo(get_settings().timezone)).date() == today for s in statements),
        "flagged": [_payment_row(db, p) for p in flagged],
        "unclaimed": [{"id": ln.id, "txn_date": ln.txn_date, "amount": ln.amount, "ref_no": ln.ref_no, "kind": ln.kind,
                       "narration": ln.narration, "account_tail": ln.account_no[-4:]} for ln in unclaimed],
        "unclaimed_total": sum((ln.amount for ln in unclaimed), Decimal("0")),
    }


# ----------------------------------------------------------------------------- daily reminder

def watch(db: Session) -> bool:
    """At 8 pm, if no statement was uploaded today, remind the uploaders once."""
    now = local_now()
    if now.time() < REMIND_AT:
        return False
    setting = db.get(AppSetting, SETTING_KEY)
    state = dict(setting.value) if setting and isinstance(setting.value, dict) else {}
    if state.get("reminded") == now.date().isoformat():
        return False
    start = datetime.combine(now.date(), time(0), tzinfo=now.tzinfo)
    if db.scalar(select(BankStatement.id).where(BankStatement.uploaded_at >= start).limit(1)):
        state["reminded"] = now.date().isoformat()
    else:
        from app.services.notifications import active_admin_ids, notify

        admins = set(active_admin_ids(db))
        others = ({u.id for u in base.people_with_role(db, "accounts")}
                  | {u.id for u in base.people_with_role(db, "bank_statements")}) - admins
        title = "Upload today's bank statement"
        body = "Payments are confirmed only after the statement is uploaded (Bank reconciliation)."
        notify(db, list(admins), type="bank.reminder", title=title, body=body, for_admin=True, link="/admin/reconcile")
        notify(db, list(others), type="bank.reminder", title=title, body=body, link="/employee/reconcile")
        state["reminded"] = now.date().isoformat()
    if setting is None:
        db.add(AppSetting(key=SETTING_KEY, value=state))
    else:
        setting.value = state
    db.flush()
    return True
