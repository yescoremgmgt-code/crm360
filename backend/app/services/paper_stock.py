"""v2.33: paper stock held at vendors (agreed with the Boss, 30 Nov 2026).

- We send our paper to vendors in advance. Each vendor's balance per paper type = sent in − returned ± adjustments −
  used for orders.
- Vendors have no CRM login: the Boss and people with the Paper work role enter everything.
- The order's Paper Arrangement step needs only Paper type + Quantity; the quantity is taken from the stock of the
  vendor selected in that step, automatically. Editing the step corrects the stock; skipping the step or cancelling
  the order puts the paper back.
- No unit for now: quantities are plain numbers.
- Stock may go below zero; when it does, the Boss and the Paper team are told.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import PaperStockMove, PaperType, SalesOrder, User, Vendor
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

KINDS = {"in": "Paper sent to vendor", "return": "Returned from vendor", "adjust": "Adjustment", "used": "Used for order"}
MAX_QTY = Decimal("100000000")


def is_boss(u: User) -> bool:
    return u.role == UserRole.ADMIN.value


def can_manage(u: User) -> bool:
    """Add stock, returns and adjustments; manage paper types: the Boss and the Paper team."""
    from app.services import orders as base

    return is_boss(u) or base.has_role(u, "paper")


def _require(u: User) -> None:
    if not can_manage(u):
        raise ForbiddenError("Paper stock is for the Boss and the Paper team.")


def _today() -> date:
    from app.services.order_production import base_today

    return base_today()


def qty_of(v, *, field: str = "qty", allow_negative: bool = False) -> Decimal:
    try:
        q = Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, AttributeError, ValueError):
        raise ServiceError("Write the quantity as a number.", field=field) from None
    if not q.is_finite():
        raise ServiceError("Write the quantity as a number.", field=field)
    q = q.quantize(Decimal("0.01"))
    if abs(q) >= MAX_QTY:
        raise ServiceError("That quantity is too large.", field=field)
    if q == 0 or (q < 0 and not allow_negative):
        raise ServiceError("The quantity must be more than 0.", field=field)
    return q


def fmt(q: Decimal | float | int | None) -> str:
    if q is None:
        return "—"
    q = Decimal(q)
    s = f"{q:,.2f}".rstrip("0").rstrip(".")
    return s


# ----------------------------------------------------------------------------- paper types

def type_out(t: PaperType) -> dict:
    return {"id": t.id, "name": t.name, "is_active": t.is_active}


def list_types(db: Session, *, include_inactive: bool = False) -> list[dict]:
    stmt = select(PaperType)
    if not include_inactive:
        stmt = stmt.where(PaperType.is_active.is_(True))
    return [type_out(t) for t in db.scalars(stmt.order_by(func.lower(PaperType.name)))]


def _clean_name(name: str) -> str:
    n = " ".join(str(name or "").split())[:120]
    if len(n) < 2:
        raise ServiceError("Write the paper name, e.g. Art Card 300 GSM 20x30.", field="name")
    return n


def save_type(db: Session, user: User, type_id: int | None, name: str | None, is_active: bool | None, *,
              ip: str | None) -> PaperType:
    _require(user)
    t = db.get(PaperType, type_id) if type_id else None
    if type_id and t is None:
        raise NotFoundError("Paper type not found.")
    if t is None or name is not None:
        n = _clean_name(name or "")
        clash = db.scalars(select(PaperType).where(func.lower(PaperType.name) == n.lower(),
                                                   PaperType.id != (t.id if t else 0))).first()
        if clash:
            raise ServiceError(f"\"{clash.name}\" is already in the list.", field="name")
    if t is None:
        t = PaperType(name=n, created_by_id=user.id)
        db.add(t)
    else:
        if name is not None:
            t.name = n
        if is_active is not None:
            t.is_active = is_active
    db.flush()
    log_activity(db, actor_id=user.id, action="paper.type_saved", entity_type="paper_type", entity_id=t.id,
                 details={"name": t.name, "active": t.is_active}, ip_address=ip)
    return t


# ----------------------------------------------------------------------------- balances

def _signed():
    return case((PaperStockMove.kind.in_(("in", "adjust")), PaperStockMove.qty), else_=-PaperStockMove.qty)


def balance(db: Session, vendor_id: int, paper_type_id: int, *, exclude_order_id: int | None = None) -> Decimal:
    stmt = select(func.coalesce(func.sum(_signed()), 0)).where(
        PaperStockMove.vendor_id == vendor_id, PaperStockMove.paper_type_id == paper_type_id)
    if exclude_order_id:
        stmt = stmt.where((PaperStockMove.order_id.is_(None)) | (PaperStockMove.order_id != exclude_order_id))
    return Decimal(db.scalar(stmt) or 0)


def overview(db: Session, user: User) -> dict:
    """Every vendor holding (or owing) paper, with its balance per paper type."""
    _require(user)
    rows = db.execute(
        select(PaperStockMove.vendor_id, PaperStockMove.paper_type_id, func.sum(_signed()),
               func.max(PaperStockMove.moved_on))
        .group_by(PaperStockMove.vendor_id, PaperStockMove.paper_type_id)).all()
    vendors = {v.id: v for v in db.scalars(select(Vendor).where(Vendor.id.in_({r[0] for r in rows})))} if rows else {}
    types = {t.id: t for t in db.scalars(select(PaperType))}
    out: dict[int, dict] = {}
    for vid, tid, bal, last in rows:
        v = vendors.get(vid)
        if v is None:
            continue
        e = out.setdefault(vid, {"vendor_id": vid, "vendor_name": v.name, "items": [], "negative": False})
        bal = Decimal(bal or 0)
        e["items"].append({"paper_type_id": tid, "paper_type": types[tid].name if tid in types else "?",
                           "balance": float(bal), "balance_text": fmt(bal), "last_move": last})
        e["negative"] = e["negative"] or bal < 0
    for e in out.values():
        e["items"].sort(key=lambda x: x["paper_type"].lower())
    return {"vendors": sorted(out.values(), key=lambda x: x["vendor_name"].lower()), "types": list_types(db),
            "kinds": KINDS}


def move_out(m: PaperStockMove) -> dict:
    sign = 1 if m.kind in ("in",) or (m.kind == "adjust") else -1
    return {"id": m.id, "kind": m.kind, "kind_label": KINDS[m.kind], "qty": float(m.qty), "change": float(m.qty * sign),
            "change_text": ("+" if m.qty * sign > 0 else "") + fmt(m.qty * sign),
            "paper_type_id": m.paper_type_id, "paper_type": m.paper_type.name if m.paper_type else "?",
            "vendor_id": m.vendor_id, "vendor_name": m.vendor.name if m.vendor else "?",
            "order": {"id": m.order.id, "code": m.order.order_code, "customer_name": m.order.customer_name}
            if m.order else None,
            "moved_on": m.moved_on, "note": m.note, "by": m.created_by.full_name if m.created_by else None,
            "editable": m.kind != "used"}


def ledger(db: Session, user: User, vendor_id: int, *, paper_type_id: int | None = None) -> dict:
    _require(user)
    v = db.get(Vendor, vendor_id)
    if v is None:
        raise NotFoundError("Vendor not found.")
    stmt = (select(PaperStockMove).options(selectinload(PaperStockMove.paper_type), selectinload(PaperStockMove.order),
                                           selectinload(PaperStockMove.created_by), selectinload(PaperStockMove.vendor))
            .where(PaperStockMove.vendor_id == v.id))
    if paper_type_id:
        stmt = stmt.where(PaperStockMove.paper_type_id == paper_type_id)
    moves = list(db.scalars(stmt.order_by(PaperStockMove.moved_on, PaperStockMove.id)))
    running: dict[int, Decimal] = {}
    out = []
    for m in moves:
        o = move_out(m)
        running[m.paper_type_id] = running.get(m.paper_type_id, Decimal(0)) + Decimal(str(o["change"]))
        o["balance_after"] = float(running[m.paper_type_id])
        o["balance_after_text"] = fmt(running[m.paper_type_id])
        out.append(o)
    out.reverse()  # newest first
    return {"vendor": {"id": v.id, "name": v.name, "phone": v.phone},
            "balances": [{"paper_type_id": tid, "balance": float(b), "balance_text": fmt(b)} for tid, b in running.items()],
            "moves": out}


def usage(db: Session, user: User, *, start: date, end: date, vendor_id: int | None = None,
          paper_type_id: int | None = None) -> dict:
    """Paper used for orders in a period, with totals per vendor and paper type."""
    _require(user)
    stmt = (select(PaperStockMove).options(selectinload(PaperStockMove.paper_type), selectinload(PaperStockMove.order),
                                           selectinload(PaperStockMove.vendor), selectinload(PaperStockMove.created_by))
            .where(PaperStockMove.kind == "used", PaperStockMove.moved_on >= start, PaperStockMove.moved_on <= end))
    if vendor_id:
        stmt = stmt.where(PaperStockMove.vendor_id == vendor_id)
    if paper_type_id:
        stmt = stmt.where(PaperStockMove.paper_type_id == paper_type_id)
    rows = list(db.scalars(stmt.order_by(PaperStockMove.moved_on.desc(), PaperStockMove.id.desc()).limit(2000)))
    totals: dict[tuple[str, str], Decimal] = {}
    for m in rows:
        k = (m.vendor.name if m.vendor else "?", m.paper_type.name if m.paper_type else "?")
        totals[k] = totals.get(k, Decimal(0)) + m.qty
    return {"start": start, "end": end, "moves": [move_out(m) for m in rows],
            "totals": [{"vendor_name": k[0], "paper_type": k[1], "qty": float(q), "qty_text": fmt(q)}
                       for k, q in sorted(totals.items(), key=lambda x: (x[0][0].lower(), x[0][1].lower()))]}


# ----------------------------------------------------------------------------- manual moves (in / return / adjust)

def _vendor(db: Session, vendor_id: int) -> Vendor:
    v = db.get(Vendor, vendor_id)
    if v is None or not v.is_active:
        raise ServiceError("Choose an active vendor.", field="vendor_id")
    return v


def _ptype(db: Session, type_id: int) -> PaperType:
    t = db.get(PaperType, type_id)
    if t is None or not t.is_active:
        raise ServiceError("Choose a paper type from the list.", field="paper_type_id")
    return t


def _day(d: date | None) -> date:
    t = _today()
    d = d or t
    if d > t:
        raise ServiceError("The date can't be in the future.", field="moved_on")
    if (t - d).days > 730:
        raise ServiceError("The date is more than 2 years ago.", field="moved_on")
    return d


def add_move(db: Session, user: User, values: dict, *, ip: str | None) -> PaperStockMove:
    _require(user)
    kind = values.get("kind")
    if kind not in ("in", "return", "adjust"):
        raise ServiceError("Choose what happened: paper sent, returned, or adjustment.", field="kind")
    v, t = _vendor(db, int(values.get("vendor_id") or 0)), _ptype(db, int(values.get("paper_type_id") or 0))
    q = qty_of(values.get("qty"), allow_negative=kind == "adjust")
    note = (values.get("note") or "").strip()[:500] or None
    if kind == "adjust" and not note:
        raise ServiceError("Write the reason for the adjustment (e.g. counted at the vendor on 30 Nov).", field="note")
    m = PaperStockMove(vendor_id=v.id, paper_type_id=t.id, kind=kind, qty=q, moved_on=_day(values.get("moved_on")),
                       note=note, created_by_id=user.id)
    db.add(m)
    db.flush()
    log_activity(db, actor_id=user.id, action=f"paper.{kind}", entity_type="vendor", entity_id=v.id,
                 details={"paper": t.name, "qty": str(q), "date": m.moved_on.isoformat(), "note": note}, ip_address=ip)
    _warn_if_negative(db, user, v, t, None)
    return m


def edit_move(db: Session, user: User, move_id: int, values: dict, *, ip: str | None) -> PaperStockMove:
    _require(user)
    m = db.get(PaperStockMove, move_id)
    if m is None:
        raise NotFoundError("Entry not found.")
    if m.kind == "used":
        raise ServiceError("Paper used for an order is changed in that order's Paper Arrangement step.")
    before = {"qty": str(m.qty), "date": m.moved_on.isoformat(), "note": m.note}
    if values.get("qty") is not None:
        m.qty = qty_of(values["qty"], allow_negative=m.kind == "adjust")
    if values.get("moved_on") is not None:
        m.moved_on = _day(values["moved_on"])
    if "note" in values:
        m.note = (values.get("note") or "").strip()[:500] or None
        if m.kind == "adjust" and not m.note:
            raise ServiceError("Write the reason for the adjustment.", field="note")
    db.flush()
    log_activity(db, actor_id=user.id, action="paper.move_edited", entity_type="vendor", entity_id=m.vendor_id,
                 details={"move_id": m.id, "kind": m.kind, "before": before,
                          "after": {"qty": str(m.qty), "date": m.moved_on.isoformat(), "note": m.note}}, ip_address=ip)
    return m


def delete_move(db: Session, user: User, move_id: int, *, ip: str | None) -> None:
    _require(user)
    m = db.get(PaperStockMove, move_id)
    if m is None:
        raise NotFoundError("Entry not found.")
    if m.kind == "used":
        raise ServiceError("Paper used for an order is changed in that order's Paper Arrangement step.")
    log_activity(db, actor_id=user.id, action="paper.move_deleted", entity_type="vendor", entity_id=m.vendor_id,
                 details={"kind": m.kind, "qty": str(m.qty), "paper_type_id": m.paper_type_id,
                          "date": m.moved_on.isoformat(), "note": m.note}, ip_address=ip)
    db.delete(m)
    db.flush()


# ----------------------------------------------------------------------------- the order's Paper Arrangement step

def order_use(db: Session, o: SalesOrder) -> PaperStockMove | None:
    return db.scalars(select(PaperStockMove).where(PaperStockMove.order_id == o.id, PaperStockMove.kind == "used")).first()


def sync_order(db: Session, user: User, o: SalesOrder, *, vendor_id: int | None, paper_type_id: int | None,
               qty: Decimal | None, active: bool) -> tuple[str | None, str | None]:
    """Make the order's single 'used' entry match its Paper Arrangement step.

    Returns (old, new) descriptions for the order timeline, or (None, None) when nothing changed.
    """
    m = order_use(db, o)
    old = f"{fmt(m.qty)} of {m.paper_type.name} at {m.vendor.name}" if m else None
    if not active or not (vendor_id and paper_type_id and qty):
        if m is None:
            return None, None
        db.delete(m)
        db.flush()
        return old, "nothing taken from stock"
    # a newly picked paper type is checked (active) where it's picked; here a hidden type already in use is fine
    v, t = db.get(Vendor, vendor_id), db.get(PaperType, paper_type_id)
    if t is None:
        raise ServiceError("Choose a paper type from the list.", field="paper_type_id")
    if v is None:
        raise ServiceError("Choose the vendor in this step first.", field="vendor_id")
    if m is None:
        m = PaperStockMove(vendor_id=v.id, paper_type_id=t.id, kind="used", qty=qty, order_id=o.id, moved_on=_today(),
                           note=f"{o.order_code} · {o.customer_name}"[:500], created_by_id=user.id)
        db.add(m)
    elif (m.vendor_id, m.paper_type_id, m.qty) == (v.id, t.id, qty):
        return None, None
    else:
        m.vendor_id, m.paper_type_id, m.qty, m.created_by_id = v.id, t.id, qty, user.id
    db.flush()
    db.refresh(m)
    _warn_if_negative(db, user, v, t, o)
    return old, f"{fmt(qty)} of {t.name} at {v.name}"


def release_order(db: Session, user: User, o: SalesOrder) -> None:
    """Order cancelled: its paper goes back into the vendor's stock."""
    m = order_use(db, o)
    if m is not None:
        from app.services import orders as base

        base._event(db, o, user, "order.process", remarks="Order cancelled — paper put back into the vendor's stock.",
                    ip=None, changes=[{"field": "paper_stock", "label": "Paper taken from stock",
                                       "old": f"{fmt(m.qty)} of {m.paper_type.name} at {m.vendor.name}", "new": "none"}],
                    details={"process": "paper", "label": "Paper arrangement", "status": "Cancelled"})
        db.delete(m)
        db.flush()


