"""Sales order request/response shapes."""
from __future__ import annotations
from decimal import Decimal

import re
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.schemas.task import UserBrief

PHONE_RE = re.compile(r"^\+?[0-9][0-9 \-]{6,18}[0-9]$")


def _blank(v):
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


class OrderItemIn(BaseModel):
    """v2.12: one product of a sales order or an estimate."""

    model_config = ConfigDict(extra="forbid")

    product: str | None = Field(default=None, max_length=160)
    product_details: str | None = Field(default=None, max_length=5000)
    finished_size: str | None = Field(default=None, max_length=80)
    quantity: int | None = Field(default=None, ge=1, le=10_000_000)
    unit: str | None = Field(default=None, max_length=20)
    paper_type: str | None = Field(default=None, max_length=80)
    gsm: str | None = Field(default=None, max_length=20)
    paper_size: str | None = Field(default=None, max_length=40)
    printing_colours: str | None = Field(default=None, max_length=40)
    printing_sides: str | None = Field(default=None, max_length=20)
    lamination: str | None = Field(default=None, max_length=60)
    lamination_sides: str | None = Field(default=None, max_length=20)
    finishing: str | None = Field(default=None, max_length=2000)
    file_options: list[str] | None = Field(default=None, max_length=6)
    rate: Decimal | None = Field(default=None, ge=0, le=100_000_000, decimal_places=2)
    amount: Decimal | None = Field(default=None, ge=0, le=1_000_000_000, decimal_places=2)
    gst_rate: Decimal | None = Field(default=None, ge=0, le=28)  # sales orders only (0, 5 or 18)

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v):
        return _blank(v)


class OrderItemOut(BaseModel):
    position: int
    product: str
    product_details: str | None
    finished_size: str | None
    quantity: int
    unit: str
    paper_type: str | None
    gsm: str | None
    paper_size: str | None
    printing_colours: str | None
    printing_sides: str | None
    lamination: str | None
    lamination_sides: str | None = None
    finishing: str | None
    file_options: list[str]
    rate: Decimal | None
    amount: Decimal | None
    gst_rate: Decimal | None = None  # v2.14
    taxable: Decimal | None = None
    gst: Decimal | None = None
    line_total: Decimal | None = None


class OrderFields(BaseModel):
    """Everything a salesperson fills in. All optional here; required ones are checked on submit."""

    model_config = ConfigDict(extra="forbid")

    priority: str | None = Field(default=None, pattern="^(normal|high|urgent)$")
    customer_name: str | None = Field(default=None, max_length=160)
    customer_company: str | None = Field(default=None, max_length=160)
    customer_phone: str | None = Field(default=None, max_length=32)
    customer_alt_phone: str | None = Field(default=None, max_length=32)
    customer_email: EmailStr | None = None
    billing_address: str | None = Field(default=None, max_length=2000)
    shipping_address: str | None = Field(default=None, max_length=2000)
    city: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=80)
    pincode: str | None = Field(default=None, max_length=12, pattern=r"^[0-9]{6}$")
    gstin: str | None = Field(default=None, max_length=20, pattern=r"^[0-9A-Za-z]{15}$")

    product: str | None = Field(default=None, max_length=160)
    product_details: str | None = Field(default=None, max_length=5000)
    finished_size: str | None = Field(default=None, max_length=80)
    quantity: int | None = Field(default=None, ge=1, le=10_000_000)
    unit: str | None = Field(default=None, max_length=20)
    paper_type: str | None = Field(default=None, max_length=80)
    gsm: str | None = Field(default=None, max_length=20)
    paper_size: str | None = Field(default=None, max_length=40)
    printing_colours: str | None = Field(default=None, max_length=40)
    printing_sides: str | None = Field(default=None, max_length=20)
    lamination: str | None = Field(default=None, max_length=60)
    lamination_sides: str | None = Field(default=None, max_length=20)
    finishing: str | None = Field(default=None, max_length=2000)
    file_options: list[str] | None = Field(default=None, max_length=6)

    design_type: str | None = Field(default=None, pattern="^(new_design|customer_artwork|repeat_order)$")
    design_requirements: str | None = Field(default=None, max_length=5000)
    reference_order_code: str | None = Field(default=None, max_length=20)

    delivery_date: date | None = None
    delivery_mode: str | None = Field(default=None, max_length=40)
    delivery_charges: str | None = Field(default=None, pattern="^(50_off|100_off|client_side)$")  # v2.85
    delivery_instructions: str | None = Field(default=None, max_length=2000)
    special_instructions: str | None = Field(default=None, max_length=5000)
    # v2.8: amounts (₹)
    rate: Decimal | None = Field(default=None, ge=0, le=100_000_000, decimal_places=2)
    amount_total: Decimal | None = Field(default=None, ge=0, le=1_000_000_000, decimal_places=2)
    advance: Decimal | None = Field(default=None, ge=0, le=1_000_000_000, decimal_places=2)
    # v2.14: GST — 'inclusive' (prices include GST) or 'exclusive' (GST added on top). Needed to submit.
    tax_mode: str | None = Field(default=None, pattern="^(inclusive|exclusive)$")
    # v2.12: the order's products. When given, the single-product fields above are worked out from them.
    items: list[OrderItemIn] | None = Field(default=None, max_length=30)

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v):
        return _blank(v)

    @field_validator("customer_phone", "customer_alt_phone")
    @classmethod
    def _phone(cls, v):
        if v is not None and not PHONE_RE.match(v):
            raise ValueError("Enter a valid phone number (digits, optional +, 8–20 characters)")
        return v

    @field_validator("gstin")
    @classmethod
    def _gst_upper(cls, v):
        return v.upper() if v else v


