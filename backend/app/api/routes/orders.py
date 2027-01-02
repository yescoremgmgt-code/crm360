"""Sales Order to Dispatch API (Phase O1). Permission checks live in services/orders.py."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, File, Form, Query, Request, UploadFile, status
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep, client_ip
from app.models import SalesOrder, User
from app.schemas.orders import (
    ApproveIn,
    CallIn,
    CallOut,
    AssignDateIn,
    ChangeDesignerIn,
    DecisionIn,
    DesignOverview,
    DesignStatusIn,
    DispatchDecisionIn,
    DispatchIn,
    DispatchOut,
    ApprovalOut,
    FulfilmentOverview,
    PackagingIn,
    PackagingOut,
    FileRef,
    PlateIn,
    PlateOut,
    ProcessIn,
    ProcessOut,
    ProductionOverview,
    StatusOption,
    PermissionOut,
    ReasonIn,
    RemarksIn,
    VersionOut,
    CancelIn,
    OrderCreate,
    OrderEventOut,
    OrderFileOut,
    OrderListItem,
    OrderOut,
    OrderPage,
    OrderUpdate,
    RejectIn,
    VendorIn,
    VendorOut,
)
from app.schemas.task import UserBrief
from app.services.order_analytics import local_date as order_local_date
from app.services import freight as fr
from app.services import order_boards as boards
from app.services import order_design as design
from app.services import order_fulfilment as ful
from app.services import order_production as prod
from app.services import orders as svc
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

router = APIRouter(tags=["orders"])


def _brief(u: User | None) -> UserBrief | None:
    return UserBrief.model_validate(u) if u else None


def _list_item(o: SalesOrder) -> dict:
    return dict(
        id=o.id, order_code=o.order_code, is_old=o.is_old, stage=o.stage, stage_status=o.stage_status,
        stage_label=svc.STAGES.get(o.stage, o.stage), status_label=svc.status_label(o.stage, o.stage_status),
        priority=o.priority, customer_name=o.customer_name, customer_company=o.customer_company,
        customer_phone=o.customer_phone, city=o.city, product=o.product, quantity=o.quantity, unit=o.unit,
        delivery_date=o.delivery_date, salesperson=_brief(o.salesperson), designer=_brief(o.designer),
        submitted_at=o.submitted_at, updated_at=o.updated_at, created_at=o.created_at, call_due_at=o.call_due_at,
        call_status=o.call_status, first_call_at=o.first_call_at, call_missed_at=o.call_missed_at,
        design_rejections=o.design_rejections, items_count=max(1, len(o.items)),
        order_date=o.old_order_date or order_local_date(o.created_at),
        pay_later=o.pay_later, pay_due=_pay_due(o), pay_later_reason=o.pay_later_reason,
        inactive_at=o.inactive_at,  # v2.51
        order_type=o.order_type or "printing",  # v2.54
    )


def _out(db, user: User, o: SalesOrder) -> OrderOut:
    db.refresh(o)
    extra = {f: getattr(o, f) for f in (
        "customer_alt_phone", "customer_email", "billing_address", "shipping_address", "state", "pincode", "gstin",
        "product_details", "finished_size", "paper_type", "gsm", "paper_size", "printing_colours", "printing_sides",
        "lamination", "lamination_sides", "finishing", "file_options", "design_type", "design_requirements",
        "reference_order_code", "delivery_mode", "delivery_charges", "delivery_instructions", "special_instructions", "submit_count",
        "management_rejections", "was_modified", "reviewed_at", "review_remarks", "designer_assigned_at",
        "cancelled_at", "cancel_reason", "last_call_at", "next_callback_at", "extra_attempts_granted",
        "extra_attempts_used", "approved_version_id", "design_approved_at", "sales_reviewed_at", "sales_review_remarks",
        "rate", "amount_total", "advance", "old_order_no", "old_order_date", "tax_mode", "taxable_total", "gst_total",
        "sp_modify_state", "sp_modify_reason", "sp_modify_at", "sp_modify_until",  # v2.45.2: the modify request
    )}
    from app.services import order_payments as _op

    _sum = _op.summary(db, o)
    extra["paid_verified"] = _sum["verified"]
    extra["paid_received"] = _sum["received"]  # v2.73: all payments entered (not rejected)
    extra["paid_excess"] = _sum["excess"]
    from app.models import Invoice

    inv = db.scalar(select(Invoice).where(Invoice.order_id == (o.parent_id or o.id), Invoice.status == "issued"))  # v2.108
    extra["bill"] = ({"id": inv.id, "invoice_no": inv.invoice_no, "invoice_date": inv.invoice_date,
                      "grand_total": inv.grand_total} if inv else None)
    # v2.73: the balance is what is still due after every payment entered (was: order amount minus the typed advance)
    extra["balance"] = _sum["balance"]
    extra["approved_designs"] = design.approved_designs(o)  # v2.28
    from app.services import order_inactive as _ina

    extra["inactive_info"] = _ina.status(db, o, user)  # v2.51
    from app.services import plate_team as _pt

    extra["plate_info"] = _pt.info(db, user, o)  # v2.97
    from app.services import order_parts as _parts

    extra["parts_info"] = _parts.info(db, o)  # v2.108
    extra["no_plate"] = bool(o.no_plate)  # v2.109
    # v2.54.2: order_type comes from _list_item (sending it twice broke every order page)
    if o.repeat_of_id:
        _r = db.get(SalesOrder, o.repeat_of_id)
        extra["repeat_of"] = {"id": _r.id, "order_code": _r.order_code} if _r else None
    from app.services import order_items as oi

    extra["items"] = [oi.item_dict(it) for it in o.items] or [oi.from_order(o) | {"position": 1}]
    return OrderOut(
        **_list_item(o), **extra, reviewed_by=_brief(o.reviewed_by), created_by=_brief(o.created_by),
        sales_reviewed_by=_brief(o.sales_reviewed_by),
        can=svc.permissions(user, o),
    )


# ----------------------------------------------------------------------------- reference data

@router.get("/orders/meta")
def meta(user: CurrentUser, db: DbDep) -> dict:
    """Labels, choices and who can do what — used by the order screens."""
    return {
        "stages": svc.STAGES,
        "statuses": svc.STATUSES,
        "work_roles": svc.WORK_ROLES,
        "vendor_services": svc.VENDOR_SERVICES,
        "file_categories": sorted(svc.FILE_CATEGORIES),
        "file_options": svc.FILE_OPTIONS,
        "my_roles": ["*"] if svc.is_admin(user) else list(user.work_roles or []),
        "can_create": svc.has_role(user, "salesperson") or svc.has_role(user, "management"),
        "is_management": svc.has_role(user, "management"),
        "is_escalation": svc.has_role(user, "design_escalation"),
        "is_production": svc.is_admin(user) or prod.is_production_member(user),
        "is_packaging": svc.has_role(user, "packaging_incharge"),
        "is_dispatch": svc.has_role(user, "dispatch"),
        "can_manage_vendors": svc.can_manage_vendors(user),
        "designers": [_brief(u) for u in svc.people_with_role(db, "designer")],
        "salespeople": [_brief(u) for u in svc.people_with_role(db, "salesperson")],
    }


@router.get("/orders/customer-history")
def customer_history(phone: str, user: CurrentUser, db: DbDep) -> list[dict]:
    return [
        {"id": o.id, "order_code": o.order_code, "customer_name": o.customer_name, "customer_company": o.customer_company,
         "product": o.product, "quantity": o.quantity, "created_at": o.created_at, "billing_address": o.billing_address,
         "shipping_address": o.shipping_address, "city": o.city, "state": o.state, "pincode": o.pincode,
         "gstin": o.gstin, "customer_email": o.customer_email}
        for o in svc.customer_history(db, user, phone)
    ]


# ----------------------------------------------------------------------------- orders

@router.get("/orders", response_model=OrderPage)
def list_orders(
    user: CurrentUser,
    db: DbDep,
    q: str | None = Query(default=None, max_length=100),
    stage: str | None = None,
    status_: str | None = Query(default=None, alias="status"),
    salesperson_id: int | None = None,
    designer_id: int | None = None,
    scope: str | None = Query(default=None,
                              pattern="^(mine|review|assigned|permission|queue|design_done|modify_requests|inactive)$"),
    include_closed: bool = True,
    hide_inactive: bool = False,  # v2.53
    old: str | None = Query(default=None, pattern="^(only|exclude)$"),
    date_field: str = Query(default="order", pattern="^(order|delivery)$"),
    start: date | None = None,
    end: date | None = None,
    payment_due: bool = False,  # v2.37: credit orders not fully paid
    order_type: str | None = Query(default=None, pattern="^(printing|digital)$"),  # v2.81
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
):
    if start and end and start > end:
        raise ServiceError("The 'from' date is after the 'to' date.", field="start")
    f = svc.OrderFilters(q=q, stage=stage, status=status_, salesperson_id=salesperson_id,
                         designer_id=designer_id, scope=scope, include_closed=include_closed, old=old,
                         date_field=date_field, start=start, end=end, payment_due=payment_due,
                         hide_inactive=hide_inactive, order_type=order_type)
    rows, total, page, size = svc.list_orders(db, user, f, page=page, page_size=page_size)
    extra = svc.amount_sum(db, user, f) if svc.sees_all(user) else {}
    return OrderPage(items=[OrderListItem(**_list_item(o)) for o in rows], total=total, page=page, page_size=size,
                     **extra)


@router.get("/orders/counts")
def order_counts(user: CurrentUser, db: DbDep) -> dict:
    return svc.counts(db, user)


@router.post("/orders", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(payload: OrderCreate, request: Request, user: CurrentUser, db: DbDep):
    o = svc.create_order(db, user, payload, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/import/preview")
async def import_preview(request: Request, user: CurrentUser, db: DbDep, files: list[UploadFile] = File(...)) -> dict:
    """v2.8: read old sale order PDFs (or a zip) and show what would be imported. Nothing is saved yet."""
    from app.services import order_import as imp

    if not imp.can_import(user):
        raise ForbiddenError("Only the Boss and management can import old orders.")
    got: list[tuple[str, bytes]] = []
    total = 0
    for f in files[: imp.MAX_FILES + 1]:
        data = await f.read()
        total += len(data)
        if total > 500 * 1024 * 1024:
            raise ServiceError("The upload is too big (500 MB at most). Import in smaller batches.")
        got.append((f.filename or "order.pdf", data))
    return jsonable_encoder(imp.preview(db, user, got))


class ImportCommitIn(BaseModel):
    token: str = Field(min_length=32, max_length=32)
    salespeople: dict[int, int] = Field(default_factory=dict)  # row index → salesperson id (for unmatched names)
    skip: list[int] = Field(default_factory=list)
    edits: dict[int, dict] = Field(default_factory=dict)  # v2.20: row index → corrected values


class ImportCheckIn(BaseModel):
    token: str = Field(min_length=32, max_length=32)
    index: int = Field(ge=0)
    values: dict
    other_nos: list[str] = Field(default_factory=list, max_length=1000)  # old order nos of the other rows


@router.post("/orders/import/check")
def import_check(payload: ImportCheckIn, user: CurrentUser, db: DbDep) -> dict:
    """v2.20: check one corrected old order before import (nothing is saved)."""
    from app.services import order_import as imp

    imp.pdf_path(user, payload.token, payload.index)  # the upload must still exist and be yours
    vals, no, od = imp.check_edit(db, payload.values, other_nos=set(payload.other_nos))
    items = vals.get("items") or []
    return jsonable_encoder({"ok": True, "old_order_no": no, "old_order_date": od, "customer_name": vals.get("customer_name"),
                             "customer_phone": vals.get("customer_phone"), "product": items[0]["product"] if items else None,
                             "quantity": items[0].get("quantity") if items else None,
                             "unit": items[0].get("unit") if items else None, "items": len(items),
                             "amount_total": vals.get("amount_total"), "advance": vals.get("advance")})


@router.get("/orders/import/{token}/{index}/file")
def import_file(token: str, index: int, user: CurrentUser, page: int = 0, image: bool = False):
    """v2.20: the original PDF of one row (or one page of it as a picture), to compare while correcting."""
    from fastapi.responses import FileResponse, Response

    from app.services import order_import as imp

    path = imp.pdf_path(user, token, index)
    headers = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
    if image:
        png, pages = imp.page_image(path, page)
        return Response(content=png, media_type="image/png", headers={**headers, "X-Page-Count": str(pages)})
    return FileResponse(path, media_type="application/pdf", content_disposition_type="inline", headers=headers)


@router.post("/orders/import/commit")
def import_commit(payload: ImportCommitIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import order_import as imp

    out = imp.commit(db, user, payload.token, payload.salespeople, set(payload.skip), ip=client_ip(request),
                     edits=payload.edits)
    db.commit()
    return out


@router.post("/bank/statements")
async def upload_statement(request: Request, user: CurrentUser, db: DbDep, file: UploadFile = File(...)) -> dict:
    """v2.10: upload a bank statement; payments are matched straight away."""
    from app.services import bank_reconcile as bank

    data = await file.read(bank.MAX_BYTES + 1)
    out = bank.upload(db, user, file.filename or "statement.xls", data, ip=client_ip(request))
    db.commit()
    return jsonable_encoder(out)


@router.get("/bank/overview")
def bank_overview(user: CurrentUser, db: DbDep) -> dict:
    from app.services import bank_reconcile as bank

    return jsonable_encoder(bank.overview(db, user))


@router.get("/payments/to-check")
def payments_to_check(user: CurrentUser, db: DbDep) -> list[dict]:
    """v2.9: payment proofs waiting for the Boss / Accounts."""
    from app.services import order_payments as pay

    return jsonable_encoder(pay.to_check(db, user))


@router.get("/payments/needed")
def payments_needed(user: CurrentUser, db: DbDep) -> list[dict]:
    """v2.9: my orders waiting for a payment proof from me."""
    from app.services import order_payments as pay

    return jsonable_encoder(pay.needed(db, user))


class PaymentCheckIn(BaseModel):
    verify: bool
    reason: str | None = Field(default=None, max_length=1000)


@router.get("/payments/to-verify")
def payments_to_verify(user: CurrentUser, db: DbDep) -> list[dict]:
    """v2.26: every payment still waiting for a check (Boss and Accounts)."""
    from app.services import order_payments as pay

    return jsonable_encoder(pay.to_verify(db, user))


@router.get("/payments/checked")
def payments_checked(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None) -> dict:
    """v2.47: payments verified / rejected between two days (default today) — Boss and Accounts."""
    from app.services import order_payments as pay
    from app.services.tasks import today

    s_, e_ = start or end or today(), end or start or today()
    return jsonable_encoder(pay.checked_list(db, user, s_, e_))


@router.get("/payments/checked.xlsx")
def payments_checked_xlsx(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None):
    from urllib.parse import quote

    from fastapi.responses import Response

    from app.services import order_payments as pay
    from app.services.tasks import today

    s_, e_ = start or end or today(), end or start or today()
    body, name = pay.checked_excel(db, user, s_, e_)
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename=\"payments.xlsx\"; filename*=UTF-8''{quote(name)}",
                             "Cache-Control": "private, no-store"})


@router.post("/payments/{payment_id}/check")
def check_payment(payment_id: int, payload: PaymentCheckIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import order_payments as pay

    p = pay.check(db, user, payment_id, verify=payload.verify, reason=payload.reason, ip=client_ip(request))
    db.commit()
    o = db.get(SalesOrder, p.order_id)
    return jsonable_encoder(pay.summary(db, o, user))


@router.get("/orders/design-reviews")
def design_reviews(user: CurrentUser, db: DbDep) -> list[dict]:
    """v2.7: designs waiting for this person (salesperson review / plate), shown on the dashboard."""
    return boards.review_boxes(db, user)


@router.get("/orders/my-plate")
def my_plate(user: CurrentUser, db: DbDep) -> list[dict]:
    """v2.7: plate progress of the designer's own orders (view-only)."""
    return boards.designer_plate(db, user)


