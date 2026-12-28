"""GST bills (v2.7)."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, pk
from app.models.user import User


class BillingProfile(Base):
    __tablename__ = "billing_profiles"

    business: Mapped[str] = mapped_column(String(20), primary_key=True)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trade_name: Mapped[str | None] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(Text, nullable=False)
    state: Mapped[str] = mapped_column(String(60), nullable=False)
    state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    gstin: Mapped[str | None] = mapped_column(String(15))
    pan: Mapped[str | None] = mapped_column(String(10))
    phone: Mapped[str | None] = mapped_column(String(40))
    email: Mapped[str | None] = mapped_column(String(255))
    bank_name: Mapped[str | None] = mapped_column(String(120))
    account_name: Mapped[str | None] = mapped_column(String(160))
    account_no: Mapped[str | None] = mapped_column(String(40))
    ifsc: Mapped[str | None] = mapped_column(String(15))
    branch: Mapped[str | None] = mapped_column(String(120))
    upi_id: Mapped[str | None] = mapped_column(String(80))
    invoice_prefix: Mapped[str] = mapped_column(String(10), nullable=False)
    default_hsn: Mapped[str | None] = mapped_column(String(10))
    default_gst: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("18"))
    terms: Mapped[str | None] = mapped_column(Text)
    estimate_terms: Mapped[str | None] = mapped_column(Text)  # v2.12: default terms on new estimates
    # v2.71: the bill's look (copied onto each NEW bill when it is made; older bills keep the classic look)
    theme_design: Mapped[str] = mapped_column(String(10), nullable=False, default="classic")  # classic|modern|bold
    theme_color: Mapped[str | None] = mapped_column(String(7))  # "#1e3a8a"
    logo_file: Mapped[str | None] = mapped_column(String(80))  # storage/branding/logo-<business>-<n>.png
    show_bank: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))


class Invoice(Base):
    __tablename__ = "invoices"

    id: Mapped[int] = pk()
    invoice_no: Mapped[str] = mapped_column(String(30), nullable=False)  # v2.87: plain, unique per business
    old_invoice_no: Mapped[str | None] = mapped_column(String(30))  # v2.87: number before the renumbering
    business: Mapped[str] = mapped_column(String(20), ForeignKey("billing_profiles.business", ondelete="RESTRICT"), nullable=False)
    fy: Mapped[str] = mapped_column(String(7), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="RESTRICT"))
    bill_type: Mapped[str] = mapped_column(String(10), nullable=False, default="printing")  # v2.88: printing | digital
    delivery_charges: Mapped[str | None] = mapped_column(String(20))  # v2.91: printed on the bill (printing bills)
    replaces_id: Mapped[int | None] = mapped_column(BigInteger)  # v2.86: made by moving that bill to this business
    # v2.98: "crm" = made here; "other" = a bill made in other software, recorded with its own number
    source: Mapped[str] = mapped_column(String(10), nullable=False, default="crm", server_default="crm")
    original_file_id: Mapped[int | None] = mapped_column(BigInteger)  # v2.98: the original PDF (an order file)
    seller: Mapped[dict] = mapped_column(JSONB, nullable=False)
    customer_name: Mapped[str] = mapped_column(String(200), nullable=False)
    customer_company: Mapped[str | None] = mapped_column(String(200))
    customer_address: Mapped[str | None] = mapped_column(Text)
    customer_gstin: Mapped[str | None] = mapped_column(String(15))
    customer_phone: Mapped[str | None] = mapped_column(String(40))
    customer_state: Mapped[str] = mapped_column(String(60), nullable=False)
    customer_state_code: Mapped[str] = mapped_column(String(2), nullable=False)
    ship_to: Mapped[str | None] = mapped_column(Text)
    supply_type: Mapped[str] = mapped_column(String(10), nullable=False)
    taxable_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    cgst_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    sgst_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    igst_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    round_off: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("0"))
    grand_total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    amount_in_words: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="issued")
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # v2.16: bills can be edited (history in invoice_versions)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    edited_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))

    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    cancelled_by: Mapped[User | None] = relationship(foreign_keys=[cancelled_by_id])
    edited_by: Mapped[User | None] = relationship(foreign_keys=[edited_by_id])
    items: Mapped[list["InvoiceItem"]] = relationship(back_populates="invoice", order_by="InvoiceItem.position")


class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id: Mapped[int] = pk()
    invoice_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    hsn: Mapped[str | None] = mapped_column(String(10))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    rate: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    taxable: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    cgst: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    sgst: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    igst: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)

    invoice: Mapped[Invoice] = relationship(back_populates="items")


class InvoiceVersion(Base):
    """v2.16: a bill as it was before an edit (never changed or deleted)."""

    __tablename__ = "invoice_versions"

    id: Mapped[int] = pk()
    invoice_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False)
    replaced_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    replaced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)

    replaced_by: Mapped[User | None] = relationship(foreign_keys=[replaced_by_id])


class BillEditRequest(Base):
    """v2.16: after dispatch, Satish / Lallan Sir need the Boss's permission to edit a bill (one edit each)."""

    __tablename__ = "bill_edit_requests"

    id: Mapped[int] = pk()
    invoice_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    requested_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    decided_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    requested_by: Mapped[User] = relationship(foreign_keys=[requested_by_id])
    decided_by: Mapped[User | None] = relationship(foreign_keys=[decided_by_id])
