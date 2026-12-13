from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Text,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk
from app.models.enums import CommentRevisionAction, sql_in
from app.models.user import User


class TaskComment(Base):
    """A message in a task's own conversation thread. Never hard-deleted."""

    __tablename__ = "task_comments"
    __table_args__ = (
        CheckConstraint(
            "char_length(body) BETWEEN 1 AND 10000", name="ck_task_comments_body_length"
        ),
        Index("ix_task_comments_task_created", "task_id", "created_at", "id"),
        Index("ix_task_comments_search", "search_vector", postgresql_using="gin"),
    )

    id: Mapped[int] = pk()
    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False
    )
    author_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    parent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("task_comments.id", ondelete="RESTRICT")
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)
    search_vector: Mapped[str | None] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple', coalesce(body, ''))", persisted=True)
    )
    created_at: Mapped[datetime] = created_at_col()
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )

    author: Mapped[User] = relationship(foreign_keys=[author_id])
    parent: Mapped["TaskComment | None"] = relationship(remote_side="TaskComment.id")
    attachments: Mapped[list["TaskAttachment"]] = relationship(  # noqa: F821
        "TaskAttachment",
        primaryjoin="and_(TaskAttachment.comment_id == TaskComment.id, TaskAttachment.deleted_at.is_(None))",
        viewonly=True,
        order_by="TaskAttachment.id",
    )
    # v2.21: My Drive files shared in this message
    drive_shares: Mapped[list["TaskDriveShare"]] = relationship(  # noqa: F821
        "TaskDriveShare", viewonly=True, order_by="TaskDriveShare.id",
        primaryjoin="TaskDriveShare.comment_id == TaskComment.id",
    )


class TaskCommentRevision(Base):
    """Previous text of a message, kept whenever it is edited or deleted (append-only)."""

    __tablename__ = "task_comment_revisions"
    __table_args__ = (
        CheckConstraint(
            f"action IN ({sql_in(CommentRevisionAction)})", name="ck_task_comment_revisions_action"
        ),
        Index("ix_task_comment_revisions_comment", "comment_id"),
    )

    id: Mapped[int] = pk()
    comment_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("task_comments.id", ondelete="RESTRICT"), nullable=False
    )
    action: Mapped[str] = mapped_column(String(10), nullable=False)
    previous_body: Mapped[str] = mapped_column(Text, nullable=False)
    changed_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    changed_at: Mapped[datetime] = created_at_col()

    changed_by: Mapped[User] = relationship(foreign_keys=[changed_by_id])


class TaskCommentRead(Base):
    """Read receipt: the newest message each participant has seen in a task thread."""

    __tablename__ = "task_comment_reads"

    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    last_read_comment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("task_comments.id", ondelete="SET NULL")
    )
    read_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
