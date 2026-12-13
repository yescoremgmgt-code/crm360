"""v2.38: the Boss's private Expenses section."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col


class FinAccount(Base):
    __tablename__ = "fin_accounts"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, default="bank")
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    note: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class FinCategory(Base):
    __tablename__ = "fin_categories"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False, default="expense")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = created_at_col()


class FinParty(Base):
    __tablename__ = "fin_parties"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))
    note: Mapped[str | None] = mapped_column(String(300))
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()


class FinEntry(Base):
    __tablename__ = "fin_entries"

    id: Mapped[int] = pk()
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    account_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("fin_accounts.id", ondelete="RESTRICT"))
    to_account_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("fin_accounts.id", ondelete="RESTRICT"))
    category_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("fin_categories.id", ondelete="SET NULL"))
    party_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("fin_parties.id", ondelete="RESTRICT"))
    note: Mapped[str | None] = mapped_column(String(500))
    file_name: Mapped[str | None] = mapped_column(String(255))
    file_stored: Mapped[str | None] = mapped_column(String(80))
    file_type: Mapped[str | None] = mapped_column(String(120))
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    account: Mapped[FinAccount | None] = relationship(foreign_keys=[account_id])
    to_account: Mapped[FinAccount | None] = relationship(foreign_keys=[to_account_id])
    category: Mapped[FinCategory | None] = relationship()
    party: Mapped[FinParty | None] = relationship()
