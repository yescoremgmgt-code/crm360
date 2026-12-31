"""Sales orders Phase O3 — blueprint stages 6–10.

Stage 6   Plate (Lallan Sir): Pending → Plate in Process → Plate Sent. Printing opens only after "Plate Sent".
Stage 7   Printing (vendor, dates, quantity) and Paper arrangement (type, GSM, size, quantities, supplier), side by side.
Stage 8   Lamination (vendor, type, quantity, sent/received dates).
Stage 9   Creasing and Die cutting — separate vendors, dates and quantities.
Stage 10  Pocklet & Clipping (person/team, dates, processed and rejected quantities).
When every process is finished (or marked "not required"), the order moves to Packaging.

Each department can only update its own process (server-side), in order, and every change is
written to the order timeline with old → new values.
"""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import OrderProcess, SalesOrder, User, Vendor
from app.services import orders as base
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

PLATE_STATUSES = {"pending": "Pending", "in_process": "Plate in Process", "sent": "Plate Sent"}

# key: label, work role that updates it, vendor service, statuses (in order), finished status
PROCESSES: dict[str, dict] = {
    "printing": {
        "label": "Printing", "role": "printing", "service": "printing",
        "statuses": {"pending": "Pending", "vendor_assigned": "Vendor Assigned", "in_progress": "Printing In Progress",
                     "completed": "Printing Completed"},
        "done": "completed", "skippable": False, "after": [],
    },
    "paper": {
        "label": "Paper arrangement", "role": "paper", "service": "paper",
        "statuses": {"pending": "Paper Pending", "arranged": "Paper Arranged", "received": "Paper Received",
                     "shortage": "Paper Shortage / Issue"},
        "done": "received", "skippable": True, "after": [],
        "hidden": True,  # v2.80 (Boss, 19 Dec 2026): paper arrangement switched off for now; logic kept
    },
    "lamination": {
        "label": "Lamination", "role": "lamination", "service": "lamination",
        "statuses": {"pending": "Pending", "vendor_assigned": "Vendor Assigned", "sent": "Sent for Lamination",
                     "in_progress": "Lamination In Progress", "completed": "Lamination Completed",
                     "received": "Received Back"},
        "done": "received", "skippable": True, "after": ["printing"],
    },
    "creasing": {
        "label": "Creasing", "role": "creasing_diecut", "service": "creasing",
        "statuses": {"pending": "Pending", "vendor_assigned": "Vendor Assigned", "sent": "Sent for Creasing",
                     "completed": "Creasing Completed"},
        "done": "completed", "skippable": True, "after": ["lamination"],
    },
    "die_cutting": {
        "label": "Die cutting", "role": "creasing_diecut", "service": "die_cutting",
        "statuses": {"pending": "Pending", "vendor_assigned": "Vendor Assigned", "sent": "Sent for Die Cutting",
                     "completed": "Die Cutting Completed", "received": "Material Received"},
        "done": "received", "skippable": True, "after": ["creasing"],
    },
    "pocklet_clipping": {
        "label": "Pocklet & clipping", "role": "pocklet_clipping", "service": None,
        "statuses": {"pending": "Pending", "in_progress": "In Progress", "completed": "Completed"},
        "done": "completed", "skippable": True, "after": ["die_cutting"],
    },
}
NOT_REQUIRED = "not_required"
PLANNING = {"pending", "vendor_assigned"}  # allowed before earlier steps finish
PRODUCTION_ROLES = {"plate", "printing", "paper", "lamination", "creasing_diecut", "pocklet_clipping"}
PRODUCTION_STAGES = {"plate", "production", "packaging", "dispatch", "completed"}

