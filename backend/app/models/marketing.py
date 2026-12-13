"""v2.39: digital marketing deliverables (YCE Network)."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Integer, Numeric, String, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.user import User


class MkClient(Base):
    __tablename__ = "mk_clients"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(20))
    business: Mapped[str | None] = mapped_column(String(160))
    city: Mapped[str | None] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=text("true"))
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    handlers: Mapped[list["MkHandler"]] = relationship(cascade="all, delete-orphan", lazy="selectin",
                                                       order_by="MkHandler.id")


class MkHandler(Base):
    """v2.40: who handles which area of a client (social = posts & reels, ads, seo, blogs, shoots)."""

    __tablename__ = "mk_client_handlers"

    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("mk_clients.id", ondelete="CASCADE"), nullable=False)
    area: Mapped[str] = mapped_column(String(10), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = created_at_col()

    user: Mapped[User] = relationship(lazy="selectin")


class MkPlan(Base):
    __tablename__ = "mk_plans"

    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("mk_clients.id", ondelete="CASCADE"), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    posts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reels: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blogs: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    shoots: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    platforms: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)
    seo_scope: Mapped[str] = mapped_column(String(8), nullable=False, default="none")
    keywords: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)
    ads_platforms: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)
    note: Mapped[str | None] = mapped_column(String(1000))
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()


class MkItem(Base):
    __tablename__ = "mk_items"

    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("mk_clients.id", ondelete="CASCADE"), nullable=False)
    month: Mapped[date] = mapped_column(Date, nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    done_on: Mapped[date] = mapped_column(Date, nullable=False)
    platform: Mapped[str | None] = mapped_column(String(30))
    title: Mapped[str | None] = mapped_column(String(200))
    link: Mapped[str | None] = mapped_column(String(500))
    note: Mapped[str | None] = mapped_column(String(1000))
    job_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("video_jobs.id", ondelete="SET NULL"))  # v2.46
    done_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    done_by: Mapped[User | None] = relationship()


class MkCampaign(Base):
    __tablename__ = "mk_campaigns"

    id: Mapped[int] = pk()
    client_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("mk_clients.id", ondelete="CASCADE"), nullable=False)
    month: Mapped[date] = mapped_column(Date, nullable=False)
    platform: Mapped[str] = mapped_column(String(10), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    objective: Mapped[str | None] = mapped_column(String(160))
    budget: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    spent: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(1000))
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()

    metrics: Mapped[list["MkMetric"]] = relationship(order_by="MkMetric.position", cascade="all, delete-orphan")


class MkMetric(Base):
    __tablename__ = "mk_campaign_metrics"

    id: Mapped[int] = pk()
    campaign_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("mk_campaigns.id", ondelete="CASCADE"), nullable=False)
    metric: Mapped[str] = mapped_column(String(60), nullable=False)
    target: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    achieved: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=0)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
