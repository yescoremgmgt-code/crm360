"""v2.7: view-only design previews, the vendors board and the designers board.

Design previews
- The salesperson sees the design (customer-approved version, else the latest one) on their dashboard while the
  order waits for their review; Lallan Sir (management / plate) sees it while it waits at the plate step.
- The picture is served inline, never as an attachment, with no-store caching; the browser draws it on a canvas
  with the viewer's name and the order code across it. A screenshot is still possible: this deters casual copying,
  it can't stop a determined person.
- Downloading the design file itself is limited to the people who work on it: the Boss, the order's designer,
  whoever uploaded it, and the plate / production teams. A salesperson can only view it.

Boards (management and the Boss)
- Vendors: every active vendor with their open jobs (plate + production steps) and when each is due back
  (the "Expected back on" date, else the order's delivery date).
- Designers: every designer with their open design jobs and the dates that matter.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import OrderDesignVersion, OrderEvent, OrderFile, OrderProcess, SalesOrder, User, Vendor
from app.services import order_production as prod
from app.services import orders as base
from app.services.errors import ForbiddenError, NotFoundError
from app.services.order_design import items_of
from app.services.order_parts import job_product, job_quantity

PREVIEW_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif", "application/pdf"}
DESIGN_STAGES = ("design", "designing")
# v2.59: "Approved" tab — the client approved the design; shown until the plate process is done (production)
APPROVED_STAGES = ("sales_review", "plate")
OPEN_PRODUCTION = ("plate", "production")


def today() -> date:
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


# ----------------------------------------------------------------------------- who can do what

def can_see_boards(user: User) -> bool:
    return base.is_admin(user) or base.has_role(user, "management")


def is_design_file(db: Session, f: OrderFile) -> bool:
    if f.category == "design_proof":
        return True
    return db.scalar(select(OrderDesignVersion.id).where(OrderDesignVersion.file_id == f.id).limit(1)) is not None


def can_download_design(user: User, o: SalesOrder, f: OrderFile) -> bool:
    return (base.is_admin(user) or o.designer_id == user.id or f.uploaded_by_id == user.id
            or prod.is_production_member(user) or base.has_role(user, "plate"))


def can_download(db: Session, user: User, o: SalesOrder, f: OrderFile) -> bool:
    return not is_design_file(db, f) or can_download_design(user, o, f)


# ----------------------------------------------------------------------------- design previews

def design_version(db: Session, o: SalesOrder) -> OrderDesignVersion | None:
    """The customer-approved version, else the latest one sent."""
    ids = [o.id] + ([o.parent_id] if o.parent_id else [])  # v2.108: a part's approved proof is on its main order
    stmt = select(OrderDesignVersion).options(selectinload(OrderDesignVersion.file)).where(OrderDesignVersion.order_id.in_(ids))
    if o.approved_version_id:
        v = db.scalar(stmt.where(OrderDesignVersion.id == o.approved_version_id))
        if v:
            return v
    return db.scalar(stmt.order_by(OrderDesignVersion.version_no.desc()).limit(1))


def preview_file(db: Session, user: User, order_id: int, version_id: int | None = None, file_id: int | None = None):
    """The design to show (view-only). v2.36: file_id picks one of the proof's files (default: its first)."""
    o = base.get_order(db, user, order_id)  # anyone who can open the order can view its design
    if version_id:
        v = db.scalar(select(OrderDesignVersion).options(selectinload(OrderDesignVersion.file))
                      .where(OrderDesignVersion.id == version_id,
                             OrderDesignVersion.order_id.in_([o.id] + ([o.parent_id] if o.parent_id else []))))
    else:
        v = design_version(db, o)
    if v is None or v.file is None or v.file.deleted_at is not None:
        raise NotFoundError("No design has been sent for this order yet.")
    f = v.file
    if file_id and file_id != v.file_id:
        f = next((x.file for x in v.files if x.file_id == file_id), None)
        if f is None or f.deleted_at is not None:
            raise NotFoundError("That file isn't part of this design.")
    if f.content_type not in PREVIEW_TYPES:
        raise NotFoundError("This design file type can't be shown as a preview.")
    path = base.order_dir(f.order_id) / f.stored_filename  # v2.108: may be the main order's folder
    if not path.is_file():
        raise NotFoundError("The design file is missing from storage.")
    return o, f, path