FIELD_LABELS = {
    "status": "Status",
    "vendor_name": "Vendor",
    "vendor_contact": "Vendor contact",
    "assigned_to": "Person / team",
    "quantity_sent": "Quantity sent",
    "quantity_received": "Quantity received",
    "quantity_done": "Quantity done",
    "quantity_rejected": "Rejected / damaged",
    "started_on": "Start date",
    "sent_on": "Sent to vendor on",
    "completed_on": "Completed date",
    "received_on": "Received date",
    "expected_on": "Expected back on",
    "remarks": "Remarks",
}
DETAIL_LABELS = {
    "paper_type": "Paper type", "gsm": "GSM", "size": "Size", "required_qty": "Required quantity",
    "arranged_qty": "Arranged quantity", "lamination_type": "Lamination type",
    "paper_type_id": "Paper type",  # v2.33 (hidden in the timeline; the name shows as "Paper type")
}
ALLOWED_DETAILS = {
    "paper": {"paper_type", "gsm", "size", "required_qty", "arranged_qty", "paper_type_id"},  # v2.33: paper_type_id
    "lamination": {"lamination_type"},
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def status_label(process: str, status: str) -> str:
    if status == NOT_REQUIRED:
        return "Not required"
    return PROCESSES[process]["statuses"].get(status, status)


def is_finished(p: OrderProcess) -> bool:
    return p.status == NOT_REQUIRED or p.status == PROCESSES[p.process]["done"]


# ----------------------------------------------------------------------------- permissions / visibility

def is_production_member(user: User) -> bool:
    return bool(PRODUCTION_ROLES & set(user.work_roles or []))


def production_can_view(user: User, o: SalesOrder) -> bool:
    return is_production_member(user) and o.stage in PRODUCTION_STAGES


def can_update(user: User, process: str) -> bool:
    # v2.94 (Boss, 27 Dec 2026): Lallan Sir (plate role) may also fill in every production step
    return base.has_role(user, PROCESSES[process]["role"]) or base.has_role(user, "plate")


# ----------------------------------------------------------------------------- v2.80: pocket & clipping work list

def save_pocket_workers(db: Session, user: User, o: SalesOrder, rows: list[dict], *, ip: str | None) -> OrderProcess:
    """Pocket & clipping split among several people (company staff without a CRM login, recorded by name):
    files given, start / end date and rejected / damaged per person. The in-charge still marks the step
    Completed with the final end date."""
    if not can_update(user, "pocklet_clipping"):
        raise ForbiddenError("Only the pocket & clipping team can update this.")
    if o.stage != "production":
        raise ServiceError("Production updates are only possible while the order is in production.")
    p = _by_key(processes(db, o)).get("pocklet_clipping")
    if p is None or p.status == NOT_REQUIRED:
        raise ServiceError("Pocket & clipping isn't needed for this order.")
    today = base_today()
    clean, seen = [], set()
    for i, r in enumerate(rows, start=1):
        name = " ".join(str(r.get("name") or "").split())[:80]
        if not name:
            raise ServiceError(f"Row {i}: enter the person's name.", field="workers")
        try:
            files = int(r.get("files") or 0)
            rejected = int(r.get("rejected") or 0)
        except (TypeError, ValueError):
            raise ServiceError(f"Row {i}: files and rejected must be whole numbers.", field="workers") from None
        if files <= 0:
            raise ServiceError(f"Row {i}: enter how many files {name} got.", field="workers")
        if rejected < 0 or rejected > files:
            raise ServiceError(f"Row {i}: rejected / damaged can't be more than the files given.", field="workers")
        start, end = r.get("start") or None, r.get("end") or None
        for d, lab in ((start, "start"), (end, "end")):
            if d and str(d) > today.isoformat():
                raise ServiceError(f"Row {i}: the {lab} date can't be in the future.", field="workers")
        if start and end and str(end) < str(start):
            raise ServiceError(f"Row {i}: the end date is before the start date.", field="workers")
        rid = str(r.get("id") or "") or f"w{len(rows)}-{i}-{name[:6]}"
        while rid in seen:
            rid += "x"
        seen.add(rid)
        clean.append({"id": rid, "name": name, "files": files, "start": str(start) if start else None,
                      "end": str(end) if end else None, "rejected": rejected,
                      "note": (str(r.get("note") or "").strip()[:200] or None)})
    old = list((p.details or {}).get("workers") or [])
    details = dict(p.details or {})
    details["workers"] = clean
    p.details = details
    given = sum(w["files"] for w in clean)
    p.quantity_done = sum(w["files"] for w in clean if w["end"]) or None
    p.quantity_rejected = sum(w["rejected"] for w in clean) or None
    p.assigned_to = ", ".join(dict.fromkeys(w["name"] for w in clean))[:200] or None
    starts = [w["start"] for w in clean if w["start"]]
    if starts and p.started_on is None:
        from datetime import date as _d

        p.started_on = _d.fromisoformat(min(starts))
    if clean and p.status == "pending":
        p.status = "in_progress"
    p.updated_at = utcnow()
    summary = (f"{len(clean)} person(s), {given:,} files given, {p.quantity_done or 0:,} finished, "
               f"{p.quantity_rejected or 0:,} rejected / damaged")
    base._event(db, o, user, "order.process", ip=ip,
                remarks=f"Pocket & clipping work list: {summary}",
                details={"process": "pocklet_clipping", "workers": clean,
                         "before": [{k: w.get(k) for k in ("name", "files", "end", "rejected")} for w in old]})
    db.flush()
    return p


AWAITING_APPROVAL = "awaiting_approval"  # v2.66 (old orders only; v2.76 replaced it with the final copy steps)
FINAL_NEEDED = "final_copy_needed"  # v2.76: the designer uploads the final copy
FINAL_REVIEW = "final_copy_review"  # v2.76: waiting for Lallan Sir / the Boss
READY_TO_SEND = "ready_to_send"  # v2.76: the Designer In-charge emails the CDR to the printer
PRE_PLATE = (AWAITING_APPROVAL, FINAL_NEEDED, FINAL_REVIEW)


def plate_approver(user: User) -> bool:
    """v2.66: Lallan Sir (plate in-charge role) and the Boss approve an order for plate."""
    return base.has_role(user, "plate")


DESIGN_ROLES = ("designer", "plate_designer", "designer_incharge")


def plate_reviewers(db: Session) -> list[User]:
    """v2.106.2 (Boss, 30 Dec 2026): plate / final copy notifications go to Lallan Sir only — the "Plate processing"
    people who are not the Boss and not designers (a designer may have that tick too, but must not get these)."""
    people = [u for u in base.people_with_role(db, "plate")
              if not base.is_admin(u) and not any(r in (u.work_roles or []) for r in DESIGN_ROLES)]
    return people


def final_copy_uploader(user: User, o: SalesOrder) -> bool:
    """v2.76: the order's designer (or the Designer In-charge / the Boss) uploads the final copy.
    v2.97: the order's PLATE designer (or any plate designer)."""
    from app.services import plate_team

    return (plate_team.owner_id(o) == user.id or plate_team.is_plate_designer(user)
            or base.is_design_incharge(user) or base.is_admin(user))


def production_permissions(user: User, o: SalesOrder) -> dict[str, bool]:
    awaiting = o.stage == "plate" and o.stage_status in PRE_PLATE
    return {
        # v2.66: after Lallan Sir's approval the Designer In-charge sends the plate (the Boss too)
        # v2.78: plates go out by e-mail from "Ready to send plate"; the manual form is kept only for the
        # Boss and Lallan Sir (exceptions)
        "plate": (base.is_admin(user) or plate_approver(user)) and o.stage == "plate" and not awaiting,
        # v2.97: plate designers send the plate e-mail too
        "plate_email": (base.is_design_incharge(user) or "plate_designer" in (user.work_roles or []))
        and o.stage == "plate" and o.stage_status in (READY_TO_SEND, "pending", "in_process"),
        # v2.76: approve the final copy (once uploaded); old orders still "awaiting_approval" are approved as before
        "plate_approve": plate_approver(user) and o.stage == "plate" and o.stage_status in (AWAITING_APPROVAL, FINAL_REVIEW),
        "final_copy_upload": final_copy_uploader(user, o) and o.stage == "plate" and o.stage_status in (FINAL_NEEDED, FINAL_REVIEW),
        "production_any": o.stage == "production" and any(can_update(user, k) for k in PROCESSES),
    }


# ----------------------------------------------------------------------------- loading

def processes(db: Session, o: SalesOrder) -> list[OrderProcess]:
    return list(db.scalars(select(OrderProcess).where(OrderProcess.order_id == o.id).order_by(OrderProcess.seq)))


def _by_key(rows: list[OrderProcess]) -> dict[str, OrderProcess]:
    return {r.process: r for r in rows}


def blocked_by(rows: dict[str, OrderProcess], process: str) -> str | None:
    """The earlier process that must finish before this one can start, if any."""
    for prev in PROCESSES[process]["after"]:
        p = rows.get(prev)
        if p is not None and not is_finished(p):
            return PROCESSES[prev]["label"]
        if p is not None and p.status == NOT_REQUIRED:
            earlier = blocked_by(rows, prev)
            if earlier:
                return earlier
    return None


# ----------------------------------------------------------------------------- stage 6: plate

def set_plate(db: Session, user: User, o: SalesOrder, *, status: str, vendor_id: int | None,
              remarks: str | None, ip: str | None, vendor_sent_on: date | None = None,
              via_email: bool = False, plates: int | None = None) -> SalesOrder:
    perms = production_permissions(user, o)
    if not (perms["plate"] or (via_email and perms["plate_email"])):
        if o.stage == "plate" and o.stage_status in PRE_PLATE:
            raise ForbiddenError("This order's final copy isn't approved by Lallan Sir yet.")
        raise ForbiddenError("Send the plate by e-mail from 'Ready to send plate'. Only the Boss and Lallan Sir can "
                             "mark it by hand.")
    if status not in PLATE_STATUSES:
        raise ServiceError("Unknown plate status.", field="status")
    if status != "pending":
        from app.services import order_payments as pay

        pay.require_verified_second(db, o)  # v2.9: plate work starts after the 2nd payment is verified
    order = list(PLATE_STATUSES)
    current = o.plate_status or "pending"
    if order.index(status) < order.index(current):
        raise ServiceError("The plate status can't go backwards.", field="status")
    manual_plates = None
    if status == "sent" and current != "sent" and not via_email:  # v2.112: plates for the internal record
        from app.services.plate_records import clean_plates

        manual_plates = clean_plates(plates)
    changes = []
    if vendor_id is not None:
        v = db.get(Vendor, vendor_id)
        if v is None or not v.is_active:
            raise ServiceError("Choose an active vendor.", field="vendor_id")
        if v.name != o.plate_vendor_name:
            changes.append({"field": "plate_vendor", "label": "Plate vendor", "old": o.plate_vendor_name, "new": v.name})
        o.plate_vendor_id, o.plate_vendor_name = v.id, v.name
    if status != current or o.plate_status is None:
        changes.append({"field": "plate_status", "label": "Plate status",
                        "old": PLATE_STATUSES.get(o.plate_status or "", None), "new": PLATE_STATUSES[status]})
    # v2.32: the day the plate job went to the plate vendor (defaults to today; a past date is allowed)
    if o.plate_vendor_id and status in ("in_process", "sent"):
        today = base_today()
        sent = vendor_sent_on or o.plate_vendor_sent_on or today
        check_sent_date(o, sent, today)
        if sent != o.plate_vendor_sent_on:
            changes.append({"field": "plate_vendor_sent_on", "label": "Sent to plate vendor on",
                            "old": _fmt(o.plate_vendor_sent_on), "new": _fmt(sent)})
            o.plate_vendor_sent_on = sent
            from app.services.order_warnings import is_backdated

            o.plate_sent_backdated = is_backdated(sent, today)
    elif vendor_sent_on is not None:
        raise ServiceError("Choose the plate vendor first, then the date it was sent.", field="vendor_sent_on")
    now = utcnow()
    o.plate_status = status
    o.plate_by_id = user.id
    o.plate_remarks = (remarks or "").strip() or o.plate_remarks
    if status in ("in_process", "sent") and o.plate_started_at is None:
        o.plate_started_at = now
    before = (o.stage, o.stage_status)
    if status == "sent":
        o.plate_sent_at = now
        _start_production(db, user, o)
    else:
        o.stage_status = status
    base._event(db, o, user, "order.plate", remarks=(remarks or "").strip() or None, changes=changes,
                frm=before if o.stage != before[0] else None, ip=ip)
    if manual_plates:  # v2.112
        from app.services.plate_records import record

        record(db, user, vendor=db.get(Vendor, o.plate_vendor_id) if o.plate_vendor_id else None,
               vendor_name=o.plate_vendor_name or "—", plates=manual_plates, orders=[o], manual=True,
               note=(remarks or "").strip()[:500] or None)
    return o


def direct_print_sent(db: Session, user: User, o: SalesOrder, *, printer: Vendor, remarks: str,
                      ip: str | None) -> SalesOrder:
    """v2.109: a no-plate job was e-mailed straight to the printer — production starts with that printer."""
    from app.services import order_payments as pay

    pay.require_verified_second(db, o)  # same rule as sending a plate
    now = utcnow()
    before = (o.stage, o.stage_status)
    o.plate_status = "sent"
    o.plate_by_id = user.id
    o.plate_remarks = remarks
    o.plate_vendor_id = o.plate_vendor_name = None
    o.plate_vendor_sent_on = base_today()
    o.plate_started_at = o.plate_started_at or now
    o.plate_sent_at = now
    _start_production(db, user, o)
    pr = _by_key(processes(db, o)).get("printing")
    if pr is not None and pr.vendor_id is None:
        pr.vendor_id, pr.vendor_name = printer.id, printer.name
        pr.vendor_contact = " · ".join(x for x in (printer.contact_person, printer.phone) if x) or None
    base._event(db, o, user, "order.plate", remarks=remarks, frm=before, ip=ip,
                changes=[{"field": "plate_status", "label": "Plate", "old": None, "new": "No plate — sent to the printer"}])
    return o


def _start_production(db: Session, user: User, o: SalesOrder, *, notify: bool = True) -> None:
    o.stage, o.stage_status = "production", "in_progress"
    o.production_started_at = utcnow()
    existing = _by_key(processes(db, o))
    for seq, key in enumerate(PROCESSES, start=1):
        if key in existing or PROCESSES[key].get("hidden"):  # v2.80: hidden steps (paper) aren't created
            continue
        p = OrderProcess(order_id=o.id, process=key, seq=seq)
        # Steps the order doesn't need are marked "not required" (they can be reopened by the department).
        if key == "lamination" and (o.lamination or "").strip().lower() in ("", "none", "no"):
            p.status, p.remarks = NOT_REQUIRED, "No lamination in the order."
        if key == "pocklet_clipping" and not (o.file_options or []):
            p.status, p.remarks = NOT_REQUIRED, "No pocket, clip or spine in the order."
        if key == "lamination" and p.status != NOT_REQUIRED:
            p.details = {"lamination_type": o.lamination}
        if key == "paper":
            p.details = {k: v for k, v in {"paper_type": o.paper_type, "gsm": o.gsm, "size": o.paper_size,
                                           "required_qty": None}.items() if v}
        db.add(p)
    db.flush()
    if not notify:  # v2.43: the Boss set the stage directly — silent
        return
    people = base.people_with_role(db, "printing") + base.people_with_role(db, "paper")
    base._notify(db, people, type="order.production",
                 title=(f"Sent to the printer (no plate) — printing can start: {o.order_code}" if o.no_plate
                        else f"Plate sent — printing can start: {o.order_code}"),
                 body=f"{o.product} × {o.quantity} {o.unit} for {o.customer_name}", order=o, actor=user)


# ----------------------------------------------------------------------------- stages 7–10: processes

QTY_FIELDS = ("quantity_sent", "quantity_received", "quantity_done", "quantity_rejected")
DATE_FIELDS = ("started_on", "sent_on", "completed_on", "received_on", "expected_on")


def _fmt(v) -> str | None:
    if v is None or v == "":
        return None
    if isinstance(v, date):
        return v.strftime("%d %b %Y")
    return str(v)


def update_process(db: Session, user: User, o: SalesOrder, process: str, data: dict, *, ip: str | None) -> OrderProcess:
    if process not in PROCESSES:
        raise NotFoundError("Unknown process.")
    spec = PROCESSES[process]
    if not can_update(user, process):
        raise ForbiddenError(f"Only the {spec['label'].lower()} team can update {spec['label'].lower()}.")
    if o.stage != "production":
        raise ServiceError("Production updates are only possible while the order is in production.")
    rows = _by_key(processes(db, o))
    p = rows.get(process)
    if p is None:
        raise NotFoundError("This process was not set up for the order.")

    status = data.get("status") or p.status
    if status != p.status:
        if status == NOT_REQUIRED:
            raise ServiceError("Use 'Not required' to skip a step.", field="status")
        if status not in spec["statuses"]:
            raise ServiceError("Unknown status for this process.", field="status")
        order = list(spec["statuses"])
        cur = p.status if p.status in spec["statuses"] else "pending"
        backwards = order.index(status) < order.index(cur)
        # Paper may move between "arranged/received" and "shortage" in either direction.
        if backwards and not (process == "paper" and "shortage" in (status, cur)):
            raise ServiceError("A process status can't go backwards. Add a remark instead.", field="status")
        if status not in PLANNING:
            gate = blocked_by(rows, process)
            if gate:
                raise ServiceError(f"{spec['label']} can start only after {gate} is finished.", field="status")

    values: dict = {"status": status}
    if "vendor_id" in data:
        vid = data.get("vendor_id")
        if vid:
            v = db.get(Vendor, vid)
            if v is None or not v.is_active:
                raise ServiceError("Choose an active vendor.", field="vendor_id")
            # v2.33: paper is held at the vendor (usually the printer), so printing vendors can be chosen for paper too
            allowed = {"paper", "printing"} if process == "paper" else {spec["service"]}
            if spec["service"] and not allowed & set(v.services or []):
                raise ServiceError(f"{v.name} is not listed for {spec['label'].lower()}. Edit the vendor first.",
                                   field="vendor_id")
            values["vendor_id"], values["vendor_name"] = v.id, v.name
            if not data.get("vendor_contact"):
                values["vendor_contact"] = " · ".join(x for x in (v.contact_person, v.phone) if x) or None
        else:
            values["vendor_id"], values["vendor_name"] = None, None
    for f in ("vendor_contact", "assigned_to", "remarks", *QTY_FIELDS, *DATE_FIELDS):
        if f in data:
            val = data[f]
            if isinstance(val, str):
                val = val.strip() or None
            values[f] = val

    merged = {f: values.get(f, getattr(p, f)) for f in ("vendor_name", "quantity_sent", "quantity_received",
                                                        "quantity_done", "quantity_rejected", "assigned_to")}
    # What each status needs before it can be saved.
    # v2.80 (Boss, 19 Dec 2026): no quantities on printing / lamination / creasing / die cutting any more
    needs: dict[str, list[tuple[str, str]]] = {
        "vendor_assigned": [("vendor_name", "vendor")],
        "sent": [("vendor_name", "vendor")],
        "in_progress": [("vendor_name", "vendor")] if spec["service"] else [("assigned_to", "person / team")],
        "received": [],
        "completed": [],
        "arranged": [],
        "shortage": [],
    }
    if process == "pocklet_clipping" and status == "completed" and not (p.details or {}).get("workers"):
        raise ServiceError("Add who did the pocket & clipping (files given to each person) before completing.",
                           field="status")
    for field, label in needs.get(status, []):
        if merged.get(field) in (None, ""):
            raise ServiceError(f"Enter the {label} for '{spec['statuses'][status]}'.", field=field)
    if status == "shortage" and not (values.get("remarks") or p.remarks):
        raise ServiceError("Describe the paper shortage or issue in the remarks.", field="remarks")
    rejected, done = merged.get("quantity_rejected"), merged.get("quantity_done")
    if rejected is not None and done is not None and rejected > done:
        raise ServiceError("Rejected quantity can't be more than the processed quantity.", field="quantity_rejected")

    # Process-specific details (paper and lamination).
    new_details = dict(p.details or {})
    detail_changes = []
    incoming = dict(data.get("details") or {})
    if process == "paper":
        # v2.33: Paper Arrangement = paper type (from the list) + quantity; it comes out of the vendor's stock
        from app.services import paper_stock as ps

        if incoming.get("paper_type_id") not in (None, ""):
            t = ps._ptype(db, int(incoming["paper_type_id"]))
            incoming["paper_type_id"], incoming["paper_type"] = str(t.id), t.name
        if incoming.get("required_qty") not in (None, ""):
            incoming["required_qty"] = ps.fmt(ps.qty_of(incoming["required_qty"], field="required_qty")).replace(",", "")
    for k, v in incoming.items():
        if k not in ALLOWED_DETAILS.get(process, set()):
            raise ServiceError(f"Unknown detail '{k}'.", field="details")
        v = (str(v).strip() or None) if v is not None else None
        if new_details.get(k) != v:
            detail_changes.append({"field": k, "label": DETAIL_LABELS[k], "old": _fmt(new_details.get(k)), "new": _fmt(v)})
            if v is None:
                new_details.pop(k, None)
            else:
                new_details[k] = v

    # Fill the obvious date automatically when a status is reached.
    today = base_today()
    auto = {"in_progress": "started_on", "sent": "sent_on", "completed": "completed_on", "received": "received_on",
            "arranged": "started_on"}
    if spec["service"] and process != "paper":
        auto["vendor_assigned"] = "sent_on"  # v2.32: "sent to vendor on" defaults to today when the vendor is assigned
    if status != p.status and auto.get(status) and values.get(auto[status]) is None and getattr(p, auto[status]) is None:
        values[auto[status]] = today
    # v2.80: the "Completed date" is the only end date shown, so reaching the done status fills it too
    if (process != "paper" and status != p.status and status == spec["done"] and values.get("completed_on") is None
            and p.completed_on is None):
        values["completed_on"] = today

    # v2.32: the sent-to-vendor date can be any past day, never in the future or before the order date
    if values.get("sent_on") is not None:
        check_sent_date(o, values["sent_on"], today)
    for f in ("started_on", "completed_on", "received_on"):
        if values.get(f) is not None and values[f] > today:
            raise ServiceError(f"The {FIELD_LABELS[f].lower()} can't be in the future.", field=f)
    if "sent_on" in values and values["sent_on"] != p.sent_on:
        from app.services.order_warnings import is_backdated

        p.sent_backdated = is_backdated(values["sent_on"], today)

    changes = []
    for f, new in values.items():
        if f == "vendor_id":
            p.vendor_id = new  # v2.33 fix: the vendor's id was never saved (only its name); the change shows as the name
            continue
        old = getattr(p, f)
        if old != new:
            label = FIELD_LABELS.get(f, f)
            if f == "status":
                changes.append({"field": f, "label": label, "old": status_label(process, old), "new": status_label(process, new)})
            else:
                changes.append({"field": f, "label": label, "old": _fmt(old), "new": _fmt(new)})
            setattr(p, f, new)
    if detail_changes:
        p.details = new_details
        for c in detail_changes:
            if c["field"] == "paper_type_id":
                c["hidden"] = True
        changes += [c for c in detail_changes if not c.get("hidden")]
    if process == "paper":
        from decimal import Decimal

        from app.services import paper_stock as ps

        d = p.details or {}
        if status in ("arranged", "received") and not (d.get("paper_type_id") and d.get("required_qty") and p.vendor_id):
            raise ServiceError("Choose the vendor, the paper type and the quantity first.", field="details")
        tid = int(d["paper_type_id"]) if d.get("paper_type_id") else None
        qty = Decimal(d["required_qty"]) if d.get("required_qty") and tid else None
        old_use, new_use = ps.sync_order(db, user, o, vendor_id=p.vendor_id, paper_type_id=tid, qty=qty, active=True)
        if new_use is not None:
            changes.append({"field": "paper_stock", "label": "Paper taken from vendor stock", "old": old_use or "—",
                            "new": new_use})
    if not changes:
        raise ServiceError("Nothing was changed.")
    p.updated_by_id = user.id
    base._event(db, o, user, "order.process", changes=changes, ip=ip,
                details={"process": process, "label": spec["label"], "status": status_label(process, p.status)})
    _after_change(db, user, o, process, p, rows)
    return p


def skip_process(db: Session, user: User, o: SalesOrder, process: str, reason: str, *, ip: str | None) -> OrderProcess:
    if process not in PROCESSES:
        raise NotFoundError("Unknown process.")
    spec = PROCESSES[process]
    if not (can_update(user, process) or base.has_role(user, "plate")):
        raise ForbiddenError(f"Only the {spec['label'].lower()} team or Lallan Sir can mark this not required.")
    if not spec["skippable"]:
        raise ServiceError(f"{spec['label']} can't be skipped.")
    if o.stage != "production":
        raise ServiceError("The order is not in production.")
    reason = reason.strip()
    if len(reason) < 3:
        raise ServiceError("Give a short reason.", field="reason")
    rows = _by_key(processes(db, o))
    p = rows.get(process)
    if p is None or p.status == NOT_REQUIRED:
        raise ServiceError("This step is already marked not required.")
    if p.status not in PLANNING and p.status != "shortage":
        raise ServiceError("Work on this step has already started; it can't be skipped now.")
    old = p.status
    p.status, p.remarks, p.updated_by_id = NOT_REQUIRED, reason, user.id
    if process == "paper":  # v2.33: no paper needed after all: put it back into the vendor's stock
        from app.services import paper_stock as ps

        ps.sync_order(db, user, o, vendor_id=None, paper_type_id=None, qty=None, active=False)
    base._event(db, o, user, "order.process", remarks=reason, ip=ip,
                changes=[{"field": "status", "label": "Status", "old": status_label(process, old), "new": "Not required"}],
                details={"process": process, "label": spec["label"], "status": "Not required"})
    _after_change(db, user, o, process, p, rows)
    return p


def reopen_skipped(db: Session, user: User, o: SalesOrder, process: str, *, ip: str | None) -> OrderProcess:
    """A step that was marked 'not required' turns out to be needed after all."""
    if process not in PROCESSES or not (can_update(user, process) or base.has_role(user, "plate")):
        raise ForbiddenError("You can't change this step.")
    if o.stage != "production":
        raise ServiceError("The order is not in production.")
    p = _by_key(processes(db, o)).get(process)
    if p is None or p.status != NOT_REQUIRED:
        raise ServiceError("This step is not marked as not required.")
    p.status, p.updated_by_id = "pending", user.id
    base._event(db, o, user, "order.process", ip=ip,
                changes=[{"field": "status", "label": "Status", "old": "Not required", "new": "Pending"}],
                details={"process": process, "label": PROCESSES[process]["label"], "status": "Pending"})
    return p


def _after_change(db: Session, user: User, o: SalesOrder, process: str, p: OrderProcess,
                  rows: dict[str, OrderProcess]) -> None:
    """Tell the next department when its step opens; finish production when everything is done."""
    if not is_finished(p):
        return
    for key, spec in PROCESSES.items():
        if _opens_via_skip(rows, process, key):
            nxt = rows.get(key)
            if nxt is not None and not is_finished(nxt) and blocked_by(rows, key) is None:
                base._notify(db, base.people_with_role(db, spec["role"]), type="order.production",
                             title=f"{spec['label']} can start: {o.order_code}",
                             body=f"{PROCESSES[process]['label']} is finished. {o.product} × {o.quantity}.",
                             order=o, actor=user)
    if all(is_finished(r) for r in rows.values()):
        before = (o.stage, o.stage_status)
        o.stage, o.stage_status = "packaging", "pending"
        o.packaging_status = "pending"
        o.production_completed_at = utcnow()
        base._event(db, o, user, "order.production_done", frm=before, ip=None)
        base._notify(db, base.people_with_role(db, "packaging_incharge"), type="order.packaging",
                     title=f"Ready for packaging — {o.order_code}: {o.customer_name}",
                     body=f"{o.product} × {o.quantity} {o.unit}. All production steps are finished.", order=o, actor=user)


def _opens_via_skip(rows: dict[str, OrderProcess], finished: str, candidate: str) -> bool:
    """True if `candidate` waits on `finished` through steps marked not required."""
    chain = PROCESSES[candidate]["after"]
    while chain:
        prev = chain[0]
        if prev == finished:
            return True
        p = rows.get(prev)
        if p is None or p.status != NOT_REQUIRED:
            return False
        chain = PROCESSES[prev]["after"]
    return False


def order_start_date(o: SalesOrder, today: date) -> tuple[date, str]:
    """The earliest day a job of this order can have gone to a vendor.

    Old orders have their real order date. Orders typed into the CRM recently may still be old jobs, so for them the
    date can go back up to a year (the CRM's own created date would wrongly block real older dates).
    """
    if o.old_order_date:
        return o.old_order_date, f"the order date ({o.old_order_date.strftime('%d %b %Y')})"
    return date.fromordinal(today.toordinal() - 365), "one year ago"


def check_sent_date(o: SalesOrder, sent: date, today: date) -> None:
    if sent > today:
        raise ServiceError("The sent-to-vendor date can't be in the future.", field="sent_on")
    start, what = order_start_date(o, today)
    if sent < start:
        raise ServiceError(f"The sent-to-vendor date can't be before {what}.", field="sent_on")


def base_today() -> date:
    from app.services.tasks import today

    return today()


# ----------------------------------------------------------------------------- queues

def queue_condition(user: User):
    """Orders where this person's department has work: plate, or an open process of theirs."""
    from sqlalchemy import and_, or_

    conds = []
    if plate_approver(user):  # v2.66 / v2.76: final copies waiting for approval
        conds.append(and_(SalesOrder.stage == "plate", SalesOrder.stage_status.in_((AWAITING_APPROVAL, FINAL_REVIEW))))
    if base.is_design_incharge(user):  # v2.66: approved orders, plate to send
        conds.append(and_(SalesOrder.stage == "plate", SalesOrder.stage_status.not_in(PRE_PLATE)))
    mine = [k for k in PROCESSES if base.has_role(user, PROCESSES[k]["role"])]
    if mine:
        open_steps = select(OrderProcess.order_id).where(
            OrderProcess.process.in_(mine),
            OrderProcess.status != NOT_REQUIRED,
            ~and_(OrderProcess.process == "printing", OrderProcess.status == "completed"),
            ~and_(OrderProcess.process == "paper", OrderProcess.status == "received"),
            ~and_(OrderProcess.process == "lamination", OrderProcess.status == "received"),
            ~and_(OrderProcess.process == "creasing", OrderProcess.status == "completed"),
            ~and_(OrderProcess.process == "die_cutting", OrderProcess.status == "received"),
            ~and_(OrderProcess.process == "pocklet_clipping", OrderProcess.status == "completed"),
        )
        conds.append(and_(SalesOrder.stage == "production", SalesOrder.id.in_(open_steps)))
    if base.has_role(user, "packaging_incharge"):
        conds.append(SalesOrder.stage == "packaging")
    if base.has_role(user, "dispatch"):
        conds.append(and_(SalesOrder.stage == "dispatch", SalesOrder.dispatch_approval == "approved"))
    return or_(*conds) if conds else SalesOrder.id.is_(None)


# ----------------------------------------------------------------------------- v2.66: plate approval


def approve_plate(db: Session, user: User, o: SalesOrder, remarks: str | None, *, ip: str | None) -> SalesOrder:
    if not production_permissions(user, o)["plate_approve"]:
        raise ForbiddenError("Only Lallan Sir or the Boss can approve an order for plate, while it is waiting.")
    from app.services import plate_team

    # v2.100.1: the paired order is approved with it only when it shares the same uploaded proof (Final review)
    for x in [o] + [p for p in plate_team.mates(db, o) if p.stage_status == FINAL_REVIEW]:  # v2.109: + print group
        before = (x.stage, x.stage_status)
        x.stage_status = READY_TO_SEND  # v2.76: into "Ready to send plate"; v2.97: a linked pair together
        base._event(db, x, user, "order.plate_approved", remarks=(remarks or "").strip() or None, frm=before, ip=ip)
    to = {u.id for u in base.people_with_role(db, "designer_incharge")} | ({plate_team.owner_id(o)} - {None})
    base._notify(db, list(to), type="order.plate",
                 title=f"Final copy approved — ready to send plate: {o.order_code}",
                 body=f"{o.customer_name} · {o.product} × {o.quantity}. Send it from 'Ready to send plate'.", order=o, actor=user)
    return o


async def upload_final_copy(db: Session, user: User, o: SalesOrder, uploads: list, remarks: str | None,
                            *, ip: str | None) -> SalesOrder:
    """v2.76: the designer uploads the final copy images and sends them to Lallan Sir / the Boss for approval."""
    from app.services.orders import order_dir
    from app.services.attachments import store_validated_upload
    from app.models import OrderFile

    if not production_permissions(user, o)["final_copy_upload"]:
        raise ForbiddenError("The order's designer uploads the final copy, after the salesperson's review.")
    if not uploads:
        raise ServiceError("Choose the final copy image(s).", field="files")
    if len(uploads) > 20:
        raise ServiceError("Up to 20 images at a time.", field="files")
    names = []
    for up in uploads:
        if not (up.filename or "").lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".pdf")):
            raise ServiceError(f"{up.filename}: upload the final copy as JPG / PNG (or PDF).", field="files")
        original, stored, size, sha, ctype = await store_validated_upload(up, order_dir(o.id))
        db.add(OrderFile(order_id=o.id, category="final_copy", original_filename=original, stored_filename=stored,
                         content_type=ctype, size_bytes=size, sha256=sha, uploaded_by_id=user.id))
        names.append(original)
    before = (o.stage, o.stage_status)
    o.stage_status = FINAL_REVIEW
    base._event(db, o, user, "order.final_copy_uploaded", remarks=(remarks or "").strip() or None,
                details={"files": names}, frm=before if before[1] != FINAL_REVIEW else None, ip=ip)
    from app.services import plate_team

    for p in plate_team.mates(db, o):  # v2.97: one plate proof for the linked pair; v2.109: + print group
        if p.stage_status not in (FINAL_NEEDED, FINAL_REVIEW):
            continue
        pb = (p.stage, p.stage_status)
        p.stage_status = FINAL_REVIEW
        base._event(db, p, user, "order.final_copy_uploaded", remarks=f"Same final copy as {o.order_code}",
                    details={"files": names, "shared_with": o.order_code}, frm=pb if pb[1] != FINAL_REVIEW else None, ip=ip)
    base._notify(db, plate_reviewers(db), type="order.plate",
                 title=f"Approve the final copy — {o.order_code}: {o.customer_name}",
                 body=f"{o.product} × {o.quantity}. {len(names)} image(s) from {user.full_name}.", order=o, actor=user)
    db.flush()
    return o


