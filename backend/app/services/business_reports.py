"""v2.11: Sales and Payments reports for the Boss's Reports page (Tasks come from services/analytics.py).

All periods are India dates. "Orders in the period" = orders submitted (not drafts) in the period.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import BankLine, OrderPayment, SalesOrder, User
from app.services import orders as base
from app.services.errors import ServiceError

ZERO = Decimal("0")
MAX_DAYS = 366
CLOSED = ("completed", "cancelled")


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


def _bounds(start: date, end: date) -> tuple[datetime, datetime]:
    if end < start:
        raise ServiceError("The end date is before the start date.")
    if (end - start).days > MAX_DAYS:
        raise ServiceError("Choose a range of at most one year.")
    tz = _tz()
    return datetime.combine(start, time(0), tzinfo=tz), datetime.combine(end + timedelta(days=1), time(0), tzinfo=tz)


def _local(dt: datetime | None) -> date | None:
    return dt.astimezone(_tz()).date() if dt else None


def _names(db: Session) -> dict[int, str]:
    return {u.id: u.full_name for u in db.scalars(select(User))}


def _received(db: Session, order_ids: list[int]) -> dict[int, Decimal]:
    out: dict[int, Decimal] = defaultdict(lambda: ZERO)
    if not order_ids:
        return out
    for p in db.scalars(select(OrderPayment).where(OrderPayment.order_id.in_(order_ids), OrderPayment.status != "rejected")):
        out[p.order_id] += p.amount
    return out


# ----------------------------------------------------------------------------- sales

def sales(db: Session, start: date, end: date) -> dict:
    lo, hi = _bounds(start, end)
    names = _names(db)
    submitted = list(db.scalars(select(SalesOrder).options(selectinload(SalesOrder.items))
                                .where(SalesOrder.submitted_at >= lo, SalesOrder.submitted_at < hi, SalesOrder.parent_id.is_(None))))
    completed = list(db.scalars(select(SalesOrder).where(SalesOrder.completed_at >= lo, SalesOrder.completed_at < hi, SalesOrder.parent_id.is_(None))))
    cancelled = list(db.scalars(select(SalesOrder).where(SalesOrder.cancelled_at >= lo, SalesOrder.cancelled_at < hi, SalesOrder.parent_id.is_(None))))
    open_now = list(db.scalars(select(SalesOrder).where(SalesOrder.stage.notin_(CLOSED), SalesOrder.parent_id.is_(None),
                                                        ~((SalesOrder.stage == "sales") & (SalesOrder.stage_status == "draft")))))
    recv = _received(db, [o.id for o in submitted])

    live = [o for o in submitted if o.stage != "cancelled"]
    value = sum((o.amount_total or ZERO for o in live), ZERO)
    with_value = [o for o in live if o.amount_total]
    totals = {
        "orders": len(submitted), "new_orders": sum(1 for o in submitted if not o.is_old),
        "old_orders": sum(1 for o in submitted if o.is_old), "value": value,
        "avg_value": (value / len(with_value)).quantize(Decimal("0.01")) if with_value else None,
        "received": sum((recv[o.id] for o in live), ZERO),
        "completed": len(completed), "cancelled": len(cancelled), "open_now": len(open_now),
        "on_time": sum(1 for o in completed if o.delivered_on and o.delivery_date and o.delivered_on <= o.delivery_date),
    }
    totals["balance"] = value - totals["received"]

    sp: dict[int, dict] = defaultdict(lambda: {"orders": 0, "value": ZERO, "received": ZERO, "returned": 0,
                                               "completed": 0, "cancelled": 0})
    for o in submitted:
        r = sp[o.salesperson_id]
        r["orders"] += 1
        if o.stage != "cancelled":
            r["value"] += o.amount_total or ZERO
            r["received"] += recv[o.id]
        if o.submit_count > 1:
            r["returned"] += 1
    for o in completed:
        sp[o.salesperson_id]["completed"] += 1
    for o in cancelled:
        sp[o.salesperson_id]["cancelled"] += 1
    by_salesperson = sorted(({"name": names.get(k, "?"), **v, "balance": v["value"] - v["received"]} for k, v in sp.items()),
                            key=lambda r: (-r["value"], -r["orders"]))

    prod: dict[str, dict] = {}
    for o in live:
        # v2.12: count each product of the order (an order with one product: its amount is the order amount)
        lines = [(it.product, it.quantity, it.amount) for it in o.items] or [(o.product, o.quantity, o.amount_total)]
        if len(lines) == 1:
            lines = [(lines[0][0], lines[0][1], o.amount_total)]
        for name, qty, amount in lines:
            key = " ".join((name or "Other").strip().lower().split())[:60]
            r = prod.setdefault(key, {"product": (name or "Other").strip()[:60], "orders": 0, "quantity": 0, "value": ZERO})
            r["orders"] += 1
            r["quantity"] += qty or 0
            r["value"] += amount or ZERO
    by_product = sorted(prod.values(), key=lambda r: (-r["value"], -r["orders"]))

    stages: dict[str, int] = defaultdict(int)
    for o in open_now:
        stages[o.stage] += 1
    open_by_stage = [{"stage": base.STAGES.get(s, s), "orders": stages[s]} for s in base.STAGES if stages.get(s)]

    def row(o: SalesOrder) -> dict:
        return {"order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name, "product": o.product,
                "quantity": o.quantity, "salesperson": names.get(o.salesperson_id), "amount": o.amount_total,
                "is_old": o.is_old}

    return {
        "start": start, "end": end, "totals": totals, "by_salesperson": by_salesperson, "by_product": by_product,
        "open_by_stage": open_by_stage,
        "orders": [{**row(o), "submitted": _local(o.submitted_at), "stage": base.STAGES.get(o.stage, o.stage),
                    "received": recv[o.id]} for o in sorted(submitted, key=lambda o: o.submitted_at)],
        "completed": [{**row(o), "delivered_on": o.delivered_on, "delivery_date": o.delivery_date,
                       "on_time": bool(o.delivered_on and o.delivery_date and o.delivered_on <= o.delivery_date)}
                      for o in sorted(completed, key=lambda o: o.completed_at)],
        "cancelled": [{**row(o), "cancelled_on": _local(o.cancelled_at), "reason": o.cancel_reason}
                      for o in sorted(cancelled, key=lambda o: o.cancelled_at)],
    }


# ----------------------------------------------------------------------------- payments

def payments(db: Session, start: date, end: date) -> dict:
    _bounds(start, end)
    names = _names(db)
    rows = list(db.scalars(select(OrderPayment).where(OrderPayment.paid_on.between(start, end))
                           .options(selectinload(OrderPayment.added_by)).order_by(OrderPayment.paid_on, OrderPayment.id)))
    orders = {o.id: o for o in db.scalars(select(SalesOrder).where(SalesOrder.id.in_({p.order_id for p in rows} or {0})))}
    counted = [p for p in rows if p.status != "rejected"]

    def total(ps) -> Decimal:  # noqa: ANN001
        return sum((p.amount for p in ps), ZERO)

    def group(key) -> list[dict]:  # noqa: ANN001
        g: dict[str, list] = defaultdict(list)
        for p in counted:
            g[key(p)].append(p)
        return sorted(({"name": k, "count": len(v), "amount": total(v)} for k, v in g.items()), key=lambda r: -r["amount"])

    bank_label = {"matched": "Bank confirmed", "not_found": "Not found in bank", "no_reference": "No reference no."}

    def bank(p: OrderPayment) -> str:
        if p.mode not in ("upi", "bank", "card", "cheque"):
            return "Cash / other (checked by hand)"
        return bank_label.get(p.bank_status or "", "Waiting for bank statement")

    totals = {
        "received": total(counted), "count": len(counted), "verified": total(p for p in counted if p.status == "verified"),
        "pending": total(p for p in counted if p.status == "pending"),
        "rejected": total(p for p in rows if p.status == "rejected"), "rejected_count": sum(1 for p in rows if p.status == "rejected"),
        "not_in_bank": total(p for p in counted if p.bank_status in ("not_found", "no_reference")),
    }

    sp: dict[int, dict] = defaultdict(lambda: {"collected": ZERO, "verified": ZERO, "pending": ZERO, "count": 0})
    for p in counted:
        o = orders.get(p.order_id)
        if not o:
            continue
        r = sp[o.salesperson_id]
        r["collected"] += p.amount
        r["count"] += 1
        r["verified" if p.status == "verified" else "pending"] += p.amount

    # Outstanding balances now (all open or completed orders with an amount)
    due_orders = list(db.scalars(select(SalesOrder).where(SalesOrder.stage != "cancelled", SalesOrder.amount_total > 0, SalesOrder.parent_id.is_(None),
                                                          ~((SalesOrder.stage == "sales") & (SalesOrder.stage_status == "draft")))))
    recv = _received(db, [o.id for o in due_orders])
    today = datetime.now(_tz()).date()
    outstanding = []
    for o in due_orders:
        bal = o.amount_total - recv[o.id]
        if bal > 0:
            outstanding.append({"order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
                                "salesperson": names.get(o.salesperson_id), "amount": o.amount_total,
                                "received": recv[o.id], "balance": bal, "stage": base.STAGES.get(o.stage, o.stage),
                                "days": (today - (_local(o.submitted_at) or _local(o.created_at) or today)).days,
                                "is_old": o.is_old})
            sp[o.salesperson_id].setdefault("balance_due", ZERO)
            sp[o.salesperson_id]["balance_due"] = sp[o.salesperson_id].get("balance_due", ZERO) + bal
    outstanding.sort(key=lambda r: -r["days"])
    by_salesperson = sorted(({"name": names.get(k, "?"), "collected": v["collected"], "verified": v["verified"],
                              "pending": v["pending"], "count": v["count"], "balance_due": v.get("balance_due", ZERO)}
                             for k, v in sp.items()), key=lambda r: -r["collected"])

    unclaimed = db.scalars(select(BankLine).where(BankLine.payment_id.is_(None), BankLine.txn_date.between(start, end))
                           .order_by(BankLine.txn_date)).all()
    return {
        "start": start, "end": end, "totals": totals,
        "by_mode": group(lambda p: {"upi": "UPI", "bank": "Bank transfer", "cash": "Cash", "cheque": "Cheque",
                                    "card": "Card"}.get(p.mode, "Other")),
        "by_checkpoint": group(lambda p: {"advance": "Advance", "second": "2nd payment", "final": "Final payment",
                                          "extra": "Extra"}.get(p.checkpoint, p.checkpoint)),
        "by_status": group(lambda p: {"verified": "Verified", "pending": "Waiting for check"}.get(p.status, p.status)),
        "by_bank": group(bank),
        "by_salesperson": by_salesperson,
        "outstanding": outstanding, "outstanding_total": sum((r["balance"] for r in outstanding), ZERO),
        "payments": [{"order_id": p.order_id, "order_code": orders[p.order_id].order_code if p.order_id in orders else "",
                      "customer_name": orders[p.order_id].customer_name if p.order_id in orders else "",
                      "salesperson": names.get(orders[p.order_id].salesperson_id) if p.order_id in orders else None,
                      "paid_on": p.paid_on, "amount": p.amount, "mode": p.mode, "checkpoint": p.checkpoint,
                      "reference": p.reference, "status": p.status, "bank": bank(p)} for p in rows],
        "unclaimed": [{"txn_date": ln.txn_date, "amount": ln.amount, "ref_no": ln.ref_no, "narration": ln.narration,
                       "account_tail": ln.account_no[-4:]} for ln in unclaimed],
        "unclaimed_total": sum((ln.amount for ln in unclaimed), ZERO),
    }


# ----------------------------------------------------------------------------- Excel (all chosen reports in one file)

def to_xlsx(start: date, end: date, chosen: dict[str, dict]) -> bytes:
    """One workbook: a Summary sheet, then the sheets of each chosen report."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    from app.services import exports

    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    summary.append(["Yes Print CRM 360 — Reports"])
    summary["A1"].font = Font(bold=True, size=14)
    summary.append([f"Period: {start:%d %b %Y} to {end:%d %b %Y}"])
    summary.append([])
    fill = PatternFill("solid", fgColor="12203B")

    def sheet(title: str, headers: list[str], rows: list[list]) -> None:
        ws = wb.create_sheet(title[:31])
        ws.append(headers)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = fill
            c.alignment = Alignment(vertical="center", wrap_text=True)
        for r in rows:
            ws.append([float(v) if isinstance(v, Decimal) else exports._cell(v) for v in r])
        ws.freeze_panes = "A2"
        for i, h in enumerate(headers, start=1):
            longest = max([len(str(h))] + [len(str(exports._cell(r[i - 1]))) for r in rows[:200]])
            ws.column_dimensions[get_column_letter(i)].width = min(60, max(10, longest + 2))

    def kv(title: str, pairs: list[tuple[str, object]]) -> None:
        summary.append([title])
        summary.cell(summary.max_row, 1).font = Font(bold=True)
        for k, v in pairs:
            summary.append([k, float(v) if isinstance(v, Decimal) else exports._cell(v)])
        summary.append([])

    if "sales" in chosen:
        s = chosen["sales"]
        t = s["totals"]
        kv("Sales", [("Orders", t["orders"]), ("New / old", f"{t['new_orders']} / {t['old_orders']}"),
                     ("Order value (₹)", t["value"]), ("Average order (₹)", t["avg_value"]),
                     ("Received on these orders (₹)", t["received"]), ("Balance on these orders (₹)", t["balance"]),
                     ("Completed", t["completed"]), ("Delivered on time", t["on_time"]), ("Cancelled", t["cancelled"]),
                     ("Open now", t["open_now"])])
        sheet("Sales by salesperson", ["Salesperson", "Orders", "Value ₹", "Received ₹", "Balance ₹", "Returned by mgmt",
                                       "Completed", "Cancelled"],
              [[r["name"], r["orders"], r["value"], r["received"], r["balance"], r["returned"], r["completed"], r["cancelled"]]
               for r in s["by_salesperson"]])
        sheet("Sales by product", ["Product", "Orders", "Quantity", "Value ₹"],
              [[r["product"], r["orders"], r["quantity"], r["value"]] for r in s["by_product"]])
        sheet("Sales orders", ["Order", "Submitted", "Customer", "Product", "Qty", "Salesperson", "Amount ₹", "Received ₹",
                               "Stage now", "Old order"],
              [[r["order_code"], r["submitted"], r["customer_name"], r["product"], r["quantity"], r["salesperson"],
                r["amount"], r["received"], r["stage"], r["is_old"]] for r in s["orders"]])
        sheet("Orders completed", ["Order", "Customer", "Salesperson", "Delivered on", "Delivery date", "On time", "Amount ₹"],
              [[r["order_code"], r["customer_name"], r["salesperson"], r["delivered_on"], r["delivery_date"], r["on_time"],
                r["amount"]] for r in s["completed"]])
        sheet("Orders cancelled", ["Order", "Customer", "Salesperson", "Cancelled on", "Reason"],
              [[r["order_code"], r["customer_name"], r["salesperson"], r["cancelled_on"], r["reason"]] for r in s["cancelled"]])
        sheet("Open orders by stage", ["Stage", "Orders"], [[r["stage"], r["orders"]] for r in s["open_by_stage"]])
    if "payments" in chosen:
        p = chosen["payments"]
        t = p["totals"]
        kv("Payments", [("Received (₹)", t["received"]), ("Payments", t["count"]), ("Verified (₹)", t["verified"]),
                        ("Waiting for check (₹)", t["pending"]), ("Rejected (₹)", t["rejected"]),
                        ("Not found in bank (₹)", t["not_in_bank"]), ("Outstanding balance now (₹)", p["outstanding_total"]),
                        ("Money in bank with no proof (₹)", p["unclaimed_total"])])
        sheet("Payments by salesperson", ["Salesperson", "Payments", "Collected ₹", "Verified ₹", "Waiting ₹", "Balance due now ₹"],
              [[r["name"], r["count"], r["collected"], r["verified"], r["pending"], r["balance_due"]] for r in p["by_salesperson"]])
        sheet("Payments by mode", ["Mode", "Payments", "Amount ₹"], [[r["name"], r["count"], r["amount"]] for r in p["by_mode"]])
        sheet("Payments by step", ["Checkpoint", "Payments", "Amount ₹"],
              [[r["name"], r["count"], r["amount"]] for r in p["by_checkpoint"]])
        sheet("Payments bank check", ["Bank check", "Payments", "Amount ₹"], [[r["name"], r["count"], r["amount"]] for r in p["by_bank"]])
        sheet("All payments", ["Paid on", "Order", "Customer", "Salesperson", "Amount ₹", "Mode", "Checkpoint", "Reference",
                               "Status", "Bank"],
              [[r["paid_on"], r["order_code"], r["customer_name"], r["salesperson"], r["amount"], r["mode"], r["checkpoint"],
                r["reference"], r["status"], r["bank"]] for r in p["payments"]])
        sheet("Outstanding balances", ["Order", "Customer", "Salesperson", "Amount ₹", "Received ₹", "Balance ₹", "Stage",
                                       "Days since order"],
              [[r["order_code"], r["customer_name"], r["salesperson"], r["amount"], r["received"], r["balance"], r["stage"],
                r["days"]] for r in p["outstanding"]])
        sheet("Bank money no proof", ["Date", "Amount ₹", "Reference", "Account", "Narration"],
              [[r["txn_date"], r["amount"], r["ref_no"], r["account_tail"], r["narration"]] for r in p["unclaimed"]])
    if "estimates" in chosen:  # v2.12
        es = chosen["estimates"]
        t = es["totals"]
        kv("Estimates", [("Estimates made", t["estimates"]), ("Estimate value (₹)", t["value"]), ("Open", t["open"]),
                         ("Accepted", t["accepted"]), ("Accepted value (₹)", t["accepted_value"]),
                         ("Rejected", t["rejected"]), ("Expired", t["expired"]),
                         ("Made into sales orders", t["converted"]),
                         ("Win rate (accepted of decided)", f"{t['win_rate']}%" if t["win_rate"] is not None else "—")])
        sheet("Estimates by salesperson", ["Salesperson", "Estimates", "Value ₹", "Open", "Accepted", "Rejected", "Expired",
                                           "Made into orders", "Win rate %"],
              [[r["name"], r["estimates"], r["value"], r["open"], r["accepted"], r["rejected"], r["expired"], r["converted"],
                r["win_rate"]] for r in es["by_salesperson"]])
        sheet("All estimates", ["Estimate", "Date", "Valid until", "Customer", "Products", "Salesperson", "Total ₹", "Status",
                                "Reason (if rejected)", "Sales order"],
              [[r["estimate_code"], r["date"], r["valid_until"], r["customer_name"], r["products"], r["salesperson"], r["total"],
                r["status"], r["reject_reason"], r["order_code"]] for r in es["estimates"]])
    if "tasks" in chosen:
        tr = chosen["tasks"]
        kv("Tasks", [(label, tr["totals"][key]) for label, key in exports.PERF_COLUMNS])
        for key, (headers, rows) in exports.sections(tr).items():
            sheet("Tasks - " + exports.SHEET_TITLES[key], headers, rows)
    summary.column_dimensions["A"].width = 34
    summary.column_dimensions["B"].width = 18

    import io

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
