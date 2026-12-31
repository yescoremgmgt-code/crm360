"""v2.25: the Boss's order analytics dashboard.

Payment stage of an order (agreed with the Boss, 26 Nov 2026) — counts payments that are recorded in the CRM,
verified or not (rejected ones don't count):
    full     — a final payment is recorded, or what's recorded covers the order total
    second   — the 2nd payment is recorded (the "50% stage")
    advance  — only the 1st (advance) payment is recorded
    unpaid   — nothing recorded yet
Cards 2–6 count ALL open orders (whenever they came in); card 1, the payment mix and the salesperson table
are for the chosen month. Old imported orders are left out unless asked for.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import OrderItem, OrderPayment, SalesOrder, User
from app.services import orders as base
from app.services.errors import ForbiddenError, ServiceError

ZERO = Decimal("0")
IST = ZoneInfo("Asia/Kolkata")


def local_date(dt: datetime) -> date:
    return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(IST).date()
OPEN_EXCLUDED = ("sales", "completed", "cancelled")
PIPELINE = ("management", "design", "designing", "sales_review", "plate", "production", "packaging", "dispatch")
ON_THE_WAY = ("dispatched", "in_transit")
CARDS = {
    "month": "Total orders in the period",
    "advance": "Advance only",
    "second": "50% payment stage",
    "printing": "In printing",
    "paid_waiting": "Paid, waiting for dispatch",
    "dispatch": "In dispatch",
    "delivered": "Delivered / completed",
}


def _month(value: str | None) -> tuple[date, date]:
    if not value:
        from app.services.tasks import today

        t = today()
        y, m = t.year, t.month
    else:
        try:
            y, m = (int(x) for x in value.split("-")[:2])
            date(y, m, 1)
        except (ValueError, TypeError):
            raise ServiceError("Choose a valid month.", field="month") from None
    return date(y, m, 1), date(y, m, monthrange(y, m)[1])


def pay_info(o: SalesOrder, pays: list[OrderPayment]) -> tuple[str, Decimal]:
    use = [p for p in pays if p.status != "rejected"]
    received = sum((p.amount for p in use), ZERO)
    cps = {p.checkpoint for p in use}
    total = Decimal(str(o.amount_total)) if o.amount_total is not None else None
    # v2.34: the final payment can come in parts, so with an order amount only a cleared balance is "full"
    if (total is not None and total > 0 and received >= total) or ("final" in cps and not (total and total > 0)):
        return "full", received
    if "final" in cps:
        return "second", received  # part of the final payment received: past the 50% stage, not yet full
    if "second" in cps:
        return "second", received
    if use:
        return "advance", received
    return "unpaid", received


def _row(o: SalesOrder, stage_pay: str, received: Decimal) -> dict:
    total = Decimal(str(o.amount_total)) if o.amount_total is not None else None
    return {"id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
            "salesperson": o.salesperson.full_name if o.salesperson else None,
            "stage": o.stage, "stage_label": base.STAGES.get(o.stage, o.stage),
            "status_label": base.status_label(o.stage, o.stage_status),
            "amount": str(total) if total is not None else None, "received": str(received),
            "balance": str(max(total - received, ZERO)) if total is not None else None, "payment": stage_pay,
            "order_date": (o.old_order_date or local_date(o.created_at)).isoformat()}


def _period(month: str | None, start: date | None, end: date | None) -> tuple[date, date]:
    """v2.81: any date range (Today, Yesterday, This / Last month, custom); a month still works."""
    if start is None and end is None:
        return _month(month)
    start = start or end
    end = end or start
    if end < start:
        raise ServiceError("The 'to' date is before the 'from' date.", field="end")
    if (end - start).days > 1100:
        raise ServiceError("Choose a period of 3 years or less.", field="start")
    return start, end


def _period_label(start: date, end: date) -> str:
    if start == end:
        return start.strftime("%-d %B %Y")
    if start.day == 1 and end.day == monthrange(end.year, end.month)[1] and (start.year, start.month) == (end.year, end.month):
        return start.strftime("%B %Y")
    if start.year == end.year:
        return f"{start.strftime('%-d %b')} – {end.strftime('%-d %b %Y')}"
    return f"{start.strftime('%-d %b %Y')} – {end.strftime('%-d %b %Y')}"


def dashboard(db: Session, user: User, *, month: str | None = None, include_old: bool = False,
              start: date | None = None, end: date | None = None) -> dict:
    if not base.has_role(user, "analytics"):  # v2.83: the Boss, and anyone given the "analytics" role (Lalan Sir)
        raise ForbiddenError("You don't have access to Analytics.")
    start, end = _period(month, start, end)
    q = select(SalesOrder).options(selectinload(SalesOrder.salesperson), selectinload(SalesOrder.designer),
                                   selectinload(SalesOrder.items).selectinload(OrderItem.design)).where(SalesOrder.submitted_at.is_not(None)
                                                                                 | SalesOrder.is_old.is_(True))
    if not include_old:
        q = q.where(SalesOrder.is_old.is_(False))
    q = q.where(SalesOrder.stage != "cancelled", SalesOrder.order_type == "printing", SalesOrder.parent_id.is_(None))  # v2.54 / v2.108
    orders = db.scalars(q).all()
    ids = [o.id for o in orders]
    pays: dict[int, list[OrderPayment]] = {}
    if ids:
        for p in db.scalars(select(OrderPayment).where(OrderPayment.order_id.in_(ids))):
            pays.setdefault(p.order_id, []).append(p)

    cards: dict[str, list[dict]] = {k: [] for k in CARDS}
    pipeline = {s: 0 for s in PIPELINE}
    mix = {k: {"count": 0, "value": ZERO, "received": ZERO} for k in ("unpaid", "advance", "second", "full")}
    month_value = month_received = ZERO
    people: dict[int, dict] = {}
    designers: dict[int, dict] = {}  # v2.27: customer-approved designs per designer

    def designer_row(o: SalesOrder) -> dict:
        return designers.setdefault(o.designer_id, {"id": o.designer_id,
                                                    "name": o.designer.full_name if o.designer else "—",
                                                    "approved": 0, "open": 0, "proofs": 0, "jobs": 0})

    def in_month(o: SalesOrder) -> bool:
        d = o.old_order_date or local_date(o.created_at)
        return start <= d <= end

    for o in orders:
        if o.designer_id:
            if o.stage in ("design", "designing"):
                designer_row(o)["open"] += 1
            if o.design_approved_at is not None and start <= local_date(o.design_approved_at) <= end:
                d = designer_row(o)
                d["approved"] += 1
                # v2.28: per product — the approved proof plus every rejected one
                its = list(o.items or [])
                if its:
                    d["proofs"] += sum(((it.design.rejections or 0) if it.design else 0) + 1 for it in its)
                    d["jobs"] += len(its)
                else:
                    d["proofs"] += (o.design_rejections or 0) + 1
                    d["jobs"] += 1
        pstage, received = pay_info(o, pays.get(o.id, []))
        row = _row(o, pstage, received)
        open_ = o.stage not in OPEN_EXCLUDED
        if open_:
            if o.stage in pipeline:
                pipeline[o.stage] += 1
            if pstage == "advance":
                cards["advance"].append(row)
            elif pstage == "second":
                cards["second"].append(row)
            if o.stage == "production":
                cards["printing"].append(row)
            if o.stage == "dispatch" and o.stage_status in ON_THE_WAY:
                cards["dispatch"].append(row)
            elif pstage == "full" and o.stage in ("packaging", "dispatch"):
                cards["paid_waiting"].append(row)
        if o.stage == "completed":
            done = o.completed_at or o.delivered_at
            if done is not None and start <= local_date(done) <= end:
                cards["delivered"].append(row)
        if o.stage == "sales" and o.stage_status == "draft":
            continue  # v2.81 (Boss, 20 Dec 2026): a returned order still counts until it is cancelled; drafts don't
        if in_month(o):
            cards["month"].append(row)
            total = Decimal(str(o.amount_total)) if o.amount_total is not None else ZERO
            mix[pstage]["count"] += 1
            mix[pstage]["value"] += total
            mix[pstage]["received"] += received
            month_value += total
            month_received += received
            sp = people.setdefault(o.salesperson_id, {"id": o.salesperson_id,
                                                      "name": o.salesperson.full_name if o.salesperson else "—",
                                                      "orders": 0, "value": ZERO, "received": ZERO})
            sp["orders"] += 1
            sp["value"] += total
            sp["received"] += received

    # every active salesperson appears, even with 0 orders this month
    for u in base.people_with_role(db, "salesperson"):
        people.setdefault(u.id, {"id": u.id, "name": u.full_name, "orders": 0, "value": ZERO, "received": ZERO})
    # v2.48 (Boss, 5 Dec 2026): money each salesperson actually collected in the month — VERIFIED payments paid in
    # the month (by payment date), on any order (not cancelled), split by advance / 2nd / final; "extra" only in total.
    pq = (select(OrderPayment.checkpoint, OrderPayment.amount, SalesOrder.salesperson_id)
          .join(SalesOrder, SalesOrder.id == OrderPayment.order_id)
          .where(OrderPayment.status == "verified", OrderPayment.paid_on >= start, OrderPayment.paid_on <= end,
                 SalesOrder.stage != "cancelled", SalesOrder.order_type == "printing"))  # v2.54
    if not include_old:
        pq = pq.where(SalesOrder.is_old.is_(False))
    for r in people.values():
        r.update(advance=ZERO, second=ZERO, final=ZERO, extra=ZERO, collected=ZERO)
    for cp, amount, sp_id in db.execute(pq).all():
        if sp_id is None:
            continue
        if sp_id not in people:
            u = db.get(User, sp_id)
            people[sp_id] = {"id": sp_id, "name": u.full_name if u else "—", "orders": 0, "value": ZERO, "received": ZERO,
                             "advance": ZERO, "second": ZERO, "final": ZERO, "extra": ZERO, "collected": ZERO}
        key = cp if cp in ("advance", "second", "final") else "extra"
        people[sp_id][key] += amount
        people[sp_id]["collected"] += amount
    board = sorted(people.values(), key=lambda r: (-r["orders"], -r["value"], r["name"].lower()))
    for u in base.people_with_role(db, "designer"):
        designers.setdefault(u.id, {"id": u.id, "name": u.full_name, "approved": 0, "open": 0, "proofs": 0, "jobs": 0})
    design_board = sorted(designers.values(), key=lambda r: (-r["approved"], r["open"], r["name"].lower()))
    for r in cards.values():
        r.sort(key=lambda x: x["order_date"], reverse=True)
    return {
        "month": start.strftime("%Y-%m"), "month_label": _period_label(start, end),
        "start": start.isoformat(), "end": end.isoformat(), "include_old": include_old,
        "cards": [{"key": k, "label": v, "count": len(cards[k]), "orders": cards[k][:300]} for k, v in CARDS.items()],
        "pipeline": [{"stage": s, "label": base.STAGES.get(s, s), "count": pipeline[s]} for s in PIPELINE],
        "payment_mix": [{"key": k, "count": v["count"], "value": str(v["value"]), "received": str(v["received"])}
                        for k, v in mix.items()],
        "money": {"value": str(month_value), "received": str(month_received),
                  "balance": str(max(month_value - month_received, ZERO))},
        "salespeople": [{**r, **{k: str(r[k]) for k in ("value", "received", "advance", "second", "final", "extra",
                                                          "collected")}} for r in board],
        "designers": [{**r, "avg_proofs": round(r["proofs"] / r["jobs"], 1) if r["jobs"] else None}
                      for r in design_board],
    }