def final_copies_waiting(db: Session, user: User) -> list[dict]:
    """v2.94 (Boss, 27 Dec 2026): final copies waiting for Lallan Sir's approval — for his big pop-up in the CRM
    and his Windows desktop alert box. Empty for anyone else."""
    from app.models import OrderEvent, OrderFile

    # v2.106.2: the pop-up is Lallan Sir's only — not the Boss, not designers who also have the plate tick
    if not plate_approver(user) or base.is_admin(user) or any(r in (user.work_roles or []) for r in DESIGN_ROLES):
        return []
    orders = list(db.scalars(select(SalesOrder).where(
        SalesOrder.stage == "plate", SalesOrder.stage_status.in_((FINAL_REVIEW, AWAITING_APPROVAL)))
        .order_by(SalesOrder.stage_entered_at.asc().nulls_last(), SalesOrder.id)))  # v2.100.1: always the same order
    if not orders:
        return []
    ids = [o.id for o in orders]
    since: dict[int, object] = {}
    for e in db.scalars(select(OrderEvent).where(OrderEvent.order_id.in_(ids),
                                                 OrderEvent.action == "order.final_copy_uploaded").order_by(OrderEvent.id)):
        since[e.order_id] = e.created_at
    imgs: dict[int, list[dict]] = {}
    for f in db.scalars(select(OrderFile).where(OrderFile.order_id.in_(ids), OrderFile.category == "final_copy",
                                                OrderFile.deleted_at.is_(None)).order_by(OrderFile.id)):
        imgs.setdefault(f.order_id, []).append({"id": f.id, "name": f.original_filename, "type": f.content_type})
    owner = lambda o: o.plate_designer_id or o.designer_id  # noqa: E731  v2.97
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({owner(o) for o in orders if owner(o)})))}
    area = "admin" if base.is_admin(user) else "employee"
    now = utcnow()
    out = []
    by_id = {o.id: o for o in orders}
    done: set[int] = set()
    for o in orders:
        if o.id in done:
            continue
        p = by_id.get(o.plate_pair_id) if o.plate_pair_id else None  # v2.97: a linked pair is one item
        if p is not None and p.plate_pair_id != o.id:
            p = None
        both = [o] + ([p] if p else [])
        if o.print_group_id:  # v2.109: a print group is one item
            both = [x for x in orders if x.print_group_id == o.print_group_id]
        done |= {x.id for x in both}
        t = since.get(o.id) or o.stage_entered_at or now
        out.append({"order_id": o.id, "order_code": " + ".join(x.order_code for x in both),
                    "customer": " + ".join(dict.fromkeys(x.customer_name for x in both)),
                    "product": " + ".join(x.product for x in both), "quantity": o.quantity, "unit": o.unit,
                    "designer": names.get(owner(o)) or "-",
                    "since": t.isoformat(), "waiting_minutes": max(0, int((now - t).total_seconds() // 60)),
                    "images": [im for x in both for im in imgs.get(x.id, [])], "link": f"/{area}/orders/{o.id}",
                    "direct_print": bool(o.no_plate)})
    out.sort(key=lambda x: x["since"])
    return out


def can_remove_final_copy(user: User, o: SalesOrder, f) -> bool:
    """v2.92 (Boss, 25 Dec 2026): a final-copy image can be removed until Lallan Sir approves — by whoever uploaded
    it, the Designer In-charge or the Boss."""
    return (f.category == "final_copy" and f.deleted_at is None and o.stage == "plate"
            and o.stage_status in (FINAL_NEEDED, FINAL_REVIEW)
            and (f.uploaded_by_id == user.id or base.is_design_incharge(user) or base.is_admin(user)))


def remove_final_copy(db: Session, user: User, o: SalesOrder, file_id: int, reason: str, *, ip: str | None) -> SalesOrder:
    from app.models import OrderFile

    f = db.get(OrderFile, file_id)
    if f is None or f.order_id != o.id or f.category != "final_copy" or f.deleted_at is not None:
        raise NotFoundError("Image not found.")
    if not can_remove_final_copy(user, o, f):
        if o.stage != "plate" or o.stage_status not in (FINAL_NEEDED, FINAL_REVIEW):
            raise ServiceError("The final copy is already approved — approved images are kept for the record.")
        raise ForbiddenError("Only the designer who uploaded it, the Designer In-charge or the Boss can remove it.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ServiceError("Write why the image is removed (e.g. wrong image).", field="reason")
    f.deleted_at, f.deleted_by_id = utcnow(), user.id  # kept on disk for the record
    db.flush()
    from app.services import plate_team

    ms = plate_team.mates(db, o)  # v2.109: pair or print group
    left = db.scalar(select(func.count()).select_from(OrderFile).where(
        OrderFile.order_id.in_([o.id] + [p.id for p in ms]), OrderFile.category == "final_copy",
        OrderFile.deleted_at.is_(None))) or 0
    before = (o.stage, o.stage_status)
    was_review = o.stage_status == FINAL_REVIEW
    if was_review and left == 0:
        o.stage_status = FINAL_NEEDED  # nothing left to approve
        for p in ms:
            if p.stage_status == FINAL_REVIEW:
                p.stage_status = FINAL_NEEDED
    base._event(db, o, user, "order.final_copy_removed", remarks=reason,
                details={"file": f.original_filename, "images_left": left},
                frm=before if o.stage_status != before[1] else None, ip=ip)
    if was_review:
        base._notify(db, [u.id for u in plate_reviewers(db) if u.id != user.id], type="order.plate",
                     title=f"Final copy image removed — {o.order_code}: {o.customer_name}",
                     body=(f"{user.full_name} removed {f.original_filename}: {reason}. "
                           + (f"{left} image(s) left to approve." if left else "No images left — back with the designer.")),
                     order=o, actor=user)
    db.flush()
    return o


def send_back_plate(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None) -> SalesOrder:
    if not production_permissions(user, o)["plate_approve"]:
        raise ForbiddenError("Only Lallan Sir or the Boss can send an order back from plate approval.")
    reason = (reason or "").strip()
    if len(reason) < 5:
        raise ServiceError("Write what needs to be checked or corrected.", field="reason")
    before = (o.stage, o.stage_status)
    if o.stage_status == FINAL_REVIEW:  # v2.76: the final copy goes back to the designer to fix
        from app.services import plate_team

        o.stage_status = FINAL_NEEDED
        base._event(db, o, user, "order.final_copy_sent_back", remarks=reason, frm=before, ip=ip)
        for p in plate_team.mates(db, o):  # v2.109: pair or print group
            if p.stage_status != FINAL_REVIEW:
                continue
            pb = (p.stage, p.stage_status)
            p.stage_status = FINAL_NEEDED
            base._event(db, p, user, "order.final_copy_sent_back", remarks=reason, frm=pb, ip=ip)
        # v2.111.2: a sent-back order with several products becomes one card per product (each needs a new final copy)
        from app.services.order_parts import split_at_plate

        db.flush()
        split_at_plate(db, user, o, ip=ip, force=True)
        base._notify(db, [uid for uid in (plate_team.owner_id(o),) if uid], type="order.plate",
                     title=f"Final copy sent back — {o.order_code}: {o.customer_name}",
                     body=f"Fix and upload again: {reason}", order=o, actor=user)
        return o
    o.stage, o.stage_status = "sales_review", "pending_review"
    o.sales_reviewed_by_id = o.sales_reviewed_at = None
    base._event(db, o, user, "order.plate_sent_back", remarks=reason, frm=before, ip=ip)
    base._notify(db, [o.salesperson_id], type="order.plate",
                 title=f"Sent back before plate — {o.order_code}: {o.customer_name}",
                 body=reason, order=o, actor=user)
    return o


# ----------------------------------------------------------------------------- v2.107: plate e-mail failed → send again
# (Boss, 31 Dec 2026) A plate e-mail bounced (usually a wrong vendor address) but the order had already moved to
# Production. The Boss, Lallan Sir or the Designer In-charge puts it straight back into "Ready to send plate" — no new
# final copy approval — as long as production hasn't started.

def _can_resend_role(user: User) -> bool:
    lallan = base.has_role(user, "plate") and not any(r in (user.work_roles or []) for r in DESIGN_ROLES)
    return base.is_admin(user) or lallan or base.is_design_incharge(user)


def _last_plate_email(db: Session, o: SalesOrder):
    from app.models import OrderEvent

    return db.scalar(select(OrderEvent).where(OrderEvent.order_id == o.id, OrderEvent.action == "order.plate_emailed")
                     .order_by(OrderEvent.id.desc()).limit(1))


def _resend_blocker(db: Session, o: SalesOrder) -> str | None:
    """Why this order can't go back to 'Ready to send plate' (None = it can)."""
    if o.stage != "production" or o.plate_status != "sent":
        return "Only an order that went to Production with the plate e-mail can be sent again."
    if _last_plate_email(db, o) is None:
        return "This plate wasn't sent by e-mail."
    started = [PROCESSES[p.process]["label"] for p in processes(db, o)
               if p.status not in PLANNING and p.status != NOT_REQUIRED]
    if started:
        return f"Production has already started ({', '.join(started)}). Use Set stage instead."
    return None


def can_resend_plate(db: Session, user: User, o: SalesOrder) -> bool:
    return _can_resend_role(user) and _resend_blocker(db, o) is None


def resend_plate(db: Session, user: User, o: SalesOrder, reason: str, *, ip: str | None) -> SalesOrder:
    if not _can_resend_role(user):
        raise ForbiddenError("Only the Boss, Lallan Sir or the Designer In-charge can do this.")
    reason = (reason or "").strip()
    if len(reason) < 3:
        raise ServiceError("Write why the plate must be sent again (e.g. the e-mail bounced).", field="reason")
    from app.services import plate_team

    todo = [o]
    ev = _last_plate_email(db, o)
    # the linked order / print group that went in the same e-mail comes back with it
    others = []
    if o.plate_pair_id:
        others.append(db.get(SalesOrder, o.plate_pair_id))
    if o.print_group_id:
        others += list(db.scalars(select(SalesOrder).where(SalesOrder.print_group_id == o.print_group_id,
                                                           SalesOrder.id != o.id)))
    for p in others:
        if p is None or p.stage != "production" or _resend_blocker(db, p) is not None:
            continue
        pev = _last_plate_email(db, p)
        if ev is not None and pev is not None and (pev.details or {}).get("gmail_id") == (ev.details or {}).get("gmail_id"):
            todo.append(p)
    for x in todo:
        why = _resend_blocker(db, x)
        if why:
            raise ServiceError(f"{x.order_code}: {why}")
        xev = _last_plate_email(db, x)
        printer = ((xev.details or {}).get("printer") if xev else None)
        from app.services.plate_records import mark_failed

        mark_failed(db, (xev.details or {}).get("gmail_id") if xev else None, x.id)  # v2.112: plates entered again
        for pr in processes(db, x):  # undo the printer the e-mail filled in (only while nothing started)
            if pr.process == "printing" and pr.status == "pending" and printer and pr.vendor_name == printer:
                pr.vendor_id = pr.vendor_name = pr.vendor_contact = None
        before = (x.stage, x.stage_status)
        old_vendor = x.plate_vendor_name
        x.stage, x.stage_status = "plate", READY_TO_SEND
        x.plate_status = "pending"
        x.plate_sent_at = x.plate_started_at = None
        x.plate_vendor_id = x.plate_vendor_name = None
        x.plate_vendor_sent_on = None
        x.plate_sent_backdated = False
        x.production_started_at = None
        x.delay_alerted_at = None
        base._event(db, x, user, "order.plate_resend", remarks=reason, frm=before, ip=ip,
                    details={"vendor": old_vendor, "email": (xev.details or {}).get("email") if xev else None,
                             "with": [y.order_code for y in todo if y is not x]})
    to = {u.id for u in base.people_with_role(db, "designer_incharge")} | ({plate_team.owner_id(o)} - {None})
    to.discard(user.id)
    codes = " + ".join(x.order_code for x in todo)
    base._notify(db, list(to), type="order.plate",
                 title=f"Plate e-mail failed — send again: {codes}",
                 body=f"{o.customer_name}: {reason} (by {user.full_name}). Back in 'Ready to send plate'. "
                      "Check the plate vendor's e-mail address before sending.", order=o, actor=user)
    db.flush()
    return o