def _proof_for(o: SalesOrder, v: OrderDesignVersion | None) -> str | None:
    from app.services.order_design import item_label, items_of

    its = items_of(o)  # v2.108: products still worked on here
    if v is None or len(its) < 2:
        return None
    ids = v.item_ids or [it.id for it in its]
    return ", ".join(item_label(it) for it in its if it.id in ids) or None


def _card(o: SalesOrder, v: OrderDesignVersion | None, why: str) -> dict:
    return {
        "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name,
        "customer_company": o.customer_company, "product": job_product(o), "quantity": job_quantity(o), "unit": o.unit,
        "delivery_date": o.delivery_date, "stage": o.stage, "stage_label": base.STAGES.get(o.stage, o.stage),
        "why": why, "designer": o.designer.full_name if o.designer else None,
        "version_id": v.id if v else None, "version_no": v.version_no if v else None,
        "content_type": v.file.content_type if v and v.file else None,
        "previewable": bool(v and v.file and v.file.content_type in PREVIEW_TYPES),
        "is_pdf": bool(v and v.file and v.file.content_type == "application/pdf"),
        "approved_by_customer": bool(v and v.result == "approved"),
        "sent_at": v.sent_at if v else None,
    }


def review_boxes(db: Session, user: User) -> list[dict]:
    """Designs waiting for this person: salesperson review, then the plate step (management / plate)."""
    conds = []
    if base.is_admin(user):
        conds.append(SalesOrder.stage.in_(("sales_review", "plate")))
    else:
        conds.append((SalesOrder.stage == "sales_review") & (SalesOrder.salesperson_id == user.id))
        if base.has_role(user, "management") or base.has_role(user, "plate"):
            conds.append(SalesOrder.stage == "plate")
    rows = db.scalars(select(SalesOrder).options(selectinload(SalesOrder.designer)).where(or_(*conds))
                      .order_by(SalesOrder.delivery_date.asc().nulls_last(), SalesOrder.id).limit(40)).all()
    out = []
    for o in rows:
        why = "Check the design and approve it for plate" if o.stage == "sales_review" else "Approved by sales — ready for plate"
        out.append(_card(o, design_version(db, o), why))
    return out


# ----------------------------------------------------------------------------- vendors board

def _main_code(o: SalesOrder) -> str | None:
    """v2.111: "Part of SO-0341" — the main order's code for a part (it is the part's code without "-N")."""
    if o.parent_id is None or not o.order_code or "-" not in o.order_code[3:]:
        return None
    return o.order_code.rsplit("-", 1)[0]


def _job(o: SalesOrder, *, step: str, status: str, sent_on: date | None, expected: date | None,
         version_id: int | None, t: date, gate=None, backdated: bool = False) -> dict:
    due = expected or o.delivery_date
    # v2.32: no overdue mark while order warnings are paused, for old orders, or for jobs whose sent date was
    # entered more than 3 days late (old jobs); after a resume, only due dates that pass after it count
    warn = not (o.is_old or backdated) and (gate is None or not gate.paused)
    overdue = warn and (gate.due_counts(due, t) if gate is not None else bool(due and due < t))
    return {
        # v2.111: one product per job — a part shows only its own product, the main order only what it still has
        "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name, "product": job_product(o),
        "quantity": job_quantity(o), "unit": o.unit, "step": step, "status": status, "sent_on": sent_on,
        "part_of": _main_code(o),
        "days_at_vendor": (t - sent_on).days if sent_on and sent_on <= t else None,
        "due": due, "due_source": "expected" if expected else ("delivery" if due else None),
        "overdue": bool(overdue), "due_today": bool(warn and due and due == t), "version_id": version_id,
        "old_job": bool(o.is_old or backdated),
    }


