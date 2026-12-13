"""v2.30: group chats made by the Boss."""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk, updated_at_col
from app.models.user import User


class ChatGroup(Base):
    __tablename__ = "chat_groups"

    id: Mapped[int] = pk()
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    description: Mapped[str | None] = mapped_column(String(300))
    color: Mapped[str] = mapped_column(String(12), nullable=False, default="navy")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="normal")
    confidential: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = updated_at_col()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatGroupMember(Base):
    __tablename__ = "chat_group_members"

    group_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chat_groups.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    added_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    added_at: Mapped[datetime] = created_at_col()
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_read_id: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user: Mapped[User] = relationship(foreign_keys=[user_id])


class ChatGroupMessage(Base):
    __tablename__ = "chat_group_messages"

    id: Mapped[int] = pk()
    group_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chat_groups.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))
    parent_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("chat_group_messages.id", ondelete="SET NULL"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    author: Mapped[User | None] = relationship(foreign_keys=[author_id])
    files: Mapped[list["ChatGroupFile"]] = relationship(order_by="ChatGroupFile.id", viewonly=True,
                                                         primaryjoin="ChatGroupFile.message_id == ChatGroupMessage.id")


class ChatGroupFile(Base):
    __tablename__ = "chat_group_files"

    id: Mapped[int] = pk()
    message_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chat_group_messages.id", ondelete="CASCADE"), nullable=False)
    group_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("chat_groups.id", ondelete="CASCADE"), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str | None] = mapped_column(String(80))
    content_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    drive_file_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("drive_files.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_col()
