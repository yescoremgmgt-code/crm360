"""v2.19: personal task labels and stars."""
from datetime import datetime

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, created_at_col, pk


class TaskLabel(Base):
    __tablename__ = "task_labels"

    id: Mapped[int] = pk()
    owner_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    color: Mapped[str] = mapped_column(String(12), nullable=False, default="blue")
    created_at: Mapped[datetime] = created_at_col()


class TaskLabelLink(Base):
    __tablename__ = "task_label_links"

    label_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("task_labels.id", ondelete="CASCADE"), primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = created_at_col()


class TaskStar(Base):
    __tablename__ = "task_stars"

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    task_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
    created_at: Mapped[datetime] = created_at_col()