def vendors_board(db: Session, user: User) -> dict:
    if not can_see_boards(user):
        raise ForbiddenError("Only management and the Boss can see the vendors board.")
    from app.services.order_warnings import gate as warning_gate

    t = today()
    g = warning_gate(db)
    vendors = list(db.scalars(select(Vendor).where(Vendor.is_active.is_(True)).order_by(Vendor.name)))
    jobs: dict[int, list[dict]] = {v.id: [] for v in vendors}
    unknown: list[dict] = []
    versions: dict[int, int | None] = {}

    def ver(o: SalesOrder) -> int | None:
        if o.id not in versions:
            v = design_version(db, o)
            versions[o.id] = v.id if v and v.file and v.file.content_type in PREVIEW_TYPES else None
        return versions[o.id]

    # Plate jobs still at the plate step.
    for o in db.scalars(select(SalesOrder).where(SalesOrder.stage == "plate", SalesOrder.plate_vendor_id.is_not(None))):
        j = _job(o, step="Plate", status=prod.PLATE_STATUSES.get(o.plate_status or "pending", "Pending"),
                 sent_on=o.plate_vendor_sent_on, expected=None, version_id=ver(o), t=t, gate=g,
                 backdated=o.plate_sent_backdated)
        jobs.setdefault(o.plate_vendor_id, unknown).append(j)
    # Production steps with a vendor that aren't finished.
    rows = db.execute(
        select(OrderProcess, SalesOrder).join(SalesOrder, SalesOrder.id == OrderProcess.order_id)
        .where(SalesOrder.stage.in_(OPEN_PRODUCTION), OrderProcess.vendor_id.is_not(None))
    ).all()
    for p, o in rows:
        if prod.is_finished(p):
            continue
        spec = prod.PROCESSES[p.process]
        j = _job(o, step=spec["label"], status=prod.status_label(p.process, p.status), sent_on=p.sent_on,
                 expected=p.expected_on, version_id=ver(o), t=t, gate=g, backdated=p.sent_backdated)
        jobs.setdefault(p.vendor_id, unknown).append(j)

    out = []
    for v in vendors:
        js = sorted(jobs.get(v.id, []), key=lambda j: (j["due"] or date.max, j["order_code"]))
        out.append({"id": v.id, "name": v.name, "contact": " · ".join(x for x in (v.contact_person, v.phone) if x) or None,
                    "services": [base.VENDOR_SERVICES.get(s, s) for s in (v.services or [])],
                    "jobs": js, "open": len(js), "overdue": sum(1 for j in js if j["overdue"])})
    out.sort(key=lambda r: (-r["overdue"], -r["open"], r["name"].lower()))
    return {"today": t, "vendors": out, "warnings_paused": g.paused,
            "totals": {"vendors": len(out), "busy": sum(1 for r in out if r["open"]),
                       "jobs": sum(r["open"] for r in out), "overdue": sum(r["overdue"] for r in out)}}


# ----------------------------------------------------------------------------- designers board

