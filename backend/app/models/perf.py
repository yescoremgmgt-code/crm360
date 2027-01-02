"""v2.119: Speed report samples."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk


class PerfSample(Base):
    __tablename__ = "perf_samples"

    id: Mapped[int] = pk()
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(8), nullable=False)  # open (app opened) / page (moved to another page)
    path: Mapped[str] = mapped_column(String(160), nullable=False)
    ms: Mapped[int] = mapped_column(Integer, nullable=False)
    timed_out: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requests: Mapped[int | None] = mapped_column(SmallInteger)
    device: Mapped[str | None] = mapped_column(String(80))
    os: Mapped[str | None] = mapped_column(String(40))
    browser: Mapped[str | None] = mapped_column(String(40))
    installed: Mapped[bool | None] = mapped_column(Boolean)
    memory_gb: Mapped[Decimal | None] = mapped_column(Numeric(4, 2))
    cpus: Mapped[int | None] = mapped_column(SmallInteger)
    net: Mapped[str | None] = mapped_column(String(12))
    screen_w: Mapped[int | None] = mapped_column(SmallInteger)
    app_version: Mapped[str | None] = mapped_column(String(20))
