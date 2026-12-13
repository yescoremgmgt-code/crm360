"""Claude connection (OAuth 2.1 + MCP). Only the Boss account can complete a connection."""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import CHAR, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, created_at_col, pk
from app.models.user import User


class AppSetting(Base):
    """Small key/value switches set by the boss in Settings."""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = created_at_col()
    updated_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="SET NULL"))


class OAuthClient(Base):
    """An app that registered to connect (in practice: Claude)."""

    __tablename__ = "oauth_clients"
    __table_args__ = (UniqueConstraint("client_id", name="uq_oauth_clients_client_id"),)

    id: Mapped[int] = pk()
    client_id: Mapped[str] = mapped_column(String(64), nullable=False)
    client_secret_hash: Mapped[str | None] = mapped_column(CHAR(64))
    client_name: Mapped[str] = mapped_column(String(200), nullable=False)
    redirect_uris: Mapped[list] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OAuthCode(Base):
    """One-time authorization code (10 minutes), bound to PKCE."""

    __tablename__ = "oauth_codes"
    __table_args__ = (UniqueConstraint("code_hash", name="uq_oauth_codes_code_hash"),)

    id: Mapped[int] = pk()
    code_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    client_pk: Mapped[int] = mapped_column(BigInteger, ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    redirect_uri: Mapped[str] = mapped_column(Text, nullable=False)
    code_challenge: Mapped[str] = mapped_column(String(128), nullable=False)
    scope: Mapped[str] = mapped_column(String(200), nullable=False)
    resource: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()


class OAuthToken(Base):
    """Access token (1 hour) + refresh token (30 days, rotated on use). Only hashes are stored."""

    __tablename__ = "oauth_tokens"
    __table_args__ = (
        UniqueConstraint("access_hash", name="uq_oauth_tokens_access_hash"),
        UniqueConstraint("refresh_hash", name="uq_oauth_tokens_refresh_hash"),
        Index("ix_oauth_tokens_user_id", "user_id"),
    )

    id: Mapped[int] = pk()
    client_pk: Mapped[int] = mapped_column(BigInteger, ForeignKey("oauth_clients.id", ondelete="CASCADE"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    access_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    refresh_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    scope: Mapped[str] = mapped_column(String(200), nullable=False)
    access_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    refresh_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = created_at_col()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    client: Mapped[OAuthClient] = relationship()
    user: Mapped[User] = relationship()