def designers_board(db: Session, user: User, *, mine: bool = False) -> dict:
    """The Designers board. v2.55: mine=True is a designer's own board ("My Board") — only their own card."""
    if mine:
        if not base.has_role(user, "designer"):
            raise ForbiddenError("My Board is for designers.")
    elif not (can_see_boards(user) or base.is_design_incharge(user)):  # v2.52: + Designer In-charge
        raise ForbiddenError("Only management and the Boss can see the designers board.")
    t = today()
    from app.services.order_warnings import gate as warning_gate

    g = warning_gate(db)
    designers = [user] if mine else base.people_with_role(db, "designer")
    ids = [d.id for d in designers]
    # v2.24: once the customer approves, the designer's job is complete — sales review isn't their open work
    # v2.90: plate-stage orders are on the Plates board now, so the design board shows design + sales review
    q = select(SalesOrder).where(SalesOrder.stage.in_(DESIGN_STAGES + ("sales_review",)), SalesOrder.designer_id.is_not(None))
    if mine:
        q = q.where(SalesOrder.designer_id == user.id)
    orders = list(db.scalars(q))
    by: dict[int, list[dict]] = {i: [] for i in ids}
    extra: dict[int, User] = {}
    from app.services import order_inactive as inactive

    who = {o.inactive_by_id for o in orders if o.inactive_by_id}
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(who)))} if who else {}
    for o in orders:
        v = design_version(db, o)
        job = {
            "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name, "product": job_product(o),
            # v2.19: the board shows customer, order amount and the advance typed in the order
            "amount": str(o.amount_total) if o.amount_total is not None else None,
            "advance": str(o.advance) if o.advance is not None else None,
            "quantity": o.quantity, "unit": o.unit, "stage": o.stage, "stage_label": base.STAGES.get(o.stage, o.stage),
            "status_label": base.status_label(o.stage, o.stage_status),
            "assigned_at": o.designer_assigned_at, "call_due_at": o.call_due_at, "first_call_at": o.first_call_at,
            "delivery_date": o.delivery_date, "versions_sent": v.version_no if v else 0,
            "rejections": o.design_rejections,
            # v2.28: which product(s) the latest proof is for, and how many products are approved
            "design_for": _proof_for(o, v),
            "products_approved": sum(1 for it in items_of(o) if it.design is not None and it.design.status == "approved"),
            "products": len(items_of(o)),
            "version_id": v.id if v and v.file and v.file.content_type in PREVIEW_TYPES else None,
            "overdue": bool(o.stage in DESIGN_STAGES and not o.is_old and o.inactive_at is None
                            and g.due_counts(o.delivery_date, t)),  # v2.32 / v2.51 (design jobs only)
            # v2.59: approved by the client — in sales review or at plate
            "approved": o.stage in APPROVED_STAGES,
            "plate_label": (({prod.AWAITING_APPROVAL: "Awaiting Lallan Sir's approval",
                              prod.FINAL_NEEDED: "Final copy needed",  # v2.76
                              prod.FINAL_REVIEW: "Final copy with Lallan Sir",
                              prod.READY_TO_SEND: "Ready to send plate"}.get(o.stage_status)
                             or prod.PLATE_STATUSES.get(o.plate_status or "pending", "Pending")) if o.stage == "plate" else None),
            "approved_at": o.design_approved_at,
            # v2.51: inactive (client not responding)
            "inactive": o.inactive_at is not None, "inactive_at": o.inactive_at, "inactive_reason": o.inactive_reason,
            "inactive_auto": o.inactive_at is not None and o.inactive_by_id is None,
            "inactive_by": (names.get(o.inactive_by_id) if o.inactive_by_id else None),
            "inactive_days": ((t - o.inactive_at.astimezone(inactive.IST).date()).days if o.inactive_at else None),
            "waiting_on": "Sales review" if o.stage == "sales_review" else (
                "Customer" if o.stage_status == "sent_for_approval" else "Designer"),
        }
        if o.designer_id not in by:
            by[o.designer_id] = []
            u = db.get(User, o.designer_id)
            if u:
                extra[u.id] = u
        by[o.designer_id].append(job)
    people = designers + list(extra.values())
    out = []
    for d in people:
        js = sorted(by.get(d.id, []), key=lambda j: (j["delivery_date"] or date.max, j["order_code"]))
        out.append({"id": d.id, "name": d.full_name, "jobs": js,
                    "active": sum(1 for j in js if j["stage"] in DESIGN_STAGES and not j["inactive"]),
                    "inactive": sum(1 for j in js if j["inactive"]),  # v2.51
                    "approved": sum(1 for j in js if j["approved"]),  # v2.59
                    "overdue": sum(1 for j in js if j["overdue"]), "is_designer": d.id in ids})
    out.sort(key=lambda r: (-r["overdue"], -r["active"], r["name"].lower()))
    return {"today": t, "designers": out,
            "can_manage": base.manages_designers(user) and not mine,  # v2.51 / v2.52 in-charge: mark inactive / active
            "mine": mine, "can_mark_own": mine,  # v2.55: a designer marks their own jobs inactive / active
            "totals": {"designers": len(designers), "jobs": sum(r["active"] for r in out),
                       "inactive": sum(r["inactive"] for r in out),
                       "approved": sum(r["approved"] for r in out),  # v2.59
                       "overdue": sum(r["overdue"] for r in out)}}


# ----------------------------------------------------------------------------- v2.90 Plates board

