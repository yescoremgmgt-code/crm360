"""Attachments, approvals, activity logs, notifications and announcements."""
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import CHAR, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.enums import ApprovalDecision, AttachmentCategory, sql_in
from app.models.user import User


class TaskAttachment(Base):
    __tablename__ = "task_attachments"
    __table_args__ = (
        UniqueConstraint("stored_filename", name="uq_task_attachments_stored_filename"),
        CheckConstraint("size_bytes > 0", name="ck_task_attachments_size"),
        CheckConstraint(
            f"category IN ({sql_in(AttachmentCategory)})", name="ck_task_attachments_category"
        ),
        Index("ix_task_attachments_task", "task_id", postgresql_where=text("deleted_at IS NULL")),
    )

    id: Mapped[int] = pk()
    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False
    )
    comment_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("task_comments.id", ondelete="SET NULL")
    )
    uploaded_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    category: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=AttachmentCategory.GENERAL.value
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(80), nullable=False)
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_by_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )

    uploaded_by: Mapped[User] = relationship(foreign_keys=[uploaded_by_id])


class TaskApproval(Base):
    __tablename__ = "task_approvals"
    __table_args__ = (
        CheckConstraint(
            f"decision IN ({sql_in(ApprovalDecision)})", name="ck_task_approvals_decision"
        ),
        CheckConstraint(
            "(decision = 'pending' AND reviewed_at IS NULL) OR "
            "(decision <> 'pending' AND reviewed_at IS NOT NULL AND reviewer_id IS NOT NULL)",
            name="ck_task_approvals_reviewed",
        ),
        CheckConstraint(
            "reviewer_id IS NULL OR reviewer_id <> submitted_by_id",
            name="ck_task_approvals_not_self",
        ),
        Index("ix_task_approvals_task", "task_id", text("submitted_at DESC")),
        Index(
            "uq_task_approvals_one_pending",
            "task_id",
            unique=True,
            postgresql_where=text("decision = 'pending'"),
        ),
    )

    id: Mapped[int] = pk()
    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="RESTRICT"), nullable=False
    )
    submitted_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    submitted_at: Mapped[datetime] = created_at_col()
    submission_note: Mapped[str | None] = mapped_column(Text)
    decision: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=ApprovalDecision.PENDING.value
    )
    reviewer_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    review_note: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Two-step approval for tasks an employee assigned: the assigner first, then the Boss.
    review_stage: Mapped[str] = mapped_column(String(10), nullable=False, server_default="boss", default="boss")
    assigner_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    assigner_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigner_note: Mapped[str | None] = mapped_column(Text)
    boss_override: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"), default=False)

    submitted_by: Mapped[User] = relationship(foreign_keys=[submitted_by_id])
    reviewer: Mapped[User | None] = relationship(foreign_keys=[reviewer_id])
    assigner: Mapped[User | None] = relationship(foreign_keys=[assigner_id])


class ActivityLog(Base):
    """Permanent audit trail. The database rejects UPDATE and DELETE on this table."""

    __tablename__ = "task_activity_logs"
    __table_args__ = (
        Index("ix_task_activity_logs_task", "task_id", "created_at"),
        Index("ix_task_activity_logs_actor", "actor_id", "created_at"),
        Index("ix_task_activity_logs_created", text("created_at DESC")),
        Index("ix_task_activity_logs_action", "action"),
    )

    id: Mapped[int] = pk()
    task_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="RESTRICT")
    )
    actor_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT")
    )
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger)
    details: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict
    )
    ip_address: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at_col()


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_created", "user_id", text("created_at DESC")),
        Index("ix_notifications_user_unread", "user_id", postgresql_where=text("is_read = false")),
    )

    id: Mapped[int] = pk()
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str | None] = mapped_column(Text)
    task_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="CASCADE")
    )
    actor_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    link: Mapped[str | None] = mapped_column(String(255))
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class Announcement(Base):
    __tablename__ = "announcements"
    __table_args__ = (
        CheckConstraint(
            "expires_at IS NULL OR expires_at > published_at", name="ck_announcements_expiry"
        ),
        Index(
            "ix_announcements_published",
            text("published_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = pk()
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false"), default=False
    )
    created_by_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    published_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
