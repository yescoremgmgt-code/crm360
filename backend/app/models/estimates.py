"""v2.12: estimates (quotations) a salesperson sends to a customer before an order. No GST."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Computed, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.orders import SalesOrder, _ItemColumns
from app.models.user import User

ESTIMATE_CODE_SQL = (
    "'EST-' || CASE WHEN estimate_number < 10000 "
    "THEN lpad(estimate_number::text, 4, '0') ELSE estimate_number::text END"
)


class Estimate(Base):
    __tablename__ = "estimates"

    id: Mapped[int] = pk()
    estimate_number: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("nextval('estimate_number_seq')")
    )
    estimate_code: Mapped[str] = mapped_column(String(20), Computed(ESTIMATE_CODE_SQL, persisted=True))
    salesperson_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="draft")
    customer_name: Mapped[str] = mapped_column(String(160), nullable=False)
    customer_company: Mapped[str | None] = mapped_column(String(160))
    customer_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_email: Mapped[str | None] = mapped_column(String(255))
    address: Mapped[str | None] = mapped_column(Text)
    city: Mapped[str | None] = mapped_column(String(80))
    state: Mapped[str | None] = mapped_column(String(80))
    estimate_date: Mapped[date] = mapped_column(Date, nullable=False)
    valid_until: Mapped[date] = mapped_column(Date, nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    discount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    total: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    # v2.55: GST — tax_mode NULL = an older estimate without GST
    tax_mode: Mapped[str | None] = mapped_column(String(10))
    gstin: Mapped[str | None] = mapped_column(String(15))
    taxable_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    gst_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    terms: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reject_reason: Mapped[str | None] = mapped_column(Text)
    order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="SET NULL"))
    converted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    salesperson: Mapped[User] = relationship(foreign_keys=[salesperson_id])
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
    order: Mapped[SalesOrder | None] = relationship(foreign_keys=[order_id])
    items: Mapped[list["EstimateItem"]] = relationship(
        back_populates="estimate", order_by="EstimateItem.position", cascade="all, delete-orphan"
    )


class EstimateItem(_ItemColumns, Base):
    __tablename__ = "estimate_items"

    id: Mapped[int] = pk()
    estimate_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("estimates.id", ondelete="CASCADE"), nullable=False)
    estimate: Mapped[Estimate] = relationship(back_populates="items")
    # v2.55: GST per product (0, 5 or 18); taxable / gst / line_total are after the estimate's discount
    gst_rate: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False, default=Decimal("18"))
    taxable: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    gst: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    line_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