PLATE_STEPS = [
    ("final_needed", "Final copy needed"),
    ("sent_back", "Sent back"),
    ("with_lallan", "With Lallan Sir"),
    ("ready_to_send", "Ready to send plate"),
    ("in_process", "Plate in process"),
    ("plate_sent", "Plate sent"),
]


def _plate_step(o: SalesOrder, last_fc: str | None) -> str:
    st = o.stage_status
    if st == prod.FINAL_NEEDED:
        return "sent_back" if last_fc == "order.final_copy_sent_back" else "final_needed"
    if st in (prod.FINAL_REVIEW, prod.AWAITING_APPROVAL):
        return "with_lallan"
    if st == prod.READY_TO_SEND:
        return "ready_to_send"
    ps = o.plate_status or "pending"
    return {"in_process": "in_process", "sent": "plate_sent"}.get(ps, "ready_to_send")


def plates_board(db: Session, user: User, *, mine: bool = False) -> dict:
    """v2.90 (Boss, 25 Dec 2026): plate-stage orders (after sales review / 2nd payment), per designer and per step.
    mine=True: a designer's own orders ("My Plates"). The actions stay on the order (same process)."""
    from app.services import plate_team

    if mine:
        if not (base.has_role(user, "designer") or plate_team.is_plate_designer(user)):
            raise ForbiddenError("My Plates is for plate designers.")
    elif not (can_see_boards(user) or base.is_design_incharge(user) or prod.plate_approver(user)
              or plate_team.is_plate_designer(user)):  # v2.97: plate designers see every board
        raise ForbiddenError("Only plate designers, management, the Designer In-charge and the Boss can see the Plates board.")
    q = select(SalesOrder).where(SalesOrder.stage == "plate")
    if mine:
        q = q.where(func.coalesce(SalesOrder.plate_designer_id, SalesOrder.designer_id) == user.id)
    orders = list(db.scalars(q.order_by(SalesOrder.stage_entered_at.asc().nulls_last(), SalesOrder.id)))
    ids = [o.id for o in orders]
    last_fc: dict[int, tuple] = {}
    finals: dict[int, OrderFile] = {}
    printers: dict[int, str] = {}
    if ids:
        for e in db.scalars(select(OrderEvent).where(
                OrderEvent.order_id.in_(ids),
                OrderEvent.action.in_(("order.final_copy_uploaded", "order.final_copy_sent_back")))
                .order_by(OrderEvent.id)):
            last_fc[e.order_id] = (e.action, e.remarks)
        for f in db.scalars(select(OrderFile).where(OrderFile.order_id.in_(ids), OrderFile.category == "final_copy")
                            .order_by(OrderFile.id)):
            if (f.content_type or "").startswith("image/"):
                finals[f.order_id] = f
        for pr in db.scalars(select(OrderProcess).where(OrderProcess.order_id.in_(ids), OrderProcess.process == "printing")):
            if pr.vendor_name:
                printers[pr.order_id] = pr.vendor_name
    approvers = [u.full_name for u in base.people_with_role(db, "plate") if not base.is_admin(u)]
    lallan = " / ".join(approvers[:2]) or "Lallan Sir"
    pds = plate_team.plate_designers(db)
    designers = {u.id: u for u in (pds or base.people_with_role(db, "designer"))}  # v2.97: plate designers' boards
    owners = {plate_team.owner_id(o) for o in orders if plate_team.owner_id(o)}
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_(owners)))} if orders else {}
    by_code = {o.id: o for o in orders}
    labels = dict(PLATE_STEPS)
    from app.services.direct_print import can_mark

    mark_ok = can_mark(user)
    # v2.110 (Boss, 31 Dec 2026): cards sorted into product columns, in the order of the Boss's Products list
    from app.models import ProductOption

    plist = [p.name for p in db.scalars(select(ProductOption).where(ProductOption.is_active.is_(True))
                                        .order_by(ProductOption.position, ProductOption.id))]

    def ptype(o: SalesOrder) -> str:
        its = items_of(o)
        name = ((its[0].product if its else o.product) or "").strip().lower()
        best = None
        for p in plist:  # the longest list name the product starts with ("File Cover Premium" → "File Cover Premium")
            pl = p.strip().lower()
            if pl and (name == pl or name.startswith(pl + " ") or name.startswith(pl)) and (best is None or len(pl) > len(best)):
                best = p
        return best or "Other"

    cards = []
    for o in orders:
        fc = last_fc.get(o.id)
        step = _plate_step(o, fc[0] if fc else None)
        oid = plate_team.owner_id(o)
        dname = names.get(oid) if oid else None
        with_whom = {
            "final_needed": f"Designer: {dname or '—'}",
            "sent_back": f"Designer: {dname or '—'} (to fix)",
            "with_lallan": f"Waiting for {lallan}",
            "ready_to_send": ("Send to the printer (no plate)" if o.no_plate
                              else "Designer In-charge: send the plate e-mail"),
            "in_process": f"Plate vendor: {o.plate_vendor_name or '—'}",
            "plate_sent": "Plate sent — moving to production",
        }[step]
        perms = prod.production_permissions(user, o)
        f = finals.get(o.id)
        pp = by_code.get(o.plate_pair_id) if o.plate_pair_id else None
        if pp is not None and pp.plate_pair_id != o.id:
            pp = None
        if f is None and pp is not None:
            f = finals.get(pp.id)  # v2.97: the linked order's shared final copy
        grp = [x for x in orders if o.print_group_id and x.print_group_id == o.print_group_id]  # v2.109
        if f is None:
            f = next((finals[x.id] for x in grp if x.id in finals), None)
        n_items = len(items_of(o)) or 1
        edited = bool(o.plate_edit_changes) and o.plate_edit_ack_at is None
        cards.append({
            "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name, "product": job_product(o),
            "quantity": job_quantity(o), "unit": o.unit, "delivery_date": o.delivery_date,
            "designer_id": oid, "designer": dname,
            # v2.97: linked pair, products per proof, edits after design approval
            "pair": {"id": pp.id, "order_code": pp.order_code, "customer_name": pp.customer_name} if pp else None,
            "products": n_items, "proofs": (n_items + 1) // 2, "left_to_pair": n_items % 2,
            "edited": edited, "edit_changes": o.plate_edit_changes if edited else [],
            "can_manage": plate_team.can_manage(user),
            "step": step, "step_label": labels[step], "with_whom": with_whom,
            "sent_back_reason": fc[1] if fc and step == "sent_back" else None,
            "plate_vendor": o.plate_vendor_name, "printer": printers.get(o.id),
            "plate_sent_on": o.plate_vendor_sent_on, "in_plate_since": o.stage_entered_at,
            "final_file_id": f.id if f else None, "final_file_name": f.original_filename if f else None,
            "final_file_type": f.content_type if f else None,
            "can_upload": bool(perms.get("final_copy_upload")), "can_approve": bool(perms.get("plate_approve")),
            "can_email": bool(perms.get("plate_email")),
            # v2.109: no plate (direct print) and print groups
            "no_plate": bool(o.no_plate), "can_mark": mark_ok, "product_type": ptype(o),  # v2.110
            "group": ({"lead_id": o.print_group_id,
                       "members": [{"id": x.id, "order_code": x.order_code, "customer_name": x.customer_name,
                                    "product": job_product(x), "quantity": job_quantity(x), "unit": x.unit} for x in grp]}
                      if grp else None),
        })
    by: dict[int | None, list[dict]] = {}
    for c in cards:
        by.setdefault(c["designer_id"], []).append(c)
    rows = []
    people = [user] if mine else list(designers.values())
    designer_list = [{"id": d.id, "name": d.full_name} for d in sorted(designers.values(), key=lambda u: u.full_name.lower())]
    seen = set()
    for d in people:
        seen.add(d.id)
        rows.append({"id": d.id, "name": d.full_name, "cards": by.get(d.id, [])})
    for did, cs in by.items():
        if did not in seen:
            rows.append({"id": did or 0, "name": (names.get(did) if did else None) or "No designer", "cards": cs})
    rows.sort(key=lambda r: (-len(r["cards"]), r["name"].lower()))
    counts = {k: sum(1 for c in cards if c["step"] == k) for k, _ in PLATE_STEPS}
    return {"today": today(), "mine": mine, "steps": [{"key": k, "label": lab, "count": counts[k]} for k, lab in PLATE_STEPS],
            "designers": rows, "total": len(cards), "plate_designers": designer_list,
            "product_types": plist + ["Other"]}  # v2.110: column order


