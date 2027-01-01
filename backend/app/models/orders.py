"""Sales Order to Dispatch (Yes Print). Phase O1: vendors, sales orders, timeline, files."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    Sequence,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, CHAR, JSONB
from sqlalchemy.dialects.postgresql import ARRAY as PG_ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.user import User

order_number_seq = Sequence("sales_order_number_seq", start=1)
ORDER_CODE_SQL = (
    "'SO-' || CASE WHEN order_number < 10000 "
    "THEN lpad(order_number::text, 4, '0') ELSE order_number::text END"
    " || CASE WHEN part_no IS NULL THEN '' ELSE '-' || part_no::text END"  # v2.108: parts SO-0341-1
)


class Vendor(Base):
    __tablename__ = "vendors"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    services: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'"), default=list)
    contact_person: Mapped[str | None] = mapped_column(String(120))
    phone: Mapped[str | None] = mapped_column(String(32))
    alt_phone: Mapped[str | None] = mapped_column(String(32))
    email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    gstin: Mapped[str | None] = mapped_column(String(20))
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"), default=True)
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class SalesOrder(Base):
    __tablename__ = "sales_orders"

    id: Mapped[int] = pk()
    order_number: Mapped[int] = mapped_column(
        Integer, order_number_seq, nullable=False, server_default=order_number_seq.next_value()
    )
    order_code: Mapped[str] = mapped_column(String(20), Computed(ORDER_CODE_SQL, persisted=True))
    # v2.108 (Boss, 31 Dec 2026): product-wise work — a PART of a main order (its approved products went on ahead)
    parent_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"))
    part_no: Mapped[int | None] = mapped_column(SmallInteger)
    # v2.113: the Boss / Lallan Sir allowed sending without a 2nd payment proof (client paid 50% at once)
    second_waived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    second_waived_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    second_waived_reason: Mapped[str | None] = mapped_column(String(500))
    # v2.115: orders of one client linked in the ledger — their payments are checked together (id of the group's first order)
    pay_link_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="SET NULL"))
    # v2.109: printed without a plate (straight to the printer), and print groups (one job for several orders)
    no_plate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    print_group_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="SET NULL"))
    stage: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'sales'"), default="sales")
    stage_status: Mapped[str] = mapped_column(String(40), nullable=False, server_default=text("'draft'"), default="draft")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'normal'"), default="normal")
    salesperson_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)

    customer_name: Mapped[str] = mapped_column(String(160), nullable=False)
    customer_company: Mapped[str | None] = mapped_column(String(160))
    customer_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_alt_phone: Mapped[str | None] = mapped_column(String(32))
    customer_email: Mapped[str | None] = mapped_column(String(255))
    billing_address: Mapped[str | None] = mapped_column(Text)
    shipping_address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80))
    pincode: Mapped[str | None] = mapped_column(String(12))
    gstin: Mapped[str | None] = mapped_column(String(20))

    product: Mapped[str] = mapped_column(String(160), nullable=False)
    product_details: Mapped[str | None] = mapped_column(Text)
    finished_size: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pcs'"), default="pcs")
    paper_type: Mapped[str | None] = mapped_column(String(80))
    gsm: Mapped[str | None] = mapped_column(String(20))
    paper_size: Mapped[str | None] = mapped_column(String(40))
    printing_colours: Mapped[str | None] = mapped_column(String(40))
    printing_sides: Mapped[str | None] = mapped_column(String(20))
    lamination: Mapped[str | None] = mapped_column(String(60))
    lamination_sides: Mapped[str | None] = mapped_column(String(20))  # v2.65: Single side / Double side
    finishing: Mapped[str | None] = mapped_column(Text)
    # File cover options: left_pocket, right_pocket, clip, spine, left_attach_pocket, right_attach_pocket
    file_options: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, server_default=text("'{}'"), default=list
    )

    design_type: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'new_design'"), default="new_design")
    design_requirements: Mapped[str | None] = mapped_column(Text)
    reference_order_code: Mapped[str | None] = mapped_column(String(20))

    delivery_date: Mapped[date | None] = mapped_column(Date)
    delivery_mode: Mapped[str | None] = mapped_column(String(40))
    delivery_charges: Mapped[str | None] = mapped_column(String(20))  # v2.85: 50_off | 100_off | client_side
    delivery_instructions: Mapped[str | None] = mapped_column(Text)
    special_instructions: Mapped[str | None] = mapped_column(Text)
    # v2.8: old (backlog) orders and amounts
    is_old: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # v2.37: credit order — goes through every step without a payment check; paid later (even after delivery)
    pay_later: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    pay_later_reason: Mapped[str | None] = mapped_column(String(500))
    pay_later_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    pay_later_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    old_order_no: Mapped[str | None] = mapped_column(String(30))
    old_order_date: Mapped[date | None] = mapped_column(Date)
    rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    amount_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    advance: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submit_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), default=0)
    reviewed_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_remarks: Mapped[str | None] = mapped_column(Text)
    management_rejections: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), default=0)
    was_modified: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"), default=False)
    # v2.45: the salesperson's request to modify a submitted order (one at a time; history is in the timeline)
    sp_modify_state: Mapped[str | None] = mapped_column(String(10))
    sp_modify_reason: Mapped[str | None] = mapped_column(Text)
    sp_modify_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    sp_modify_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sp_modify_decided_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    sp_modify_decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sp_modify_until: Mapped[date | None] = mapped_column(Date)
    # v2.73: the salesperson has used their one modification without approval
    sp_free_modify_used: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"), default=False)

    # v2.54: 'printing' or 'digital' (Digital Marketing services); the order a repeat order came from
    order_type: Mapped[str] = mapped_column(String(10), nullable=False, default="printing", server_default="printing")
    repeat_of_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="SET NULL"))

    # v2.51: inactive in design (client not responding) — NULL = active; inactive_by_id NULL = automatic
    inactive_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    inactive_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    inactive_reason: Mapped[str | None] = mapped_column(Text)

    designer_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    designer_assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    call_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Phase O2: customer call, design, sales review
    call_status: Mapped[str | None] = mapped_column(String(30))
    first_call_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_call_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_callback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    call_reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    call_missed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    design_rejections: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), default=0)
    extra_attempts_granted: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), default=0)
    extra_attempts_used: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), default=0)
    design_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_version_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("order_design_versions.id", ondelete="RESTRICT", use_alter=True)
    )
    sales_reviewed_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    sales_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sales_review_remarks: Mapped[str | None] = mapped_column(Text)

    # Phase O3: plate and production
    plate_status: Mapped[str | None] = mapped_column(String(20))
    plate_vendor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("vendors.id", ondelete="SET NULL"))
    plate_vendor_name: Mapped[str | None] = mapped_column(String(160))
    plate_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plate_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # v2.32: the day the plate job went to the plate vendor; backdated = entered more than 3 days after that day
    plate_vendor_sent_on: Mapped[date | None] = mapped_column(Date)
    plate_sent_backdated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    plate_remarks: Mapped[str | None] = mapped_column(Text)
    plate_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    production_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    production_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Phase O4: packaging, bill matching, dispatch approval, dispatch and delivery
    packaging_status: Mapped[str | None] = mapped_column(String(30))
    packing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    packed_quantity: Mapped[int | None] = mapped_column(Integer)
    shortage_quantity: Mapped[int | None] = mapped_column(Integer)
    excess_quantity: Mapped[int | None] = mapped_column(Integer)
    damaged_quantity: Mapped[int | None] = mapped_column(Integer)
    packages_count: Mapped[int | None] = mapped_column(Integer)
    spec_check_ok: Mapped[bool | None] = mapped_column(Boolean)
    condition_ok: Mapped[bool | None] = mapped_column(Boolean)
    quantity_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quantity_verified_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    bill_number: Mapped[str | None] = mapped_column(String(40))
    bill_date: Mapped[date | None] = mapped_column(Date)
    billed_quantity: Mapped[int | None] = mapped_column(Integer)
    bill_matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    packaging_remarks: Mapped[str | None] = mapped_column(Text)
    packaging_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    packaging_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    dispatch_approval: Mapped[str | None] = mapped_column(String(20))
    dispatch_approved_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    dispatch_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatch_rejections: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"), default=0)
    dispatch_rejection_reason: Mapped[str | None] = mapped_column(Text)
    dispatch_status: Mapped[str | None] = mapped_column(String(20))
    dispatch_date: Mapped[date | None] = mapped_column(Date)
    transporter: Mapped[str | None] = mapped_column(String(160))
    transporter_vendor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("vendors.id", ondelete="SET NULL"))
    vehicle_number: Mapped[str | None] = mapped_column(String(30))
    lr_number: Mapped[str | None] = mapped_column(String(60))
    dispatch_packages: Mapped[int | None] = mapped_column(Integer)
    dispatch_quantity: Mapped[int | None] = mapped_column(Integer)
    delivery_address: Mapped[str | None] = mapped_column(Text)
    dispatch_remarks: Mapped[str | None] = mapped_column(Text)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    dispatch_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    delivered_on: Mapped[date | None] = mapped_column(Date)
    received_by: Mapped[str | None] = mapped_column(String(120))
    # v2.96 (Boss, 27 Dec 2026): transport / courier charges at dispatch and who owes whom (by delivery charges)
    freight_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    freight_paid_by: Mapped[str | None] = mapped_column(String(10))  # client | us — who paid the transporter
    freight_entered_by_id: Mapped[int | None] = mapped_column(BigInteger)
    freight_entered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    freight_settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    freight_settled_by_id: Mapped[int | None] = mapped_column(BigInteger)
    freight_settled_on: Mapped[date | None] = mapped_column(Date)
    freight_settle_mode: Mapped[str | None] = mapped_column(String(30))
    freight_settle_ref: Mapped[str | None] = mapped_column(String(120))
    freight_settle_note: Mapped[str | None] = mapped_column(Text)
    # v2.97 (Boss, 28 Dec 2026): plate designers, paired plate proofs, edits after design approval
    plate_designer_id: Mapped[int | None] = mapped_column(BigInteger)
    plate_pair_id: Mapped[int | None] = mapped_column(BigInteger)
    plate_edit_changes: Mapped[list | None] = mapped_column(JSONB)
    plate_edit_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plate_edit_ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plate_edit_ack_by_id: Mapped[int | None] = mapped_column(BigInteger)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Phase O5 — set by the database trigger whenever the stage changes
    stage_entered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delay_alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    salesperson: Mapped[User] = relationship(foreign_keys=[salesperson_id])
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    reviewed_by: Mapped[User | None] = relationship(foreign_keys=[reviewed_by_id])
    designer: Mapped[User | None] = relationship(foreign_keys=[designer_id])
    sales_reviewed_by: Mapped[User | None] = relationship(foreign_keys=[sales_reviewed_by_id])
    plate_by: Mapped[User | None] = relationship(foreign_keys=[plate_by_id])
    packaging_by: Mapped[User | None] = relationship(foreign_keys=[packaging_by_id])
    quantity_verified_by: Mapped[User | None] = relationship(foreign_keys=[quantity_verified_by_id])
    dispatch_approved_by: Mapped[User | None] = relationship(foreign_keys=[dispatch_approved_by_id])
    dispatch_by: Mapped[User | None] = relationship(foreign_keys=[dispatch_by_id])
    # v2.14: 'inclusive' (prices include GST) or 'exclusive' (GST added on top); breakup of amount_total
    tax_mode: Mapped[str | None] = mapped_column(String(10))
    taxable_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    gst_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # v2.12: the products of the order (product 1 first)
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", order_by="OrderItem.position", cascade="all, delete-orphan",
        foreign_keys="OrderItem.order_id",
    )


class _ItemColumns:
    """The product fields shared by sales-order products and estimate products (v2.12)."""

    position: Mapped[int] = mapped_column(Integer, nullable=False)
    product: Mapped[str] = mapped_column(String(160), nullable=False)
    product_details: Mapped[str | None] = mapped_column(Text)
    finished_size: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False, default="pcs")
    paper_type: Mapped[str | None] = mapped_column(String(80))
    gsm: Mapped[str | None] = mapped_column(String(20))
    paper_size: Mapped[str | None] = mapped_column(String(40))
    printing_colours: Mapped[str | None] = mapped_column(String(40))
    printing_sides: Mapped[str | None] = mapped_column(String(20))
    lamination: Mapped[str | None] = mapped_column(String(60))
    lamination_sides: Mapped[str | None] = mapped_column(String(20))  # v2.65
    finishing: Mapped[str | None] = mapped_column(Text)
    file_options: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)
    rate: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))


class OrderItem(_ItemColumns, Base):
    __tablename__ = "order_items"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False)
    # GST per product (0, 5 or 18) and the breakup worked out from the order's tax mode
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False, default=Decimal("18"))
    taxable: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    gst: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    line_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    # v2.108: on a main order — the part this product went on in; on a part — the main order's product it copies
    part_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="SET NULL"))
    source_item_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("order_items.id", ondelete="SET NULL"))
    order: Mapped[SalesOrder] = relationship(back_populates="items", foreign_keys=[order_id])
    design: Mapped["OrderItemDesign | None"] = relationship(uselist=False, cascade="all, delete-orphan")  # v2.28


class OrderEvent(Base):
    """Append-only order timeline (the database refuses UPDATE and DELETE)."""

    __tablename__ = "order_events"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    from_stage: Mapped[str | None] = mapped_column(String(30))
    from_status: Mapped[str | None] = mapped_column(String(40))
    to_stage: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str | None] = mapped_column(String(40))
    remarks: Mapped[str | None] = mapped_column(Text)
    changes: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"), default=list)
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_col()

    actor: Mapped[User | None] = relationship()


class OrderFile(Base):
    __tablename__ = "order_files"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'order'"), default="order")
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(80), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    uploaded_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))

    uploaded_by: Mapped[User] = relationship(foreign_keys=[uploaded_by_id])


class OrderCall(Base):
    """A call from the designer to the customer (append-only)."""

    __tablename__ = "order_calls"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    designer_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    outcome: Mapped[str] = mapped_column(String(30), nullable=False)
    called_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text)
    callback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()

    designer: Mapped[User] = relationship()


class OrderDesignVersion(Base):
    __tablename__ = "order_design_versions"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("order_files.id", ondelete="RESTRICT"), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    channel: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'whatsapp'"), default="whatsapp")
    sent_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    sent_at: Mapped[datetime] = created_at_col()
    used_permission: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"), default=False)
    result: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"), default="pending")
    feedback: Mapped[str | None] = mapped_column(Text)
    result_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    proof_file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("order_files.id", ondelete="RESTRICT"))
    # v2.28: the products this proof is for (one file may cover several); empty = the whole order (older proofs)
    item_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), nullable=False, default=list, server_default=text("'{}'"))

    file: Mapped[OrderFile] = relationship(foreign_keys=[file_id])
    proof_file: Mapped[OrderFile | None] = relationship(foreign_keys=[proof_file_id])
    sent_by: Mapped[User] = relationship(foreign_keys=[sent_by_id])
    result_by: Mapped[User | None] = relationship(foreign_keys=[result_by_id])
    # v2.36: every file of this proof, in order (file_id above is the first one)
    files: Mapped[list["OrderDesignVersionFile"]] = relationship(
        order_by="OrderDesignVersionFile.position", cascade="all, delete-orphan")


class OrderDesignVersionFile(Base):
    __tablename__ = "order_design_version_files"

    id: Mapped[int] = pk()
    version_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("order_design_versions.id", ondelete="CASCADE"), nullable=False)
    file_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("order_files.id", ondelete="RESTRICT"), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    added_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    added_at: Mapped[datetime] = created_at_col()

    file: Mapped[OrderFile] = relationship()


class OrderDesignPermission(Base):
    """Designer asks Lallan Sir to allow another version after two customer rejections."""

    __tablename__ = "order_design_permissions"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    requested_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    requested_at: Mapped[datetime] = created_at_col()
    rejections_at_request: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("order_items.id", ondelete="SET NULL"))  # v2.28
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'pending'"), default="pending")
    decided_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_remarks: Mapped[str | None] = mapped_column(Text)

    requested_by: Mapped[User] = relationship(foreign_keys=[requested_by_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])


class OrderProcess(Base):
    """One production process of an order, with vendor, quantities and dates."""

    __tablename__ = "order_processes"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    process: Mapped[str] = mapped_column(String(30), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, server_default=text("'pending'"), default="pending")
    vendor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("vendors.id", ondelete="SET NULL"))
    vendor_name: Mapped[str | None] = mapped_column(String(160))
    vendor_contact: Mapped[str | None] = mapped_column(String(160))
    assigned_to: Mapped[str | None] = mapped_column(String(160))
    quantity_sent: Mapped[int | None] = mapped_column(Integer)
    quantity_received: Mapped[int | None] = mapped_column(Integer)
    quantity_done: Mapped[int | None] = mapped_column(Integer)
    quantity_rejected: Mapped[int | None] = mapped_column(Integer)
    started_on: Mapped[date | None] = mapped_column(Date)
    sent_on: Mapped[date | None] = mapped_column(Date)
    # v2.32: the sent date was entered more than 3 days after it (an old job: never warns)
    sent_backdated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    completed_on: Mapped[date | None] = mapped_column(Date)
    received_on: Mapped[date | None] = mapped_column(Date)
    expected_on: Mapped[date | None] = mapped_column(Date)  # v2.7: when the vendor job is due back
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    remarks: Mapped[str | None] = mapped_column(Text)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    updated_by: Mapped[User | None] = relationship()


class OrderStageTime(Base):
    """One row per stage an order passed through. Written only by the database trigger."""

    __tablename__ = "order_stage_times"

    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"), nullable=False)
    stage: Mapped[str] = mapped_column(String(30), nullable=False)
    entered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OrderPayment(Base):
    """v2.9: a payment proof on a sales order. Never deleted; only its check (verify / reject) is recorded."""

    __tablename__ = "order_payments"

    approved_by: Mapped[str | None] = mapped_column(String(40))  # v2.113: Box / Satish Sir / Himanshu Sir / Lallan Sir
    manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))  # v2.115: no screenshot
    id: Mapped[int] = pk()
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False)
    checkpoint: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    mode: Mapped[str] = mapped_column(String(12), nullable=False)
    paid_on: Mapped[date] = mapped_column(Date, nullable=False)
    reference: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(Text)
    file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("order_files.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    added_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    verified_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    # v2.10: bank reconciliation
    bank_status: Mapped[str | None] = mapped_column(String(14))
    bank_line_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("bank_lines.id", ondelete="SET NULL"))
    bank_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    bank_flag_notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # v2.27: recorded without a proof by the Boss / management (temporary option)
    no_proof: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    no_proof_reason: Mapped[str | None] = mapped_column(String(500))
    # v2.35: what the AI read from the proof (found / none / failed) and the number it read
    proof_read_status: Mapped[str | None] = mapped_column(String(8))
    proof_read_ref: Mapped[str | None] = mapped_column(String(80))

    file: Mapped[OrderFile | None] = relationship(foreign_keys=[file_id])
    added_by: Mapped[User | None] = relationship(foreign_keys=[added_by_id])
    verified_by: Mapped[User | None] = relationship(foreign_keys=[verified_by_id])


class BankStatement(Base):
    """v2.10: an uploaded bank statement."""

    __tablename__ = "bank_statements"

    id: Mapped[int] = pk()
    account_no: Mapped[str] = mapped_column(String(40), nullable=False)
    bank: Mapped[str | None] = mapped_column(String(80))
    period_from: Mapped[date | None] = mapped_column(Date)
    period_to: Mapped[date | None] = mapped_column(Date)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(80), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    lines_read: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lines_new: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    credits_total: Mapped[Decimal] = mapped_column(Numeric(16, 2), nullable=False, default=Decimal("0"))
    matched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    flagged: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    uploaded_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))

    uploaded_by: Mapped[User] = relationship(foreign_keys=[uploaded_by_id])


class BankLine(Base):
    """v2.10: a credit (money received) line from a bank statement. One line matches one payment at most."""

    __tablename__ = "bank_lines"

    id: Mapped[int] = pk()
    statement_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("bank_statements.id", ondelete="CASCADE"), nullable=False)
    account_no: Mapped[str] = mapped_column(String(40), nullable=False)
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    value_date: Mapped[date | None] = mapped_column(Date)
    narration: Mapped[str] = mapped_column(Text, nullable=False)
    ref_no: Mapped[str | None] = mapped_column(String(80))
    refs: Mapped[str] = mapped_column(Text, nullable=False, default="")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    balance: Mapped[Decimal | None] = mapped_column(Numeric(16, 2))
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="other")
    payment_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("order_payments.id", ondelete="SET NULL"), unique=True)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))



class OrderItemDesign(Base):
    """v2.28: the design state of one product of an order (own proofs, approval and 3 free rejections)."""

    __tablename__ = "order_item_designs"

    item_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("order_items.id", ondelete="CASCADE"), primary_key=True)
    order_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_started", server_default=text("'not_started'"))
    rejections: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    extra_granted: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    extra_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    pending_version_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("order_design_versions.id", ondelete="SET NULL"))
    approved_version_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("order_design_versions.id", ondelete="SET NULL"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = updated_at_col()


class PlateSend(Base):
    """v2.112: plates made — one row per plate e-mail (one total for the whole e-mail) or plate marked sent by hand."""
    __tablename__ = "plate_sends"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    sent_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    vendor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("vendors.id", ondelete="SET NULL"))
    vendor_name: Mapped[str] = mapped_column(String(200), nullable=False)
    plates: Mapped[int] = mapped_column(Integer, nullable=False)
    order_ids: Mapped[list[int]] = mapped_column(PG_ARRAY(BigInteger), nullable=False, default=list)
    order_codes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    manual: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    gmail_id: Mapped[str | None] = mapped_column(String(100))
    failed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    note: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = updated_at_col()