@router.get("/orders/salesperson-stats")
def salesperson_stats(user: CurrentUser, db: DbDep) -> dict:
    """v2.8.1: order numbers per salesperson (Boss / management)."""
    return jsonable_encoder({str(k): v for k, v in boards.salesperson_stats(db, user).items()})


@router.get("/boards/vendors")
def vendors_board(user: CurrentUser, db: DbDep) -> dict:
    return boards.vendors_board(db, user)


@router.get("/boards/designers")
def designers_board(user: CurrentUser, db: DbDep) -> dict:
    return boards.designers_board(db, user)


@router.get("/boards/plates")
def plates_board(user: CurrentUser, db: DbDep) -> dict:
    """v2.90: every plate-stage order, per designer and per step."""
    return boards.plates_board(db, user)


@router.get("/boards/my-plates")
def my_plates_board(user: CurrentUser, db: DbDep) -> dict:
    """v2.90: a designer's own plate-stage orders."""
    return boards.plates_board(db, user, mine=True)


@router.get("/boards/my-design")
def my_design_board(user: CurrentUser, db: DbDep) -> dict:
    """v2.55: a designer's own jobs (Active / Inactive), same cards as the Designers board."""
    return boards.designers_board(db, user, mine=True)


@router.get("/orders/{order_id}", response_model=OrderOut)
def get_order(order_id: int, user: CurrentUser, db: DbDep):
    return _out(db, user, svc.get_order(db, user, order_id))