# ----------------------------------------------------------------------------- plate progress for designers

def designer_plate(db: Session, user: User) -> list[dict]:
    """The designer's own orders after sales approval: plate status (view-only), then production."""
    if not (base.has_role(user, "designer") and not base.is_admin(user)):
        return []
    rows = db.scalars(select(SalesOrder).where(SalesOrder.designer_id == user.id,
                                               SalesOrder.stage.in_(("plate", "production")))
                      .order_by(SalesOrder.sales_reviewed_at.desc().nulls_last()).limit(30)).all()
    return [{
        "order_id": o.id, "order_code": o.order_code, "customer_name": o.customer_name, "product": o.product,
        "quantity": o.quantity, "unit": o.unit, "stage": o.stage, "stage_label": base.STAGES.get(o.stage, o.stage),
        "plate_status": o.plate_status or "pending",
        "plate_label": prod.PLATE_STATUSES.get(o.plate_status or "pending", "Pending"),
        "plate_vendor": o.plate_vendor_name, "plate_started_at": o.plate_started_at, "plate_sent_at": o.plate_sent_at,
        "plate_remarks": o.plate_remarks, "approved_at": o.sales_reviewed_at, "delivery_date": o.delivery_date,
    } for o in rows]


# ----------------------------------------------------------------------------- salesperson order numbers (Boss)

