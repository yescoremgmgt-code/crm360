"""v2.33: paper stock held at vendors."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.orders import SalesOrder, Vendor
from app.models.user import User


class PaperType(Base):
    __tablename__ = "paper_types"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class PaperStockMove(Base):
    __tablename__ = "paper_stock_moves"

    id: Mapped[int] = pk()
    vendor_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=False)
    paper_type_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("paper_types.id", ondelete="RESTRICT"), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    qty: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("sales_orders.id", ondelete="CASCADE"))
    moved_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    vendor: Mapped[Vendor] = relationship()
    paper_type: Mapped[PaperType] = relationship()
    order: Mapped[SalesOrder | None] = relationship()
    created_by: Mapped[User | None] = relationship()
