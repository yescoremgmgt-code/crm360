"""v2.42: the Boss's product list (dropdown on sales orders and estimates)."""
from datetime import datetime

from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Integer, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_col, pk


class ProductOption(Base):
    __tablename__ = "product_list"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = created_at_col()


class DmPackage(Base):
    """v2.54: Digital Marketing packages (Products page), with an optional default price."""
    __tablename__ = "dm_packages"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    default_price: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = created_at_col()