class OrderCreate(OrderFields):
    submit: bool = False  # False = save as draft
    # v2.68: credit order straight from the form (Boss, Satish Sir, Lallan Sir only)
    pay_later: bool | None = None
    pay_later_reason: str | None = Field(default=None, max_length=500)
    # v2.8: an older order being entered now (no call timer, no delay alerts, past dates allowed)
    is_old: bool = False
    old_order_no: str | None = Field(default=None, max_length=30)
    old_order_date: date | None = None
    salesperson_id: int | None = None  # admin/management may enter an order for a salesperson
    order_type: str | None = Field(default=None, pattern="^(printing|digital)$")  # v2.54: digital = management only
    repeat_of_id: int | None = None  # v2.54: Repeat Order


class OrderUpdate(OrderFields):
    remarks: str | None = Field(default=None, max_length=2000)  # required when management modifies
    pay_later: bool | None = None  # v2.68
    pay_later_reason: str | None = Field(default=None, max_length=500)


class RejectIn(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class ApproveIn(BaseModel):
    designer_id: int
    remarks: str | None = Field(default=None, max_length=2000)
    assigned_at: datetime | None = None  # v2.34.4: back-date (not before the order date)


class CancelIn(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)


class OrderChange(BaseModel):
    field: str
    label: str
    old: str | None
    new: str | None


class OrderEventOut(BaseModel):
    id: int
    action: str
    label: str
    actor: UserBrief | None
    from_stage: str | None
    from_status: str | None
    to_stage: str | None
    to_status: str | None
    remarks: str | None
    changes: list[OrderChange]
    details: dict
    created_at: datetime


class OrderFileOut(BaseModel):
    id: int
    order_id: int | None = None  # v2.97
    category: str
    original_filename: str
    content_type: str
    size_bytes: int
    uploaded_by: UserBrief
    created_at: datetime
    can_delete: bool
    view_only: bool = False


class OrderPermissions(BaseModel):
    log_call: bool = False
    design_update: bool = False
    send_version: bool = False
    record_response: bool = False
    request_permission: bool = False
    decide_permission: bool = False
    sales_review: bool = False
    change_designer: bool = False
    set_assign_date: bool = False  # v2.34.4
    set_pay_later: bool = False  # v2.37
    set_stage: bool = False  # v2.43
    bill_any_time: bool = False  # v2.54: the Boss, Satish, Lalan bill before full payment
    repeat: bool = False  # v2.54: Repeat Order
    ledger: bool = False  # v2.54: client ledger
    request_modify: bool = False  # v2.45
    decide_modify: bool = False  # v2.45
    modify_by_request: bool = False  # v2.45
    modify_free: bool = False  # v2.73: the salesperson's one change without approval
    modify_review: bool = False  # v2.97: free edits during Sales review
    change_salesperson: bool = False  # v2.22
    plate_approve: bool = False  # v2.66
    final_copy_upload: bool = False  # v2.76: the designer uploads the final copy
    plate_email: bool = False  # v2.78: send the plate by e-mail (Designer In-charge)
    plate: bool = False
    download_design: bool = False
    pdf: bool = False  # v2.13
    make_bill: bool = False
    production_any: bool = False
    packaging: bool = False
    approve_dispatch: bool = False
    dispatch: bool = False
    edit: bool
    submit: bool
    modify: bool
    reject: bool
    approve: bool
    cancel: bool
    upload: bool


class OrderListItem(BaseModel):
    id: int
    order_code: str
    inactive_at: datetime | None = None  # v2.51
    order_type: str = "printing"  # v2.54
    is_old: bool = False
    stage: str
    stage_status: str
    stage_label: str
    status_label: str
    priority: str
    customer_name: str
    customer_company: str | None
    customer_phone: str
    city: str | None
    product: str
    quantity: int
    unit: str
    delivery_date: date | None
    salesperson: UserBrief
    designer: UserBrief | None
    submitted_at: datetime | None
    updated_at: datetime
    created_at: datetime
    order_date: date | None = None  # v2.33.1: bill / sales order date for old orders, else the day it was made
    pay_later: bool = False  # v2.37: credit order
    pay_due: Decimal | None = None  # v2.37: what a credit order still owes
    pay_later_reason: str | None = None
    call_due_at: datetime | None
    call_status: str | None = None
    first_call_at: datetime | None = None
    call_missed_at: datetime | None = None
    design_rejections: int = 0
    items_count: int = 1  # v2.12


class OrderOut(OrderListItem):
    plate_info: dict | None = None  # v2.97: plate designer, paired order, edits after design approval
    parts_info: dict | None = None  # v2.108: main order and its parts (product-wise work)
    no_plate: bool = False  # v2.109: direct print (no plate)
    customer_alt_phone: str | None
    customer_email: str | None
    billing_address: str | None
    shipping_address: str | None
    state: str | None
    pincode: str | None
    gstin: str | None
    product_details: str | None
    finished_size: str | None
    paper_type: str | None
    gsm: str | None
    paper_size: str | None
    printing_colours: str | None
    printing_sides: str | None
    lamination: str | None
    lamination_sides: str | None = None
    finishing: str | None
    file_options: list[str]
    design_type: str
    design_requirements: str | None
    reference_order_code: str | None
    delivery_mode: str | None
    delivery_charges: str | None = None  # v2.85
    delivery_instructions: str | None
    special_instructions: str | None
    submit_count: int
    management_rejections: int
    was_modified: bool
    sp_modify_state: str | None = None  # v2.45: the salesperson's modify request
    sp_modify_reason: str | None = None
    sp_modify_at: datetime | None = None
    sp_modify_until: date | None = None
    reviewed_by: UserBrief | None
    reviewed_at: datetime | None
    review_remarks: str | None
    designer_assigned_at: datetime | None
    created_by: UserBrief
    cancelled_at: datetime | None
    cancel_reason: str | None
    last_call_at: datetime | None = None
    next_callback_at: datetime | None = None
    extra_attempts_granted: int = 0
    extra_attempts_used: int = 0
    approved_version_id: int | None = None
    approved_designs: list[dict] = []  # v2.28: approved proof per product (plate / production)
    design_approved_at: datetime | None = None
    sales_reviewed_by: UserBrief | None = None
    sales_reviewed_at: datetime | None = None
    sales_review_remarks: str | None = None
    rate: Decimal | None = None
    tax_mode: str | None = None  # v2.14
    taxable_total: Decimal | None = None
    gst_total: Decimal | None = None
    amount_total: Decimal | None = None
    advance: Decimal | None = None
    balance: Decimal | None = None
    paid_verified: Decimal | None = None  # v2.14: confirmed payments (for Make bill)
    paid_received: Decimal | None = None  # v2.73: all payments entered (not rejected)
    paid_excess: Decimal | None = None  # v2.73: paid more than the order amount
    inactive_info: dict | None = None  # v2.51
    order_type: str = "printing"  # v2.54
    repeat_of: dict | None = None  # v2.54: {"id", "order_code"} of the order this repeats: inactive in design + who can change it
    bill: dict | None = None  # v2.16: the order's bill, for reference only (id, number, date, amount)
    old_order_no: str | None = None
    old_order_date: date | None = None
    items: list[OrderItemOut] = []  # v2.12
    can: OrderPermissions


class OrderPage(BaseModel):
    items: list[OrderListItem]
    total: int
    page: int
    page_size: int
    # v2.12.1: Boss / management only — order amount of the filtered orders (cancelled not counted)
    amount_total: Decimal | None = None
    without_amount: int | None = None


class VendorIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=160)
    services: list[str] = Field(default_factory=list, max_length=10)
    contact_person: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=32)
    alt_phone: str | None = Field(default=None, max_length=32)
    email: EmailStr | None = None
    address: str | None = Field(default=None, max_length=2000)
    gstin: str | None = Field(default=None, max_length=20)
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, v):
        return _blank(v)


class VendorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    services: list[str]
    contact_person: str | None
    phone: str | None
    alt_phone: str | None
    email: str | None
    address: str | None
    gstin: str | None
    notes: str | None
    is_active: bool
    created_at: datetime


# ----------------------------------------------------------------------------- Phase O2: design

class CallIn(BaseModel):
    outcome: str = Field(pattern="^(connected|not_connected|callback_required)$")
    remarks: str = Field(min_length=2, max_length=2000)
    called_at: datetime | None = None
    callback_at: datetime | None = None


class DesignStatusIn(BaseModel):
    status: str = Field(pattern="^(matter_received|template_selected)$")
    remarks: str | None = Field(default=None, max_length=2000)


class ReasonIn(BaseModel):
    reason: str = Field(min_length=5, max_length=2000)
    item_ids: list[int] = Field(default_factory=list, max_length=50)  # v2.28: products (sales return / permission)


class DecisionIn(BaseModel):
    grant: bool
    remarks: str | None = Field(default=None, max_length=2000)


class RemarksIn(BaseModel):
    remarks: str | None = Field(default=None, max_length=2000)


class ChangeDesignerIn(BaseModel):
    designer_id: int
    reason: str = Field(min_length=3, max_length=2000)
    assigned_at: datetime | None = None  # v2.34.4


