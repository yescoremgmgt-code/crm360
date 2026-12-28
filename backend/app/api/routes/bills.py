"""GST bills (v2.7). Fixed paths come before /bills/{bill_id}."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip
from app.models import SalesOrder
from app.services import billing as svc

router = APIRouter(tags=["bills"])

BUSINESS_RE = "^(yes_print|yce_network|yes_to_pharma|topfivebestrated|other)$"


class ItemIn(BaseModel):
    description: str = Field(min_length=2, max_length=1000)
    hsn: str | None = Field(default=None, max_length=10)
    quantity: Decimal = Field(gt=0, le=100_000_000)
    unit: str = Field(default="pcs", max_length=20)
    rate: Decimal = Field(ge=0, le=100_000_000)
    discount: Decimal = Field(default=Decimal("0"), ge=0, le=100_000_000)
    gst_rate: int


class TotalDiscountIn(BaseModel):  # v2.72: discount on the whole bill
    mode: str = Field(pattern=r"^(amount|percent|final)$")
    value: Decimal = Field(ge=0, le=100_000_000)


class BillIn(BaseModel):
    business: str = Field(pattern=BUSINESS_RE)
    order_id: int | None = None
    delivery_charges: str | None = Field(default=None, pattern="^(50_off|100_off|client_side)$")  # v2.85
    bill_type: str | None = Field(default=None, pattern="^(printing|digital)$")  # v2.88: direct bills
    invoice_date: date | None = None
    customer_name: str = Field(min_length=2, max_length=200)
    customer_company: str | None = Field(default=None, max_length=200)
    customer_address: str | None = Field(default=None, max_length=1000)
    customer_gstin: str | None = Field(default=None, max_length=15)
    customer_phone: str | None = Field(default=None, max_length=40)
    customer_state: str | None = Field(default=None, max_length=60)
    ship_to: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)
    items: list[ItemIn] = Field(min_length=1, max_length=30)
    total_discount: TotalDiscountIn | None = None  # v2.72


class PreviewIn(BaseModel):
    business: str = Field(pattern=BUSINESS_RE)
    customer_gstin: str | None = Field(default=None, max_length=15)
    customer_state: str | None = Field(default=None, max_length=60)
    items: list[ItemIn] = Field(min_length=1, max_length=30)
    total_discount: TotalDiscountIn | None = None  # v2.72


class FitIn(BaseModel):  # v2.74: "Set bill total"
    business: str = Field(max_length=20)
    customer_gstin: str | None = Field(default=None, max_length=20)
    customer_state: str | None = Field(default=None, max_length=60)
    items: list[ItemIn] = Field(min_length=1, max_length=30)
    target: Decimal = Field(gt=0, le=100_000_000)


class CancelIn(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


class ProfileIn(BaseModel):
    legal_name: str | None = Field(default=None, max_length=200)
    trade_name: str | None = Field(default=None, max_length=200)
    address: str | None = Field(default=None, max_length=1000)
    state: str | None = Field(default=None, max_length=60)
    state_code: str | None = Field(default=None, pattern=r"^[0-9]{2}$")
    gstin: str | None = Field(default=None, max_length=15)
    pan: str | None = Field(default=None, max_length=10)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=255)
    bank_name: str | None = Field(default=None, max_length=120)
    account_name: str | None = Field(default=None, max_length=160)
    account_no: str | None = Field(default=None, max_length=40)
    ifsc: str | None = Field(default=None, max_length=15)
    branch: str | None = Field(default=None, max_length=120)
    upi_id: str | None = Field(default=None, max_length=80)
    invoice_prefix: str | None = Field(default=None, max_length=10)
    default_hsn: str | None = Field(default=None, max_length=10)
    default_gst: int | None = None
    terms: str | None = Field(default=None, max_length=2000)
    estimate_terms: str | None = Field(default=None, max_length=4000)  # v2.12
    is_active: bool | None = None
    # v2.71: the bill's look
    theme_design: str | None = Field(default=None, max_length=10)
    theme_color: str | None = Field(default=None, max_length=7)
    show_bank: bool | None = None


def _profiles(db) -> dict:
    saved = {p.business: svc.profile_out(p) for p in svc.profiles(db)}
    return {"businesses": [{"key": k, "label": v, "profile": saved.get(k)} for k, v in svc.BUSINESSES.items()],
            "states": [{"code": c, "name": n} for c, n in svc.STATES.items()], "gst_rates": list(svc.GST_RATES),
            "signature": signature_version(), "theme_presets": svc.THEME_PRESETS}


@router.get("/bills/meta")
def meta(user: CurrentUser, db: DbDep) -> dict:
    out = _profiles(db)
    for b in out["businesses"]:  # bank details only matter on the printed bill, not in the form
        if b["profile"]:
            b["profile"] = {k: b["profile"][k] for k in ("business_label", "legal_name", "state", "state_code",
                                                          "default_hsn", "default_gst", "is_active", "invoice_prefix")}
    out.update(can_make=svc.can_make_bills(user), can_cancel=svc.is_manager(user), is_manager=svc.is_manager(user),
               today=svc.today())
    return out


# ----------------------------------------------------------------------------- v2.23: the Boss's signature on bills

def _signature_file():
    from pathlib import Path

    from app.core.config import get_settings

    return Path(get_settings().storage_dir) / "branding" / "signature.png"


def signature_version() -> int | None:
    """Changes whenever the signature is replaced (used to refresh it on screen); None when there is none."""
    f = _signature_file()
    return int(f.stat().st_mtime) if f.is_file() else None


# ----------------------------------------------------------------------------- v2.71: each business's logo

LOGO_RE = r"logo-[a-z_]{2,20}-[0-9]{9,13}\.png"


def _branding_dir():
    from pathlib import Path

    from app.core.config import get_settings

    return Path(get_settings().storage_dir) / "branding"


@router.get("/bills/logo/{name}")
def get_logo(name: str, user: CurrentUser):
    """A logo file. Old files are kept, so each bill keeps the logo it was made with."""
    import re

    from fastapi.responses import FileResponse

    from app.services.errors import NotFoundError

    f = _branding_dir() / name
    if not re.fullmatch(LOGO_RE, name) or not f.is_file():
        raise NotFoundError("Logo not found.")
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=31536000, immutable",
                                                             "X-Content-Type-Options": "nosniff"})


@router.post("/bills/logo/{business}")
async def upload_logo(business: str, request: Request, admin: AdminUser, db: DbDep, file: UploadFile = File(...)) -> dict:
    """The Boss uploads the logo for one business. Used on bills made from now on."""
    import io
    import time

    from PIL import Image, UnidentifiedImageError

    from app.models import BillingProfile
    from app.services.activity import log_activity
    from app.services.errors import NotFoundError, ServiceError

    p = db.get(BillingProfile, business)
    if p is None:
        raise NotFoundError("Save this business's billing details first.")
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ServiceError("The logo is too big. Use one under 5 MB.", field="file")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise ServiceError("Upload the logo as a PNG or JPG picture.", field="file") from None
    if img.format not in ("PNG", "JPEG", "WEBP"):
        raise ServiceError("Upload a PNG or JPG picture.", field="file")
    had_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    img = img.convert("RGBA")
    if not had_alpha:  # a JPG / flat picture: make the white background see-through
        img.putdata([(r, g, b, 0) if r > 240 and g > 240 and b > 240 else (r, g, b, a) for r, g, b, a in img.getdata()])
    bbox = img.getbbox()
    if bbox is None:
        raise ServiceError("The picture looks blank.", field="file")
    img = img.crop(bbox)
    img.thumbnail((800, 400))
    folder = _branding_dir()
    folder.mkdir(parents=True, exist_ok=True)
    name = f"logo-{business}-{int(time.time() * 1000)}.png"
    tmp = folder / (name + ".tmp")
    img.save(tmp, format="PNG", optimize=True)
    tmp.replace(folder / name)
    p.logo_file = name
    log_activity(db, actor_id=admin.id, action="bills.logo_uploaded", entity_type="billing_profile", entity_id=None,
                 details={"business": svc.BUSINESSES.get(business, business), "file": name}, ip_address=client_ip(request))
    db.commit()
    return {"logo_file": name}


@router.delete("/bills/logo/{business}")
def remove_logo(business: str, request: Request, admin: AdminUser, db: DbDep) -> dict:
    """No logo on bills made from now on (the file is kept for older bills)."""
    from app.models import BillingProfile
    from app.services.activity import log_activity
    from app.services.errors import NotFoundError

    p = db.get(BillingProfile, business)
    if p is None:
        raise NotFoundError("Unknown business.")
    p.logo_file = None
    log_activity(db, actor_id=admin.id, action="bills.logo_removed", entity_type="billing_profile", entity_id=None,
                 details={"business": svc.BUSINESSES.get(business, business)}, ip_address=client_ip(request))
    db.commit()
    return {"logo_file": None}


@router.get("/bills/signature")
def get_signature(user: CurrentUser):
    from fastapi.responses import FileResponse

    from app.services.errors import NotFoundError

    f = _signature_file()
    if not f.is_file():
        raise NotFoundError("No signature uploaded.")
    return FileResponse(f, media_type="image/png", headers={"Cache-Control": "private, max-age=86400",
                                                             "X-Content-Type-Options": "nosniff"})


@router.post("/bills/signature")
async def upload_signature(request: Request, admin: AdminUser, db: DbDep, file: UploadFile = File(...)) -> dict:
    """Upload the Boss's signature once; it is printed above "Authorised signatory" on every bill."""
    import io

    from PIL import Image, UnidentifiedImageError

    from app.services.activity import log_activity
    from app.services.errors import ServiceError

    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise ServiceError("The picture is too big. Use one under 5 MB.", field="file")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise ServiceError("Upload a photo or scan of the signature (PNG or JPG).", field="file") from None
    if img.format not in ("PNG", "JPEG", "WEBP"):
        raise ServiceError("Upload a PNG or JPG picture.", field="file")
    img = img.convert("RGBA")
    # Make near-white paper transparent so the signature sits cleanly on the bill
    px = img.getdata()
    img.putdata([(r, g, b, 0) if r > 235 and g > 235 and b > 235 else (r, g, b, a) for r, g, b, a in px])
    bbox = img.getbbox()
    if bbox is None:
        raise ServiceError("The picture looks blank. Sign in dark ink on white paper and try again.", field="file")
    img = img.crop(bbox)
    img.thumbnail((700, 260))
    out = _signature_file()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    img.save(tmp, format="PNG", optimize=True)
    tmp.replace(out)
    log_activity(db, actor_id=admin.id, action="bills.signature_uploaded", entity_type="user", entity_id=admin.id,
                 details={"width": img.width, "height": img.height}, ip_address=client_ip(request))
    db.commit()
    return {"signature": signature_version()}