def _warn_if_negative(db: Session, user: User, v: Vendor, t: PaperType, o: SalesOrder | None) -> None:
    bal = balance(db, v.id, t.id)
    if bal >= 0:
        return
    from app.services import orders as base
    from app.services.notifications import notify

    ids = {u.id for u in base.people_with_role(db, "paper")}
    ids |= set(db.scalars(select(User.id).where(User.role == UserRole.ADMIN.value, User.is_active.is_(True))))
    ids.discard(user.id)
    if not ids:
        return
    bosses = set(db.scalars(select(User.id).where(User.role == UserRole.ADMIN.value)))
    for uid in ids:
        notify(db, [uid], type="paper.negative", title=f"Paper stock below zero at {v.name}",
               body=f"{t.name}: {fmt(bal)}" + (f" after {o.order_code} ({o.customer_name})" if o else "")
                    + ". Send paper or correct the stock.", actor_id=user.id,
               link=f"/{'admin' if uid in bosses else 'employee'}/paper-stock?vendor={v.id}", tag=f"paper:{v.id}:{t.id}")


def step_info(db: Session, o: SalesOrder, vendor_id: int | None, paper_type_id: int | None) -> dict | None:
    """For the Paper Arrangement form: the vendor's stock of this paper, not counting this order."""
    if not vendor_id or not paper_type_id:
        return None
    return {"available": float(balance(db, vendor_id, paper_type_id, exclude_order_id=o.id))}
