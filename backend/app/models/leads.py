"""Daily lead report (v2.5)."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, pk, updated_at_col
from app.models.user import User


class LeadReport(Base):
    __tablename__ = "lead_reports"

    id: Mapped[int] = pk()
    report_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    submitted_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = updated_at_col()
    remarks: Mapped[str | None] = mapped_column(Text)
    unlocked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    unlocked_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    screenshot_name: Mapped[str | None] = mapped_column(String(255))
    screenshot_stored: Mapped[str | None] = mapped_column(String(80))
    screenshot_size: Mapped[int | None] = mapped_column(Integer)
    screenshot_type: Mapped[str | None] = mapped_column(String(120))

    submitted_by: Mapped[User] = relationship(foreign_keys=[submitted_by_id])
    updated_by: Mapped[User | None] = relationship(foreign_keys=[updated_by_id])
    funds: Mapped[list["LeadReportFund"]] = relationship(  # v2.56
        back_populates="report", cascade="all, delete-orphan", order_by="LeadReportFund.id")
    rows: Mapped[list["LeadReportRow"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", order_by="LeadReportRow.position"
    )


class LeadReportRow(Base):
    __tablename__ = "lead_report_rows"

    id: Mapped[int] = pk()
    report_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("lead_reports.id", ondelete="CASCADE"), nullable=False)
    position: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    business: Mapped[str] = mapped_column(String(20), nullable=False)
    platform: Mapped[str] = mapped_column(String(10), nullable=False)
    leads: Mapped[int] = mapped_column(Integer, nullable=False)
    spend: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    note: Mapped[str | None] = mapped_column(String(200))
    # v2.106: a row for one ad set (business / platform copied from it) and its daily budget on that day
    ad_set_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("lead_ad_sets.id", ondelete="RESTRICT"))
    budget: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))

    report: Mapped[LeadReport] = relationship(back_populates="rows")
    ad_set: Mapped["LeadAdSet | None"] = relationship()


class LeadAdSet(Base):
    """v2.106: an ad set, created once (name, business, platform, daily budget, targeting, reel links)."""
    __tablename__ = "lead_ad_sets"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    business: Mapped[str] = mapped_column(String(20), nullable=False)
    platform: Mapped[str] = mapped_column(String(10), nullable=False)
    daily_budget: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    targeting: Mapped[str | None] = mapped_column(Text)
    reel_links: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    whatsapp_number: Mapped[str | None] = mapped_column(String(20))  # v2.106.1
    whatsapp_holder: Mapped[str | None] = mapped_column(String(120))  # who holds that phone
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="running")
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = updated_at_col()


class LeadQualityReport(Base):
    """v2.106: the daily lead quality report (Satish Sir) for one lead report window."""
    __tablename__ = "lead_quality_reports"

    id: Mapped[int] = pk()
    report_date: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    submitted_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = updated_at_col()

    submitted_by: Mapped[User] = relationship(foreign_keys=[submitted_by_id])
    updated_by: Mapped[User | None] = relationship(foreign_keys=[updated_by_id])
    rows: Mapped[list["LeadQualityRow"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", order_by="LeadQualityRow.id")


class LeadQualityRow(Base):
    __tablename__ = "lead_quality_rows"

    id: Mapped[int] = pk()
    report_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("lead_quality_reports.id", ondelete="CASCADE"), nullable=False)
    ad_set_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("lead_ad_sets.id", ondelete="RESTRICT"), nullable=False)
    analysed: Mapped[int] = mapped_column(Integer, nullable=False)
    quality: Mapped[str] = mapped_column(String(15), nullable=False)
    observation: Mapped[str | None] = mapped_column(Text)

    report: Mapped[LeadQualityReport] = relationship(back_populates="rows")
    ad_set: Mapped[LeadAdSet] = relationship()


class LeadReportFund(Base):
    """v2.56: ad funds of one Business + Platform on one report: available now, added since the last report, used."""
    __tablename__ = "lead_report_funds"

    id: Mapped[int] = pk()
    report_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("lead_reports.id", ondelete="CASCADE"), nullable=False)
    business: Mapped[str] = mapped_column(String(20), nullable=False)
    platform: Mapped[str] = mapped_column(String(10), nullable=False)
    opening: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))  # only on the first entry of a Business + Platform
    added: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("0"))
    available: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    used: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    report: Mapped[LeadReport] = relationship(back_populates="funds")