@router.patch("/orders/{order_id}", response_model=OrderOut)
def update_order(order_id: int, payload: OrderUpdate, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    svc.update_order(db, user, o, payload, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/submit", response_model=OrderOut)
def submit_order(order_id: int, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    svc.submit_order(db, user, o, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/reject", response_model=OrderOut)
def reject_order(order_id: int, payload: RejectIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    svc.reject_order(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/approve", response_model=OrderOut)
def approve_order(order_id: int, payload: ApproveIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    svc.approve_order(db, user, o, payload.designer_id, payload.remarks, ip=client_ip(request),
                      assigned_at=payload.assigned_at)
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/cancel", response_model=OrderOut)
def cancel_order(order_id: int, payload: CancelIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    svc.cancel_order(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


def _clean_changes(changes) -> list[dict]:
    """One odd history entry must never stop the whole timeline from opening."""
    out = []
    for c in changes or []:
        if not isinstance(c, dict):
            continue
        out.append({"field": str(c.get("field") or c.get("label") or "?"), "label": str(c.get("label") or c.get("field") or ""),
                    "old": None if c.get("old", c.get("from")) is None else str(c.get("old", c.get("from"))),
                    "new": None if c.get("new", c.get("to")) is None else str(c.get("new", c.get("to")))})
    return out


@router.get("/orders/{order_id}/events", response_model=list[OrderEventOut])
def order_events(order_id: int, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    return [
        OrderEventOut(
            id=e.id, action=e.action, label=svc.ACTION_LABELS.get(e.action, e.action), actor=_brief(e.actor),
            from_stage=e.from_stage or None, from_status=e.from_status or None,
            to_stage=e.to_stage, to_status=e.to_status, remarks=e.remarks,
            changes=_clean_changes(e.changes), details=e.details or {}, created_at=e.created_at,
        )
        for e in svc.events(db, o)
    ]


# ----------------------------------------------------------------------------- files

@router.get("/orders/{order_id}/files", response_model=list[OrderFileOut])
def order_files(order_id: int, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    return [
        OrderFileOut(id=f.id, order_id=f.order_id, category=f.category, original_filename=f.original_filename, content_type=f.content_type,
                     size_bytes=f.size_bytes, uploaded_by=_brief(f.uploaded_by), created_at=f.created_at,
                     can_delete=svc.can_delete_file(user, f, o, db),
                     view_only=not boards.can_download(db, user, o, f))
        for f in svc.list_files(db, o)
    ]


@router.post("/orders/{order_id}/files", response_model=OrderFileOut, status_code=status.HTTP_201_CREATED)
async def upload_order_file(
    order_id: int, request: Request, user: CurrentUser, db: DbDep,
    file: UploadFile = File(...), category: str = Form(default="order"),
):
    o = svc.get_order(db, user, order_id)
    f = await svc.add_file(db, user, o, file, category, ip=client_ip(request))
    db.commit()
    return OrderFileOut(id=f.id, order_id=f.order_id, category=f.category, original_filename=f.original_filename,
                        content_type=f.content_type, size_bytes=f.size_bytes, uploaded_by=_brief(user),
                        created_at=f.created_at, can_delete=True)


@router.get("/orders/{order_id}/pdf")
def order_pdf(order_id: int, user: CurrentUser, db: DbDep, download: bool = True):
    """v2.13: the sales order as a PDF (customer copy, with prices)."""
    from app.services import order_pdf as op

    o = svc.get_order(db, user, order_id)
    body = op.pdf(db, user, o)
    kind = "attachment" if download else "inline"
    return Response(content=body, media_type="application/pdf",
                    headers={"Content-Disposition": op.disposition(kind, op.filename(o)), "Cache-Control": "no-store"})


@router.get("/order-files/{file_id}/download")
def download_order_file(file_id: int, user: CurrentUser, db: DbDep, inline: bool = False,
                        w: int | None = Query(default=None, ge=1, le=4000)):
    f, path = svc.get_file(db, user, file_id)
    o = db.get(SalesOrder, f.order_id)
    if not boards.can_download(db, user, o, f):
        raise ForbiddenError("Design files are view-only for you. Open the order to see the design.")
    if inline and w:  # v2.119: a small copy for previews on phones (the full picture when tapped)
        from app.services import thumbs

        small = thumbs.thumb(path, f"of{f.id}", f.content_type, w)
        if small:
            return FileResponse(small[0], media_type=small[1], content_disposition_type="inline",
                                filename=f"preview-{f.id}.jpg",
                                headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=604800",
                                         "Content-Security-Policy": "sandbox; default-src 'none'"})
    headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"}
    # v2.34.1: ?inline=1 shows a photo or PDF in the page (payment proofs in a lightbox) instead of downloading it
    show = inline and (f.content_type.startswith("image/") or f.content_type == "application/pdf")
    if show and f.content_type.startswith("image/"):
        # (no sandbox for PDFs: Chrome refuses to show a PDF inside a sandboxed frame)
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return FileResponse(
        path, media_type=f.content_type, filename=f.original_filename,
        content_disposition_type="inline" if show else "attachment", headers=headers,
    )


@router.delete("/order-files/{file_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_order_file(file_id: int, request: Request, user: CurrentUser, db: DbDep):
    svc.delete_file(db, user, file_id, ip=client_ip(request))
    db.commit()
    from app.services import thumbs

    thumbs.forget(f"of{file_id}")  # v2.119: its small copies
    return Response(status_code=204)


# ----------------------------------------------------------------------------- vendors

@router.get("/vendors", response_model=list[VendorOut])
def list_vendors(user: CurrentUser, db: DbDep, service: str | None = None, include_inactive: bool = False):
    if include_inactive and not svc.can_manage_vendors(user):
        raise ForbiddenError("Only management can see inactive vendors.")
    return svc.list_vendors(db, service=service, include_inactive=include_inactive)


@router.post("/vendors", response_model=VendorOut, status_code=status.HTTP_201_CREATED)
def create_vendor(payload: VendorIn, user: CurrentUser, db: DbDep):
    v = svc.save_vendor(db, user, payload)
    db.commit()
    return v


@router.put("/vendors/{vendor_id}", response_model=VendorOut)
def update_vendor(vendor_id: int, payload: VendorIn, user: CurrentUser, db: DbDep):
    from app.models import Vendor

    v = db.get(Vendor, vendor_id)
    if v is None:
        raise NotFoundError("Vendor not found.")
    v = svc.save_vendor(db, user, payload, v)
    db.commit()
    return v


# ----------------------------------------------------------------------------- Phase O2: call, design, sales review

def _pay_due(o) -> Decimal | None:
    """v2.37: how much a credit order still owes (None for normal orders)."""
    if not o.pay_later or o.amount_total is None or o.amount_total <= 0:
        return None
    from sqlalchemy.orm import object_session

    from app.services import order_payments as pay

    db = object_session(o)
    return pay.due_amount(db, o) if db is not None else None


def _fref(f) -> FileRef | None:
    return FileRef(id=f.id, original_filename=f.original_filename, content_type=f.content_type,
                   size_bytes=f.size_bytes) if f else None


@router.get("/orders/{order_id}/design", response_model=DesignOverview)
def design_overview(order_id: int, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    data = design.overview(db, o)
    return DesignOverview(
        calls=[CallOut(id=c.id, outcome=c.outcome, outcome_label=design.CALL_OUTCOMES.get(c.outcome, c.outcome),
                       called_at=c.called_at, remarks=c.remarks, callback_at=c.callback_at, designer=_brief(c.designer))
               for c in data["calls"]],
        versions=[VersionOut(id=v.id, version_no=v.version_no, file=_fref(v.file), note=v.note, channel=v.channel,
                             channel_label=design.CHANNELS.get(v.channel, v.channel), sent_by=_brief(v.sent_by),
                             sent_at=v.sent_at, used_permission=v.used_permission, result=v.result, feedback=v.feedback,
                             result_at=v.result_at, result_by=_brief(v.result_by), proof_file=_fref(v.proof_file),
                             item_ids=list(v.item_ids or []),
                             files=[_fref(x) for x in design.version_files(v)])
                  for v in data["versions"]],
        permissions=[PermissionOut(id=p.id, requested_by=_brief(p.requested_by), reason=p.reason,
                                   requested_at=p.requested_at, rejections_at_request=p.rejections_at_request,
                                   status=p.status, decided_by=_brief(p.decided_by), decided_at=p.decided_at,
                                   decision_remarks=p.decision_remarks, item_id=p.item_id)
                     for p in data["permissions"]],
        items=design.items_out(db, o),
        rejections=o.design_rejections, free_rejections=design.FREE_REJECTIONS,
        extra_granted=o.extra_attempts_granted, extra_used=o.extra_attempts_used,
        sends_allowed=design.sends_allowed(o), call_outcomes=design.CALL_OUTCOMES, channels=design.CHANNELS,
    )


@router.get("/orders/{order_id}/design/preview")
def design_preview(order_id: int, user: CurrentUser, db: DbDep, version: int | None = None, file: int | None = None,
                   w: int | None = Query(default=None, ge=1, le=4000)):
    """View-only: shown inline, never saved by the browser's cache. v2.36: ?file= picks one file of the proof.
    v2.119: ?w= sends a smaller copy for the on-page view (the zoom view asks for the full picture)."""
    _, f, path = boards.preview_file(db, user, order_id, version, file)
    if w:
        from app.services import thumbs

        small = thumbs.thumb(path, f"of{f.id}", f.content_type, w)
        if small:
            return FileResponse(small[0], media_type=small[1], content_disposition_type="inline", filename="design-preview",
                                headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store, max-age=0",
                                         "X-Robots-Tag": "noindex"})
    return FileResponse(
        path, media_type=f.content_type, content_disposition_type="inline", filename="design-preview",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store, max-age=0",
                 "X-Robots-Tag": "noindex"},
    )


@router.get("/orders/{order_id}/payments")
def order_payments(order_id: int, user: CurrentUser, db: DbDep) -> dict:
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    return jsonable_encoder(pay.summary(db, o, user))


@router.post("/orders/{order_id}/payments")
async def add_payment(
    order_id: int, request: Request, user: CurrentUser, db: DbDep,
    file: UploadFile = File(...), amount: Decimal = Form(..., gt=0, le=1_000_000_000),
    mode: str = Form(..., max_length=12), paid_on: date = Form(...),
    reference: str | None = Form(default=None, max_length=80), note: str | None = Form(default=None, max_length=1000),
    checkpoint: str | None = Form(default=None, max_length=10),  # v2.43: the Boss chooses advance / 2nd / final
    approved_by: str | None = Form(default=None, max_length=40),  # v2.113: who approved the payment
) -> dict:
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    await pay.add(db, user, o, file, amount=amount, mode=mode, paid_on=paid_on, reference=reference, note=note,
                  ip=client_ip(request), checkpoint=checkpoint or None, approved_by=approved_by)
    db.commit()
    return jsonable_encoder(pay.summary(db, o, user))


@router.post("/orders/{order_id}/payments/manual")
async def add_payment_manual(
    order_id: int, request: Request, user: CurrentUser, db: DbDep,
    file: UploadFile | None = File(default=None), amount: Decimal = Form(..., gt=0, le=1_000_000_000),
    mode: str = Form(..., max_length=12), paid_on: date = Form(...),
    reference: str | None = Form(default=None, max_length=80), note: str | None = Form(default=None, max_length=1000),
    checkpoint: str | None = Form(default=None, max_length=10), approved_by: str | None = Form(default=None, max_length=40),
) -> dict:
    """v2.115: a cash / manual payment without a screenshot (receipt photo optional); counts once verified."""
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    await pay.add_manual(db, user, o, file, amount=amount, mode=mode, paid_on=paid_on, reference=reference, note=note,
                         ip=client_ip(request), checkpoint=checkpoint or None, approved_by=approved_by)
    db.commit()
    return jsonable_encoder(pay.summary(db, o, user))


class LinkOrdersIn(BaseModel):  # v2.115
    order_ids: list[int] = Field(min_length=1, max_length=20)


@router.get("/orders/{order_id}/payments/link-candidates")
def payment_link_candidates(order_id: int, user: CurrentUser, db: DbDep) -> dict:
    """v2.115: the client's other orders (same phone / GSTIN) that can be linked with this one."""
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    return jsonable_encoder({"orders": pay.link_candidates(db, user, o)})


@router.post("/orders/{order_id}/payments/link")
def payment_link(order_id: int, payload: LinkOrdersIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    """v2.115: link the client's orders in the ledger — their payments are checked together."""
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    pay.link(db, user, o, payload.order_ids, ip=client_ip(request))
    db.commit()
    return jsonable_encoder(pay.summary(db, o, user))


@router.post("/orders/{order_id}/payments/unlink")
def payment_unlink(order_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    pay.unlink(db, user, o, ip=client_ip(request))
    db.commit()
    return jsonable_encoder(pay.summary(db, o, user))


@router.post("/payments/read-proof")
async def read_payment_proof(user: CurrentUser, file: UploadFile = File(...)) -> dict:
    """v2.35: read the UTR / reference / cheque number from a payment screenshot (Groq vision AI), before saving."""
    import asyncio
    import hashlib

    from app.core.config import get_settings
    from app.services import proof_reader

    data = await file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    if len(data) > get_settings().max_upload_mb * 1024 * 1024:
        return {"status": "failed", "reference": None, "message": "The file is too large."}
    ctype = (file.content_type or "").lower()
    if data[:4] == b"%PDF":
        ctype = "application/pdf"
    if not (ctype.startswith("image/") or ctype == "application/pdf"):
        return {"status": "failed", "reference": None, "message": "The proof must be a photo (JPG/PNG) or a PDF."}
    return jsonable_encoder(await asyncio.to_thread(proof_reader.read, data, ctype, hashlib.sha256(data).hexdigest()))


class NoProofIn(BaseModel):
    amount: Decimal = Field(gt=0, le=1_000_000_000)
    mode: str = Field(max_length=12)
    paid_on: date
    reference: str | None = Field(default=None, max_length=80)
    reason: str = Field(min_length=3, max_length=500)
    checkpoint: str | None = Field(default=None, max_length=10)  # v2.43


@router.post("/orders/{order_id}/payments/no-proof")
def add_payment_no_proof(order_id: int, payload: NoProofIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    """v2.27 (temporary): the Boss / management record a payment with no proof so a stuck order can move on."""
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    pay.add_without_proof(db, user, o, amount=payload.amount, mode=payload.mode, paid_on=payload.paid_on,
                          reference=payload.reference, reason=payload.reason, ip=client_ip(request),
                          checkpoint=payload.checkpoint or None)
    db.commit()
    return jsonable_encoder(pay.summary(db, o, user))


class WaiveSecondIn(BaseModel):  # v2.113
    reason: str = Field(min_length=3, max_length=500)


@router.post("/orders/{order_id}/payments/waive-second")
def waive_second_payment(order_id: int, payload: WaiveSecondIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    """v2.113: the Boss / Lallan Sir allow sending to the plate vendor / printer without a 2nd payment proof."""
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    pay.waive_second(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return jsonable_encoder(pay.summary(db, o, user))


class NoProofSettingIn(BaseModel):
    enabled: bool


@router.get("/payments/no-proof-setting")
def no_proof_setting(user: CurrentUser, db: DbDep) -> dict:
    from app.services import order_payments as pay

    return {"enabled": pay.no_proof_enabled(db)}


@router.put("/payments/no-proof-setting")
def set_no_proof_setting(payload: NoProofSettingIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import order_payments as pay

    out = pay.set_no_proof_enabled(db, user, payload.enabled, ip=client_ip(request))
    db.commit()
    return {"enabled": out}


@router.post("/payments/{payment_id}/edit")
async def edit_payment(
    payment_id: int, request: Request, user: CurrentUser, db: DbDep,
    file: UploadFile | None = File(default=None), amount: Decimal = Form(..., gt=0, le=1_000_000_000),
    mode: str = Form(..., max_length=12), paid_on: date = Form(...),
    reference: str | None = Form(default=None, max_length=80), note: str | None = Form(default=None, max_length=1000),
    reason: str | None = Form(default=None, max_length=1000),
) -> dict:
    """v2.14: fix an unchecked payment (salesperson) or correct a checked one (Boss / Accounts, with a reason)."""
    from app.services import order_payments as pay

    p = await pay.edit(db, user, payment_id, file if file is not None and file.filename else None, amount=amount, mode=mode, paid_on=paid_on, reference=reference,
                       note=note, reason=reason, ip=client_ip(request))
    db.commit()
    o = svc.get_order(db, user, p.order_id)
    return jsonable_encoder(pay.summary(db, o, user))


class PayLaterIn(BaseModel):
    on: bool
    reason: str | None = Field(default=None, max_length=500)


@router.post("/orders/{order_id}/pay-later", response_model=OrderOut)
def set_pay_later(order_id: int, payload: PayLaterIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.37: the Boss, Satish Sir and Lallan Sir make an order a credit order (payment later)."""
    from app.services import order_payments as pay

    o = svc.get_order(db, user, order_id)
    pay.set_pay_later(db, user, o, payload.on, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class ModifyRequestIn(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


class ModifyDecisionIn(BaseModel):
    approve: bool
    reply: str | None = Field(default=None, max_length=500)


@router.post("/orders/{order_id}/modify-request", response_model=OrderOut)
def modify_request(order_id: int, payload: ModifyRequestIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.45: the salesperson asks the Boss / Satish / Lalan to allow a modification."""
    o = svc.get_order(db, user, order_id)
    svc.request_modify(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/modify-decision", response_model=OrderOut)
def modify_decision(order_id: int, payload: ModifyDecisionIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    svc.decide_modify(db, user, o, payload.approve, payload.reply, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class SetStageIn(BaseModel):
    stage: str = Field(max_length=30)
    designer_id: int | None = None
    dispatch_date: date | None = None
    remarks: str | None = Field(default=None, max_length=1000)


@router.get("/orders/{order_id}/stage-options")
def stage_options(order_id: int, user: CurrentUser, db: DbDep) -> dict:
    """v2.43: the stages the Boss can move this order forward to, and the designers to pick from."""
    from app.services import order_stage_jump as jump

    if not svc.has_role(user, "management"):
        raise ForbiddenError("Only the Boss, Satish Sir or Lalan Sir can set an order's stage directly.")
    o = svc.get_order(db, user, order_id)
    designers = [{"id": u.id, "name": u.full_name} for u in db.scalars(select(User).where(User.is_active.is_(True))
                                                                       .order_by(User.full_name))
                 if "designer" in (u.work_roles or [])]
    return {"options": jump.options(o), "designers": designers, "designer_id": o.designer_id}


@router.post("/orders/{order_id}/set-stage", response_model=OrderOut)
def set_stage(order_id: int, payload: SetStageIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.43: the Boss puts an order straight onto the stage it is really at (forward only, silent)."""
    from app.services import order_stage_jump as jump

    o = svc.get_order(db, user, order_id)
    jump.set_stage(db, user, o, payload.stage, designer_id=payload.designer_id, dispatch_date=payload.dispatch_date,
                   remarks=payload.remarks, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class InactiveIn(BaseModel):
    reason: str | None = Field(default=None, max_length=1000)


@router.post("/orders/{order_id}/inactive", response_model=OrderOut)
def mark_inactive(order_id: int, payload: InactiveIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.51: the Boss, Satish, Lalan or the order's designer marks an order in design inactive."""
    from app.services import order_inactive as ina

    o = svc.get_order(db, user, order_id)
    ina.mark_inactive(db, user, o, payload.reason or "", ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/active", response_model=OrderOut)
def mark_active(order_id: int, payload: InactiveIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.51: make an inactive order active again (the 5-working-day count starts again)."""
    from app.services import order_inactive as ina

    o = svc.get_order(db, user, order_id)
    ina.mark_active(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/client-responded", response_model=OrderOut)
def client_responded(order_id: int, payload: InactiveIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.51: the client replied on WhatsApp / phone — the 5-working-day count starts again."""
    from app.services import order_inactive as ina

    o = svc.get_order(db, user, order_id)
    ina.client_responded(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class PaymentDeleteIn(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/payments/{payment_id}/delete")
def delete_payment(payment_id: int, payload: PaymentDeleteIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    """v2.34.2: delete a wrong payment entry (reason recorded on the order timeline)."""
    from app.services import order_payments as pay

    o = pay.delete(db, user, payment_id, payload.reason, ip=client_ip(request))
    db.commit()
    o = svc.get_order(db, user, o.id)
    return jsonable_encoder(pay.summary(db, o, user))


@router.post("/orders/{order_id}/calls", response_model=OrderOut)
def log_call(order_id: int, payload: CallIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    design.log_call(db, user, o, outcome=payload.outcome, remarks=payload.remarks, called_at=payload.called_at,
                    callback_at=payload.callback_at, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/design/status", response_model=OrderOut)
def design_status(order_id: int, payload: DesignStatusIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    design.set_design_status(db, user, o, payload.status, payload.remarks, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/design/versions", response_model=OrderOut)
async def send_version(
    order_id: int, request: Request, user: CurrentUser, db: DbDep,
    file: UploadFile | None = File(default=None), note: str | None = Form(default=None, max_length=2000),
    channel: str = Form(default="whatsapp"),
    item_ids: str | None = Form(default=None, max_length=1000),  # v2.28: comma-separated product ids
    files: list[UploadFile] = File(default=[]),  # v2.36: several files in one proof
):
    o = svc.get_order(db, user, order_id)
    ids = [int(x) for x in (item_ids or "").split(",") if x.strip().isdigit()]
    await design.send_version(db, user, o, ([file] if file else []) + list(files), note=note, channel=channel,
                              ip=client_ip(request), item_ids=ids)
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/design/versions/{version_id}/files", response_model=OrderOut)
async def add_version_files(order_id: int, version_id: int, request: Request, user: CurrentUser, db: DbDep,
                            files: list[UploadFile] = File(...)):
    """v2.36: add a forgotten file to a proof that is still with the customer."""
    o = svc.get_order(db, user, order_id)
    await design.add_version_files(db, user, o, version_id, files, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/design/versions/{version_id}/response", response_model=OrderOut)
async def customer_response(
    order_id: int, version_id: int, request: Request, user: CurrentUser, db: DbDep,
    result: str = Form(..., pattern="^(approved|rejected)$"),
    feedback: str | None = Form(default=None, max_length=2000),
    proof: UploadFile | None = File(default=None),
):
    o = svc.get_order(db, user, order_id)
    await design.record_response(db, user, o, version_id, approved=result == "approved", feedback=feedback,
                                 proof=proof, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/design/permission", response_model=OrderOut)
def request_permission(order_id: int, payload: ReasonIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    design.request_permission(db, user, o, payload.reason, ip=client_ip(request),
                              item_id=payload.item_ids[0] if payload.item_ids else None)
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/design/permission/{request_id}", response_model=OrderOut)
def decide_permission(order_id: int, request_id: int, payload: DecisionIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    design.decide_permission(db, user, o, request_id, grant=payload.grant, remarks=payload.remarks, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/sales-review/approve", response_model=OrderOut)
def sales_approve(order_id: int, payload: RemarksIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    design.sales_approve(db, user, o, payload.remarks, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/sales-review/return", response_model=OrderOut)
def sales_return(order_id: int, payload: ReasonIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    design.sales_return(db, user, o, payload.reason, ip=client_ip(request), item_ids=payload.item_ids or None)
    db.commit()
    return _out(db, user, o)


class ClientChangeIn(BaseModel):  # v2.113
    item_id: int
    reason: str = Field(min_length=3, max_length=1000)


@router.post("/orders/{order_id}/design/client-change", response_model=OrderOut)
def client_change(order_id: int, payload: ClientChangeIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.113: the client asks for a change after approving — that product goes back to design (approval again)."""
    from app.services import order_parts

    o = svc.get_order(db, user, order_id)
    t = order_parts.client_change(db, user, o, payload.item_id, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, t)


class SendToReviewIn(BaseModel):  # v2.108
    item_ids: list[int] = Field(min_length=1, max_length=50)


@router.post("/orders/{order_id}/design/send-to-review", response_model=OrderOut)
def send_to_review(order_id: int, payload: SendToReviewIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.108: the designer sends approved products on to sales review — as a part when others are still in design."""
    from app.services import order_parts

    o = svc.get_order(db, user, order_id)
    order_parts.send_to_review(db, user, o, payload.item_ids, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class ChangeSalespersonIn(BaseModel):
    salesperson_id: int
    reason: str | None = Field(default=None, max_length=2000)


@router.post("/orders/{order_id}/salesperson", response_model=OrderOut)
def change_salesperson(order_id: int, payload: ChangeSalespersonIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.22: the Boss and management move an order to another salesperson (any stage)."""
    o = svc.get_order(db, user, order_id)
    svc.change_salesperson(db, user, o, payload.salesperson_id, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/designer", response_model=OrderOut)
def change_designer(order_id: int, payload: ChangeDesignerIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    design.change_designer(db, user, o, payload.designer_id, payload.reason, ip=client_ip(request),
                           assigned_at=payload.assigned_at)
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/designer-date", response_model=OrderOut)
def set_designer_date(order_id: int, payload: AssignDateIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.34.4: back-date when the designer was assigned (old jobs entered later)."""
    o = svc.get_order(db, user, order_id)
    svc.set_assigned_date(db, user, o, payload.assigned_at, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


# ----------------------------------------------------------------------------- Phase O3: plate & production

def _production(db, user: User, o: SalesOrder) -> ProductionOverview:
    rows = prod.processes(db, o)
    keyed = {r.process: r for r in rows}
    out = []
    for r in rows:
        spec = prod.PROCESSES[r.process]
        can = prod.can_update(user, r.process) and o.stage == "production"
        out.append(ProcessOut(
            process=r.process, label=spec["label"], role=spec["role"], service=spec["service"], status=r.status,
            status_label=prod.status_label(r.process, r.status),
            statuses=[StatusOption(key=k, label=v) for k, v in spec["statuses"].items()],
            finished=prod.is_finished(r), blocked_by=prod.blocked_by(keyed, r.process), skippable=spec["skippable"],
            can_update=can,
            can_skip=spec["skippable"] and o.stage == "production" and (can or svc.has_role(user, "plate")),
            vendor_id=r.vendor_id, vendor_name=r.vendor_name, vendor_contact=r.vendor_contact, assigned_to=r.assigned_to,
            quantity_sent=r.quantity_sent, quantity_received=r.quantity_received, quantity_done=r.quantity_done,
            quantity_rejected=r.quantity_rejected, started_on=r.started_on, sent_on=r.sent_on,
            completed_on=r.completed_on, received_on=r.received_on, expected_on=r.expected_on, details=r.details or {}, remarks=r.remarks,
            updated_by=_brief(r.updated_by), updated_at=r.updated_at,
        ))
    return ProductionOverview(
        plate=PlateOut(status=o.plate_status, status_label=prod.PLATE_STATUSES.get(o.plate_status or "pending", "Pending"),
                       vendor_id=o.plate_vendor_id, vendor_name=o.plate_vendor_name, started_at=o.plate_started_at,
                       sent_at=o.plate_sent_at, remarks=o.plate_remarks, by=_brief(o.plate_by),
                       vendor_sent_on=o.plate_vendor_sent_on, plates=_plates_of(db, o)),
        plate_statuses=[StatusOption(key=k, label=v) for k, v in prod.PLATE_STATUSES.items()],
        processes=out, started_at=o.production_started_at, completed_at=o.production_completed_at,
        can_resend_plate=prod.can_resend_plate(db, user, o),  # v2.107
    )


def _plates_of(db, o):  # v2.112
    from app.services.plate_records import for_order

    return for_order(db, o)


@router.get("/orders/{order_id}/production", response_model=ProductionOverview)
def production_overview(order_id: int, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    return _production(db, user, o)


@router.post("/orders/{order_id}/plate", response_model=OrderOut)
def set_plate(order_id: int, payload: PlateIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    prod.set_plate(db, user, o, status=payload.status, vendor_id=payload.vendor_id, remarks=payload.remarks,
                   ip=client_ip(request), vendor_sent_on=payload.vendor_sent_on, plates=payload.plates)
    db.commit()
    return _out(db, user, o)


@router.get("/plate/report")
def plate_report(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None) -> dict:
    """v2.112: plates made per plate vendor for a period (from the plate e-mails and plates marked sent by hand)."""
    from app.services import plate_records

    from app.services.tasks import today as _today

    end = end or _today()
    start = start or end.replace(day=1)
    return plate_records.report(db, user, start, end)


class PlatesFixIn(BaseModel):  # v2.112
    plates: int = Field(ge=1, le=1000)


@router.put("/plate/sends/{send_id}")
def plate_send_fix(send_id: int, payload: PlatesFixIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import plate_records

    plate_records.edit(db, user, send_id, payload.plates, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.post("/orders/{order_id}/plate-approve", response_model=OrderOut)
def plate_approve(order_id: int, payload: RemarksIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.66: Lallan Sir / the Boss approve the order for plate."""
    o = svc.get_order(db, user, order_id)
    prod.approve_plate(db, user, o, payload.remarks, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class PlateResendIn(BaseModel):  # v2.107
    reason: str = Field(min_length=3, max_length=500)


@router.post("/orders/{order_id}/plate-resend", response_model=OrderOut)
def plate_resend(order_id: int, payload: PlateResendIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.107: the plate e-mail failed / bounced — back to 'Ready to send plate' (production not started)."""
    o = svc.get_order(db, user, order_id)
    prod.resend_plate(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/final-copy", response_model=OrderOut)
async def final_copy(order_id: int, request: Request, user: CurrentUser, db: DbDep,
                     files: list[UploadFile] = File(...), remarks: str | None = Form(default=None)):
    """v2.76: the designer uploads the final copy images for Lallan Sir's approval."""
    o = svc.get_order(db, user, order_id)
    await prod.upload_final_copy(db, user, o, files, remarks, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class RemoveFinalIn(BaseModel):  # v2.92
    reason: str = Field(min_length=3, max_length=500)


@router.post("/orders/{order_id}/final-copy/{file_id}/remove", response_model=OrderOut)
def remove_final_copy(order_id: int, file_id: int, payload: RemoveFinalIn, request: Request, user: CurrentUser,
                      db: DbDep):
    """v2.92: take a wrong / extra final-copy image out before Lallan Sir approves."""
    o = svc.get_order(db, user, order_id)
    prod.remove_final_copy(db, user, o, file_id, payload.reason, ip=client_ip(request))
    db.commit()
    db.refresh(o)
    return _out(db, user, o)


class PlateMoveIn(BaseModel):  # v2.97
    to_id: int
    reason: str = Field(min_length=3, max_length=500)


class PlateLinkIn(BaseModel):
    other_order_id: int


@router.post("/orders/{order_id}/plate/move", response_model=OrderOut)
def plate_move(order_id: int, payload: PlateMoveIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.97: give a plate order (and its linked order) to another plate designer."""
    from app.services import plate_team

    o = svc.get_order(db, user, order_id)
    plate_team.move(db, user, o, payload.to_id, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/plate/link", response_model=OrderOut)
def plate_link(order_id: int, payload: PlateLinkIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.97: two orders on one plate proof (one final copy, one approval, one plate e-mail)."""
    from app.services import plate_team

    a = svc.get_order(db, user, order_id)
    b = svc.get_order(db, user, payload.other_order_id)
    plate_team.link(db, user, a, b, ip=client_ip(request))
    db.commit()
    return _out(db, user, a)


@router.post("/orders/{order_id}/plate/unlink", response_model=OrderOut)
def plate_unlink(order_id: int, request: Request, user: CurrentUser, db: DbDep):
    from app.services import plate_team

    o = svc.get_order(db, user, order_id)
    plate_team.unlink(db, user, o, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/plate/edit-checked", response_model=OrderOut)
def plate_edit_checked(order_id: int, request: Request, user: CurrentUser, db: DbDep):
    """v2.97: the plate designer confirms they checked the changes made after design approval."""
    from app.services import plate_team

    o = svc.get_order(db, user, order_id)
    plate_team.ack_edit(db, user, o, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.get("/plate/awaiting-approval")
def plate_awaiting(user: CurrentUser, db: DbDep) -> list[dict]:
    """v2.94: final copies waiting for Lallan Sir (his big pop-up). Empty for everyone else."""
    return prod.final_copies_waiting(db, user)


@router.get("/plate/ready")
def plate_ready(user: CurrentUser, db: DbDep, direct: bool = False) -> list[dict]:
    """v2.76: the Designer In-charge's "Ready to send plate" list. v2.109: ?direct=1 — no-plate jobs for the printer."""
    from app.services import plate_send

    from app.services.order_payments import can_waive_second

    waive = can_waive_second(user)  # v2.113
    return [plate_send.ready_out(o) | {"can_waive_second": waive} for o in plate_send.ready_orders(db, user, direct=direct)]


class NoPlateIn(BaseModel):  # v2.109
    on: bool


@router.post("/orders/{order_id}/plate/no-plate", response_model=OrderOut)
def plate_no_plate(order_id: int, payload: NoPlateIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.109: move a job to the No plates board (direct print) or back to Plates."""
    from app.services import direct_print

    o = svc.get_order(db, user, order_id)
    direct_print.mark(db, user, o, payload.on, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


class PrintGroupIn(BaseModel):  # v2.109
    order_ids: list[int] = Field(min_length=2, max_length=20)


@router.post("/plate/group")
def plate_group(payload: PrintGroupIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    """v2.109: several no-plate jobs as ONE print job (one final copy, one approval, one e-mail)."""
    from app.services import direct_print

    for oid in payload.order_ids:
        svc.get_order(db, user, oid)  # may see every one
    rows = direct_print.group(db, user, payload.order_ids, ip=client_ip(request))
    db.commit()
    return {"grouped": [o.order_code for o in rows]}


@router.post("/orders/{order_id}/plate/ungroup", response_model=OrderOut)
def plate_ungroup(order_id: int, request: Request, user: CurrentUser, db: DbDep):
    from app.services import direct_print

    o = svc.get_order(db, user, order_id)
    direct_print.ungroup(db, user, o, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/plate/send")
async def plate_send_jobs(request: Request, user: CurrentUser, db: DbDep) -> dict:
    """v2.76: e-mail the ticked jobs' CDR files to the printer from the company Gmail.
    Form fields: order_ids (comma separated), vendor_id, note, and files in cdr_<order id> (one or more each)."""
    from app.services import plate_send
    from app.services.errors import ServiceError as _SE

    form = await request.form(max_files=200)
    try:
        ids = [int(x) for x in str(form.get("order_ids") or "").split(",") if x.strip()]
        vendor_id = int(str(form.get("vendor_id") or "0"))
        printer_id = int(str(form.get("printer_id") or "0"))  # v2.77
    except ValueError as e:
        raise _SE("Tick the jobs and choose the printer.") from e
    files: dict[int, list] = {}
    for key, val in form.multi_items():
        if key.startswith("cdr_") and hasattr(val, "filename") and val.filename:
            try:
                files.setdefault(int(key[4:]), []).append(val)
            except ValueError:
                continue
    out = await plate_send.send(db, user, order_ids=ids, vendor_id=vendor_id, printer_id=printer_id,
                                note=str(form.get("note") or "") or None, files=files, ip=client_ip(request),
                                plates=int(str(form.get("plates") or "0")) or None)  # v2.112
    db.commit()
    return out


# v2.105: big CDR files — upload in pieces, then send in the background
class PlateUploadIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(gt=0)


class PlateSendIn(BaseModel):
    order_ids: list[int] = Field(min_length=1, max_length=50)
    vendor_id: int = 0  # v2.109: not used for direct print (the printer gets the e-mail)
    printer_id: int
    direct: bool = False  # v2.109
    plates: int | None = Field(default=None, ge=1, le=1000)  # v2.112: one total for the whole e-mail
    note: str | None = Field(default=None, max_length=2000)
    files: dict[int, list[str]] = Field(default_factory=dict)


@router.post("/plate/uploads")
def plate_upload_start(payload: PlateUploadIn, user: CurrentUser) -> dict:
    from app.services import plate_send

    return plate_send.upload_start(user, payload.name, payload.size)


@router.put("/plate/uploads/{upload_id}")
async def plate_upload_chunk(upload_id: str, offset: int, request: Request, user: CurrentUser) -> dict:
    from app.services import plate_send
    from app.services.errors import ServiceError as _SE

    data = await request.body()
    if not data or len(data) > 8 * 1024 * 1024:
        raise _SE("Send the file in pieces of up to 8 MB.")
    return plate_send.upload_chunk(user, upload_id, offset, data)


@router.post("/plate/send-uploaded")
def plate_send_uploaded(payload: PlateSendIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    from app.services import plate_send

    return plate_send.send_uploaded(db, user, order_ids=payload.order_ids, vendor_id=payload.vendor_id,
                                    printer_id=payload.printer_id, note=payload.note, files=payload.files,
                                    ip=client_ip(request), direct=payload.direct, plates=payload.plates)


@router.get("/plate/send-jobs/{job_id}")
def plate_send_job(job_id: str, user: CurrentUser) -> dict:
    from app.services import plate_send

    return plate_send.job_status(user, job_id)


@router.post("/orders/{order_id}/plate-send-back", response_model=OrderOut)
def plate_send_back(order_id: int, payload: ReasonIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.66: back to the salesperson's sales review, with the reason."""
    o = svc.get_order(db, user, order_id)
    prod.send_back_plate(db, user, o, payload.reason, ip=client_ip(request))
    db.commit()
    return _out(db, user, o)


@router.post("/orders/{order_id}/processes/{process}", response_model=ProductionOverview)
def update_process(order_id: int, process: str, payload: ProcessIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    prod.update_process(db, user, o, process, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    db.refresh(o)
    return _production(db, user, o)


class PocketWorkersIn(BaseModel):  # v2.80
    workers: list[dict] = Field(default_factory=list, max_length=200)


@router.post("/orders/{order_id}/pocket-workers", response_model=ProductionOverview)
def pocket_workers(order_id: int, payload: PocketWorkersIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.80: who got how many files for pocket & clipping (names typed), with dates and rejected / damaged."""
    o = svc.get_order(db, user, order_id)
    prod.save_pocket_workers(db, user, o, payload.workers, ip=client_ip(request))
    db.commit()
    db.refresh(o)
    return _production(db, user, o)


@router.post("/orders/{order_id}/processes/{process}/skip", response_model=ProductionOverview)
def skip_process(order_id: int, process: str, payload: ReasonIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    prod.skip_process(db, user, o, process, payload.reason, ip=client_ip(request))
    db.commit()
    db.refresh(o)
    return _production(db, user, o)


@router.post("/orders/{order_id}/processes/{process}/reopen", response_model=ProductionOverview)
def reopen_process(order_id: int, process: str, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    prod.reopen_skipped(db, user, o, process, ip=client_ip(request))
    db.commit()
    db.refresh(o)
    return _production(db, user, o)


# ----------------------------------------------------------------------------- Phase O4: packaging & dispatch

def _fulfilment(db, user: User, o: SalesOrder) -> FulfilmentOverview:
    db.refresh(o)
    ids = [i for i in (o.packaging_by_id, o.quantity_verified_by_id, o.dispatch_approved_by_id, o.dispatch_by_id) if i]
    users = {u.id: u for u in db.query(User).filter(User.id.in_(ids)).all()} if ids else {}
    b = lambda i: _brief(users.get(i)) if i else None  # noqa: E731
    pstatus = o.packaging_status or "pending"
    return FulfilmentOverview(
        order_quantity=o.quantity, unit=o.unit, expected_quantity=ful.expected_quantity(db, o),
        default_address=o.shipping_address or o.billing_address,
        packaging=PackagingOut(
            status=pstatus, status_label=ful.PACKAGING_STATUSES[pstatus], started_at=o.packing_started_at,
            packed_quantity=o.packed_quantity, shortage_quantity=o.shortage_quantity, excess_quantity=o.excess_quantity,
            damaged_quantity=o.damaged_quantity, packages_count=o.packages_count, spec_check_ok=o.spec_check_ok,
            condition_ok=o.condition_ok, quantity_verified_at=o.quantity_verified_at,
            quantity_verified_by=b(o.quantity_verified_by_id), bill_number=o.bill_number, bill_date=o.bill_date,
            billed_quantity=o.billed_quantity, bill_matched=ful.bill_matches(o), bill_matched_at=o.bill_matched_at,
            remarks=o.packaging_remarks, completed_at=o.packaging_completed_at, by=b(o.packaging_by_id),
        ),
        packaging_statuses=[StatusOption(key=k, label=v) for k, v in ful.PACKAGING_STATUSES.items()],
        approval=ApprovalOut(
            status=o.dispatch_approval, status_label=ful.APPROVAL_LABELS.get(o.dispatch_approval or ""),
            approved_by=b(o.dispatch_approved_by_id), approved_at=o.dispatch_approved_at,
            rejections=o.dispatch_rejections, rejection_reason=o.dispatch_rejection_reason,
            missing=ful.readiness(o) if o.stage == "packaging" else [],
        ),
        dispatch=DispatchOut(
            status=o.dispatch_status, status_label=ful.DISPATCH_STATUSES.get(o.dispatch_status or ""),
            dispatch_date=o.dispatch_date, transporter=o.transporter, transporter_vendor_id=o.transporter_vendor_id,
            vehicle_number=o.vehicle_number, lr_number=o.lr_number, dispatch_packages=o.dispatch_packages,
            dispatch_quantity=o.dispatch_quantity, delivery_address=o.delivery_address, remarks=o.dispatch_remarks,
            dispatched_at=o.dispatched_at, delivered_on=o.delivered_on, received_by=o.received_by,
            delivered_at=o.delivered_at, completed_at=o.completed_at, by=b(o.dispatch_by_id),
            freight=fr.split(o), can_freight=fr.can_enter(user, o), can_settle=fr.can_settle(user),
        ),
        dispatch_statuses=[StatusOption(key=k, label=v) for k, v in ful.DISPATCH_STATUSES.items()],
    )


class FreightIn(BaseModel):  # v2.96
    freight_amount: Decimal = Field(ge=0, le=1000000)
    freight_paid_by: str | None = Field(default=None, pattern="^(client|us)$")
    delivery_charges: str | None = Field(default=None, pattern="^(50_off|100_off|client_side)$")


class FreightSettleIn(BaseModel):
    settled_on: date | None = None
    mode: str = Field(pattern="^(upi|bank|cash|adjusted|other)$")
    reference: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=1000)


class FreightUndoIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


@router.post("/orders/{order_id}/freight", response_model=FulfilmentOverview)
def set_freight(order_id: int, payload: FreightIn, request: Request, user: CurrentUser, db: DbDep):
    """v2.96: transport / courier charges for a dispatched order (also for older orders)."""
    o = svc.get_order(db, user, order_id)
    if not fr.apply_freight(db, user, o, amount=payload.freight_amount, paid_by=payload.freight_paid_by,
                            dc=payload.delivery_charges, ip=client_ip(request)):
        raise ServiceError("Nothing was changed.")
    db.commit()
    return _fulfilment(db, user, o)


@router.post("/orders/{order_id}/freight/settle", response_model=FulfilmentOverview)
def settle_freight(order_id: int, payload: FreightSettleIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    fr.settle(db, user, o, settled_on=payload.settled_on, mode=payload.mode, ref=payload.reference,
              note=payload.note, ip=client_ip(request))
    db.commit()
    return _fulfilment(db, user, o)


@router.post("/orders/{order_id}/freight/undo", response_model=FulfilmentOverview)
def undo_freight(order_id: int, payload: FreightUndoIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    fr.undo_settle(db, user, o, reason=payload.reason, ip=client_ip(request))
    db.commit()
    return _fulfilment(db, user, o)


@router.get("/freight")
def freight_register(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None,
                     status: str | None = Query(default=None, pattern="^(pending|settled|nothing_due)$"),
                     q: str | None = None) -> dict:
    return jsonable_encoder(fr.register(db, user, start=start, end=end, status=status, q=q))


@router.get("/freight/export")
def freight_export(user: CurrentUser, db: DbDep, start: date | None = None, end: date | None = None,
                   status: str | None = Query(default=None, pattern="^(pending|settled|nothing_due)$"),
                   q: str | None = None):
    data = fr.register_xlsx(db, user, start=start, end=end, status=status, q=q)
    return Response(content=data, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="freight-register.xlsx"'})


@router.get("/orders/{order_id}/fulfilment", response_model=FulfilmentOverview)
def fulfilment_overview(order_id: int, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    if o.stage not in ("packaging", "dispatch", "completed"):
        raise NotFoundError("This order hasn't reached packaging yet.")
    return _fulfilment(db, user, o)


@router.post("/orders/{order_id}/packaging", response_model=FulfilmentOverview)
def update_packaging(order_id: int, payload: PackagingIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    ful.update_packaging(db, user, o, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return _fulfilment(db, user, o)


@router.post("/orders/{order_id}/dispatch-approval", response_model=FulfilmentOverview)
def decide_dispatch(order_id: int, payload: DispatchDecisionIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    ful.decide_dispatch(db, user, o, approve=payload.approve, reason=payload.reason, ip=client_ip(request))
    db.commit()
    return _fulfilment(db, user, o)


@router.post("/orders/{order_id}/dispatch", response_model=FulfilmentOverview)
def update_dispatch(order_id: int, payload: DispatchIn, request: Request, user: CurrentUser, db: DbDep):
    o = svc.get_order(db, user, order_id)
    ful.update_dispatch(db, user, o, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return _fulfilment(db, user, o)