def salesperson_stats(db: Session, user: User) -> dict[int, dict]:
    """Order numbers per salesperson, for the Boss's team cards and employee pages."""
    from decimal import Decimal

    from sqlalchemy import case, func

    if not can_see_boards(user):
        raise ForbiddenError("Only management and the Boss can see this.")
    st = SalesOrder.stage
    live = ~st.in_(("cancelled",))
    rows = db.execute(
        select(
            SalesOrder.salesperson_id,
            func.count().filter(~((st == "sales") & (SalesOrder.stage_status == "draft"))).label("total"),
            func.count().filter((st == "sales") & (SalesOrder.stage_status == "draft")).label("draft"),
            func.count().filter((st == "sales") & (SalesOrder.stage_status == "returned")).label("returned"),
            func.count().filter(st == "management").label("review"),
            func.count().filter(st.in_(("design", "designing", "sales_review"))).label("design"),
            func.count().filter(st.in_(("plate", "production", "packaging"))).label("production"),
            func.count().filter(st == "dispatch").label("dispatch"),
            func.count().filter(st == "completed").label("completed"),
            func.count().filter(st == "cancelled").label("cancelled"),
            func.count().filter(SalesOrder.is_old.is_(True)).label("old"),
            func.coalesce(func.sum(case((live, SalesOrder.amount_total), else_=None)), 0).label("value"),
            func.coalesce(func.sum(case((live, SalesOrder.advance), else_=None)), 0).label("advance"),
        ).where(SalesOrder.parent_id.is_(None)).group_by(SalesOrder.salesperson_id)  # v2.108: main orders only
    ).all()
    out: dict[int, dict] = {}
    for r in rows:
        d = dict(r._mapping)
        sp = d.pop("salesperson_id")
        d["open"] = d["review"] + d["design"] + d["production"] + d["dispatch"] + d["returned"]
        d["value"] = Decimal(d["value"] or 0)
        d["advance"] = Decimal(d["advance"] or 0)
        d["balance"] = d["value"] - d["advance"]
        out[sp] = d
    # v2.12: estimate numbers on the same cards
    from app.services.estimates import salesperson_counts

    blank = {k: 0 for k in ("total", "draft", "returned", "review", "design", "production", "dispatch", "completed",
                            "cancelled", "old", "open")} | {"value": Decimal(0), "advance": Decimal(0), "balance": Decimal(0)}
    for sp, est in salesperson_counts(db).items():
        out.setdefault(sp, dict(blank)).update(est)
    return out
