"""v2.117: WhatsApp Leads (phase 1) — enquiries from MSG91, one lead per customer phone number."""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, pk


class WaWebhookEvent(Base):
    """Every request MSG91 sends, saved raw before anything else is done with it."""
    __tablename__ = "wa_webhook_events"

    id: Mapped[int] = pk()
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="msg91")
    uuid: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="new")  # new/processed/duplicate/ignored/error
    error: Mapped[str | None] = mapped_column(Text)
    content_type: Mapped[str | None] = mapped_column(String(120))
    payload: Mapped[dict | list | None] = mapped_column(JSONB)
    raw_text: Mapped[str | None] = mapped_column(Text)  # only when the body wasn't JSON
    remote_ip: Mapped[str | None] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lead_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("wa_leads.id", ondelete="SET NULL"))


class WaLead(Base):
    __tablename__ = "wa_leads"

    id: Mapped[int] = pk()
    phone: Mapped[str] = mapped_column(String(20), nullable=False, unique=True)
    name: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="pending")
    first_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_message_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    first_number: Mapped[str | None] = mapped_column(String(20))
    last_number: Mapped[str | None] = mapped_column(String(20))
    first_text: Mapped[str | None] = mapped_column(Text)
    ad_id: Mapped[str | None] = mapped_column(String(64))
    ad_source_url: Mapped[str | None] = mapped_column(Text)
    ad_headline: Mapped[str | None] = mapped_column(Text)
    ctwa_clid: Mapped[str | None] = mapped_column(Text)
    referral: Mapped[dict | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(),
                                                 onupdate=func.now())


class WaLeadMessage(Base):
    __tablename__ = "wa_lead_messages"

    id: Mapped[int] = pk()
    lead_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("wa_leads.id", ondelete="CASCADE"), nullable=False)
    event_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("wa_webhook_events.id", ondelete="SET NULL"))
    uuid: Mapped[str | None] = mapped_column(String(120))
    integrated_number: Mapped[str | None] = mapped_column(String(20))
    customer_name: Mapped[str | None] = mapped_column(String(200))
    content_type: Mapped[str | None] = mapped_column(String(40))
    text: Mapped[str | None] = mapped_column(Text)
    caption: Mapped[str | None] = mapped_column(Text)
    button: Mapped[dict | list | str | None] = mapped_column(JSONB)
    interactive: Mapped[dict | list | str | None] = mapped_column(JSONB)
    location: Mapped[dict | None] = mapped_column(JSONB)
    media_url: Mapped[str | None] = mapped_column(Text)
    media_filename: Mapped[str | None] = mapped_column(String(255))
    media_stored: Mapped[str | None] = mapped_column(String(120))
    media_type: Mapped[str | None] = mapped_column(String(120))
    media_size: Mapped[int | None] = mapped_column(Integer)
    media_status: Mapped[str] = mapped_column(String(10), nullable=False, default="none")  # none/pending/saved/failed
    media_error: Mapped[str | None] = mapped_column(String(300))
    media_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    referral: Mapped[dict | None] = mapped_column(JSONB)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