class AssignDateIn(BaseModel):
    assigned_at: datetime
    reason: str | None = Field(default=None, max_length=1000)


class CallOut(BaseModel):
    id: int
    outcome: str
    outcome_label: str
    called_at: datetime
    remarks: str | None
    callback_at: datetime | None
    designer: UserBrief


class FileRef(BaseModel):
    id: int
    original_filename: str
    content_type: str
    size_bytes: int


class VersionOut(BaseModel):
    id: int
    version_no: int
    file: FileRef
    note: str | None
    channel: str
    channel_label: str
    sent_by: UserBrief
    sent_at: datetime
    used_permission: bool
    result: str
    feedback: str | None
    result_at: datetime | None
    result_by: UserBrief | None
    proof_file: FileRef | None
    item_ids: list[int] = []  # v2.28: products this proof is for (empty = whole order)
    files: list[FileRef] = []  # v2.36: every file of the proof (the first is `file`)


class PermissionOut(BaseModel):
    id: int
    requested_by: UserBrief
    reason: str
    requested_at: datetime
    rejections_at_request: int
    status: str
    decided_by: UserBrief | None
    decided_at: datetime | None
    decision_remarks: str | None
    item_id: int | None = None  # v2.28


class DesignOverview(BaseModel):
    calls: list[CallOut]
    versions: list[VersionOut]
    permissions: list[PermissionOut]
    items: list[dict] = []  # v2.28: each product's design state
    rejections: int
    free_rejections: int
    extra_granted: int
    extra_used: int
    sends_allowed: bool
    call_outcomes: dict[str, str]
    channels: dict[str, str]


# ----------------------------------------------------------------------------- Phase O3: plate & production

class PlateIn(BaseModel):
    status: str = Field(pattern="^(pending|in_process|sent)$")
    vendor_id: int | None = None
    vendor_sent_on: date | None = None  # v2.32
    remarks: str | None = Field(default=None, max_length=2000)
    plates: int | None = Field(default=None, ge=1, le=1000)  # v2.112: no. of plates when marked sent by hand


class ProcessIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str | None = Field(default=None, max_length=30)
    vendor_id: int | None = None
    vendor_contact: str | None = Field(default=None, max_length=160)
    assigned_to: str | None = Field(default=None, max_length=160)
    quantity_sent: int | None = Field(default=None, ge=0, le=100_000_000)
    quantity_received: int | None = Field(default=None, ge=0, le=100_000_000)
    quantity_done: int | None = Field(default=None, ge=0, le=100_000_000)
    quantity_rejected: int | None = Field(default=None, ge=0, le=100_000_000)
    started_on: date | None = None
    sent_on: date | None = None
    completed_on: date | None = None
    received_on: date | None = None
    expected_on: date | None = None
    details: dict[str, str | None] | None = None
    remarks: str | None = Field(default=None, max_length=2000)


class StatusOption(BaseModel):
    key: str
    label: str


class ProcessOut(BaseModel):
    process: str
    label: str
    role: str
    service: str | None
    status: str
    status_label: str
    statuses: list[StatusOption]
    finished: bool
    blocked_by: str | None
    skippable: bool
    can_update: bool
    can_skip: bool
    vendor_id: int | None
    vendor_name: str | None
    vendor_contact: str | None
    assigned_to: str | None
    quantity_sent: int | None
    quantity_received: int | None
    quantity_done: int | None
    quantity_rejected: int | None
    started_on: date | None
    sent_on: date | None
    completed_on: date | None
    received_on: date | None
    expected_on: date | None = None
    details: dict
    remarks: str | None
    updated_by: UserBrief | None
    updated_at: datetime


