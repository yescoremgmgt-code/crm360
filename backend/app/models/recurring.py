"""v2.68: recurring task series, and each employee's roles & responsibilities."""
from datetime import date, datetime

from sqlalchemy import BigInteger, Date, DateTime, ForeignKey, Integer, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk
from app.models.user import User


class TaskSeries(Base):
    """A task that repeats: each occurrence is created as a normal task on its day (07:00 India time)."""

    __tablename__ = "task_series"

    id: Mapped[int] = pk()
    # what each occurrence looks like
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    department_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("departments.id", ondelete="SET NULL"))
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    expected_result: Mapped[str | None] = mapped_column(Text)
    instructions: Mapped[str | None] = mapped_column(Text)
    additional_notes: Mapped[str | None] = mapped_column(Text)
    assignee_ids: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), nullable=False)
    milestones: Mapped[list] = mapped_column(JSONB, nullable=False, default=list)
    # when
    freq: Mapped[str] = mapped_column(String(10), nullable=False)  # daily | weekly | monthly | every_n
    every_n: Mapped[int | None] = mapped_column(SmallInteger)
    weekdays: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger), nullable=False, default=list)  # weekly: 0=Mon
    skip_weekdays: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger), nullable=False, default=list)  # daily
    month_day: Mapped[int | None] = mapped_column(SmallInteger)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_mode: Mapped[str] = mapped_column(String(8), nullable=False, default="never")  # never | count | until
    end_count: Mapped[int | None] = mapped_column(Integer)
    end_date: Mapped[date | None] = mapped_column(Date)
    # state
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active")  # active|paused|stopped|finished
    created_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_run_date: Mapped[date | None] = mapped_column(Date)
    created_by_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    stopped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stopped_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))

    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])


class UserResponsibility(Base):
    """One saved version of an employee's roles & responsibilities (newest = current)."""

    __tablename__ = "user_responsibilities"

    id: Mapped[int] = pk()
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    ack_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # "I have read and understood"

    updated_by: Mapped[User | None] = relationship(foreign_keys=[updated_by_id])