@router.delete("/bills/signature")
def delete_signature(request: Request, admin: AdminUser, db: DbDep) -> dict:
    from app.services.activity import log_activity

    _signature_file().unlink(missing_ok=True)
    log_activity(db, actor_id=admin.id, action="bills.signature_removed", entity_type="user", entity_id=admin.id,
                 details={}, ip_address=client_ip(request))
    db.commit()
    return {"signature": None}


@router.get("/bills/settings")
def get_settings_(admin: AdminUser, db: DbDep) -> dict:
    return _profiles(db)


@router.put("/bills/settings/{business}")
def save_settings(business: str, payload: ProfileIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    svc.save_profile(db, admin, business, payload.model_dump(exclude_unset=True), ip=client_ip(request))
    db.commit()
    return _profiles(db)


@router.get("/bills/unbilled")
def unbilled(user: CurrentUser, db: DbDep) -> list[dict]:
    if not svc.can_make_bills(user):
        return []
    return [{"id": o.id, "order_code": o.order_code, "customer_name": o.customer_name, "product": o.product,
             "quantity": o.quantity, "unit": o.unit, "stage": o.stage, "created_at": o.created_at}
            for o in svc.unbilled_orders(db, user)]


@router.get("/bills/draft/{order_id}")
def draft(order_id: int, user: CurrentUser, db: DbDep) -> dict:
    return svc.draft_from_order(db, user, order_id)


@router.post("/bills/preview")
def preview(payload: PreviewIn, user: CurrentUser, db: DbDep) -> dict:
    p = db.get(svc.BillingProfile, payload.business)
    gstin = (payload.customer_gstin or "").strip().upper()
    code = gstin[:2] if len(gstin) == 15 else svc.state_code_for(payload.customer_state)
    intra = bool(p and code and code == p.state_code)
    items = svc.apply_total_discount([i.model_dump() for i in payload.items], intra,
                                     payload.total_discount.model_dump() if payload.total_discount else None)
    lines, tot = svc.compute(items, intra)
    return {"supply_type": "intra" if intra else "inter", "state_known": bool(code and code in svc.STATES),
            "lines": [{"taxable": ln["taxable"], "total": ln["total"], "discount": ln["discount"]} for ln in lines], **tot,
            "discount_total": sum((ln["discount"] for ln in lines), svc.Decimal("0")),
            "amount_in_words": svc.amount_in_words(tot["grand_total"])}


@router.post("/bills/fit-total")
def fit_total(payload: FitIn, user: CurrentUser, db: DbDep) -> dict:
    """v2.74: the rates (rounded up) and the discount on the total that make the bill exactly `target`."""
    p = db.get(svc.BillingProfile, payload.business)
    gstin = (payload.customer_gstin or "").strip().upper()
    code = gstin[:2] if len(gstin) == 15 else svc.state_code_for(payload.customer_state)
    intra = bool(p and code and code == p.state_code)
    return svc.fit_rates([i.model_dump() for i in payload.items], intra, payload.target)


@router.get("/bills")
def list_bills(user: CurrentUser, db: DbDep, q: str | None = None, business: str | None = None,
               start: date | None = None, end: date | None = None, status: str | None = None,
               page: int = 1, page_size: int = 25, bill_type: str | None = None) -> dict:
    page, page_size = max(page, 1), min(max(page_size, 1), 100)
    rows, total = svc.listing(db, user, q=q, business=business, start=start, end=end, status=status, page=page,
                              page_size=page_size, bill_type=bill_type)
    codes = {o.id: o.order_code for o in db.query(SalesOrder).filter(SalesOrder.id.in_([r.order_id for r in rows if r.order_id]))}
    return {"items": [{"id": r.id, "invoice_no": r.invoice_no, "old_invoice_no": r.old_invoice_no, "bill_type": r.bill_type,
                       "source": getattr(r, "source", "crm"), "business_label": svc.BUSINESSES[r.business],
                       "invoice_date": r.invoice_date, "customer_name": r.customer_name,
                       "customer_company": r.customer_company, "order_id": r.order_id,
                       "order_code": codes.get(r.order_id), "grand_total": r.grand_total, "status": r.status,
                       "created_by": r.created_by.full_name if r.created_by else None} for r in rows],
            "total": total, "page": page, "page_size": page_size}


@router.post("/bills")
def create_bill(payload: BillIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    data = payload.model_dump()
    inv = svc.create(db, user, data, ip=client_ip(request))
    db.commit()
    return {"id": inv.id, "invoice_no": inv.invoice_no}


# ----------------------------------------------------------------------------- v2.98: bills from other software

class OtherLineIn(BaseModel):
    service: str | None = Field(default=None, max_length=160)
    description: str = Field(min_length=2, max_length=1000)
    hsn: str | None = Field(default=None, max_length=10)
    quantity: Decimal = Field(gt=0, le=100_000_000)
    unit: str | None = Field(default=None, max_length=20)
    rate: Decimal = Field(ge=0, le=100_000_000)
    gst_rate: int


class OtherBillIn(BaseModel):
    business: str = Field(pattern=BUSINESS_RE)
    invoice_no: str = Field(min_length=1, max_length=30)
    invoice_date: date
    seller: str | None = Field(default=None, max_length=200)
    salesperson_id: int | None = None
    customer_name: str = Field(min_length=2, max_length=200)
    customer_phone: str = Field(min_length=10, max_length=40)
    customer_address: str | None = Field(default=None, max_length=1000)
    customer_gstin: str | None = Field(default=None, max_length=15)
    customer_state: str | None = Field(default=None, max_length=60)
    notes: str | None = Field(default=None, max_length=2000)
    expected_total: Decimal | None = Field(default=None, ge=0, le=1_000_000_000)
    items: list[OtherLineIn] = Field(min_length=1, max_length=30)


@router.post("/bills/other/read")
async def other_read(user: CurrentUser, db: DbDep, file: UploadFile = File(...)) -> dict:
    from app.services import other_bills
    from app.services import orders as order_svc

    data = await file.read(other_bills.MAX_PDF + 1)
    out = other_bills.read(db, user, data)
    out["salespeople"] = [{"id": u.id, "name": u.full_name} for u in order_svc.people_with_role(db, "salesperson")
                          if u.is_active and "salesperson" in (u.work_roles or [])]
    return jsonable_encoder(out)


@router.post("/bills/other")
async def other_record(request: Request, user: CurrentUser, db: DbDep, file: UploadFile = File(...),
                       payload: str = Form(...)) -> dict:
    from app.services import other_bills

    data = OtherBillIn.model_validate_json(payload)
    pdf = await file.read(other_bills.MAX_PDF + 1)
    out = other_bills.record(db, user, data.model_dump(), pdf, file.filename or "", ip=client_ip(request))
    db.commit()
    return jsonable_encoder(out)


@router.get("/bills/{bill_id}")
def get_bill(bill_id: int, user: CurrentUser, db: DbDep) -> dict:
    inv = svc.get(db, user, bill_id)
    code = db.get(SalesOrder, inv.order_id).order_code if inv.order_id else None
    out = svc.invoice_out(inv, code)
    out["can_cancel"] = svc.is_manager(user) and inv.status == "issued"
    out["edit_info"] = jsonable_encoder(svc.edit_info(db, user, inv))  # v2.16
    out["signature"] = signature_version()  # v2.23
    return out


@router.post("/bills/{bill_id}/cancel")
def cancel_bill(bill_id: int, payload: CancelIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.get(db, user, bill_id)
    svc.cancel(db, user, bill_id, payload.reason, ip=client_ip(request))
    db.commit()
    return get_bill(bill_id, user, db)


# ----------------------------------------------------------------------------- v2.16: edit a bill

class BillEditIn(BaseModel):
    invoice_date: date | None = None
    customer_name: str = Field(min_length=2, max_length=200)
    customer_company: str | None = Field(default=None, max_length=200)
    customer_address: str | None = Field(default=None, max_length=1000)
    customer_gstin: str | None = Field(default=None, max_length=15)
    customer_phone: str | None = Field(default=None, max_length=40)
    customer_state: str | None = Field(default=None, max_length=60)
    ship_to: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=2000)
    items: list[ItemIn] = Field(min_length=1, max_length=30)
    total_discount: TotalDiscountIn | None = None  # v2.72
    business: str | None = Field(default=None, max_length=30)  # v2.86
    bill_type: str | None = Field(default=None, pattern="^(printing|digital)$")  # v2.88: another business = cancel + new bill there
    reason: str = Field(min_length=3, max_length=1000)


class RequestIn(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)


class DecideIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=1000)


@router.put("/bills/{bill_id}")
def edit_bill(bill_id: int, payload: BillEditIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    data = payload.model_dump()
    if "delivery_charges" not in payload.model_fields_set:  # v2.91: only change it when the form sends it
        data.pop("delivery_charges", None)
    reason = data.pop("reason")
    inv = svc.edit(db, user, bill_id, data, reason, ip=client_ip(request))
    db.commit()
    return {"id": inv.id, "invoice_no": inv.invoice_no, "version": inv.version,
            "moved_from": bill_id if inv.id != bill_id else None}


@router.post("/bills/{bill_id}/edit-request")
def ask_to_edit(bill_id: int, payload: RequestIn, user: CurrentUser, db: DbDep) -> dict:
    r = svc.request_edit(db, user, bill_id, payload.reason)
    db.commit()
    return {"id": r.id, "status": r.status}


@router.post("/bill-edit-requests/{request_id}/decide")
def decide(request_id: int, payload: DecideIn, user: CurrentUser, db: DbDep) -> dict:
    r = svc.decide_request(db, user, request_id, payload.approve, payload.note)
    db.commit()
    return {"id": r.id, "status": r.status}