class PlateOut(BaseModel):
    status: str | None
    status_label: str
    vendor_id: int | None
    vendor_name: str | None
    started_at: datetime | None
    sent_at: datetime | None
    remarks: str | None
    by: UserBrief | None
    vendor_sent_on: date | None = None  # v2.32: the day it went to the plate vendor
    plates: int | None = None  # v2.112: no. of plates (of the e-mail / manual entry it went in)


class ProductionOverview(BaseModel):
    plate: PlateOut
    plate_statuses: list[StatusOption]
    processes: list[ProcessOut]
    started_at: datetime | None
    completed_at: datetime | None
    can_resend_plate: bool = False  # v2.107


# ----------------------------------------------------------------------------- Phase O4: packaging & dispatch

QTY = dict(default=None, ge=0, le=100_000_000)


class PackagingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str | None = Field(default=None, pattern="^(pending|in_progress|quantity_verification|bill_matching|completed)$")
    packed_quantity: int | None = Field(**QTY)
    shortage_quantity: int | None = Field(**QTY)
    excess_quantity: int | None = Field(**QTY)
    damaged_quantity: int | None = Field(**QTY)
    packages_count: int | None = Field(**QTY)
    spec_check_ok: bool | None = None
    condition_ok: bool | None = None
    bill_number: str | None = Field(default=None, max_length=40)
    bill_date: date | None = None
    billed_quantity: int | None = Field(**QTY)
    packaging_remarks: str | None = Field(default=None, max_length=2000)


class DispatchDecisionIn(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=2000)


class DispatchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str | None = Field(default=None, pattern="^(ready|dispatched|in_transit|delivered)$")
    dispatch_date: date | None = None
    transporter: str | None = Field(default=None, max_length=160)
    transporter_vendor_id: int | None = None
    vehicle_number: str | None = Field(default=None, max_length=30)
    lr_number: str | None = Field(default=None, max_length=60)
    dispatch_packages: int | None = Field(**QTY)
    dispatch_quantity: int | None = Field(**QTY)
    delivery_address: str | None = Field(default=None, max_length=1000)
    dispatch_remarks: str | None = Field(default=None, max_length=2000)
    delivered_on: date | None = None
    received_by: str | None = Field(default=None, max_length=120)
    # v2.96: transport / courier charges
    freight_amount: Decimal | None = Field(default=None, ge=0, le=1000000)
    freight_paid_by: str | None = Field(default=None, pattern="^(client|us)$")
    delivery_charges: str | None = Field(default=None, pattern="^(50_off|100_off|client_side)$")


class PackagingOut(BaseModel):
    status: str
    status_label: str
    started_at: datetime | None
    packed_quantity: int | None
    shortage_quantity: int | None
    excess_quantity: int | None
    damaged_quantity: int | None
    packages_count: int | None
    spec_check_ok: bool | None
    condition_ok: bool | None
    quantity_verified_at: datetime | None
    quantity_verified_by: UserBrief | None
    bill_number: str | None
    bill_date: date | None
    billed_quantity: int | None
    bill_matched: bool
    bill_matched_at: datetime | None
    remarks: str | None
    completed_at: datetime | None
    by: UserBrief | None


class ApprovalOut(BaseModel):
    status: str | None
    status_label: str | None
    approved_by: UserBrief | None
    approved_at: datetime | None
    rejections: int
    rejection_reason: str | None
    missing: list[str]


class DispatchOut(BaseModel):
    status: str | None
    status_label: str | None
    dispatch_date: date | None
    transporter: str | None
    transporter_vendor_id: int | None
    vehicle_number: str | None
    lr_number: str | None
    dispatch_packages: int | None
    dispatch_quantity: int | None
    delivery_address: str | None
    remarks: str | None
    dispatched_at: datetime | None
    delivered_on: date | None
    received_by: str | None
    delivered_at: datetime | None
    completed_at: datetime | None
    by: UserBrief | None
    freight: dict | None = None  # v2.96: amount, split and settlement
    can_freight: bool = False
    can_settle: bool = False


class FulfilmentOverview(BaseModel):
    order_quantity: int
    unit: str
    expected_quantity: int | None
    default_address: str | None
    packaging: PackagingOut
    packaging_statuses: list[StatusOption]
    approval: ApprovalOut
    dispatch: DispatchOut
    dispatch_statuses: list[StatusOption]
