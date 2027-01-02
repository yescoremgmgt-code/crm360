"""v2.117.0: WhatsApp Leads, phase 1 — every WhatsApp enquiry from MSG91 stored on one page.

wa_webhook_events : every request MSG91 sends, saved raw before anything else (uuid = duplicate check)
wa_leads          : one lead per customer phone number (digits with country code, e.g. 919876543210)
wa_lead_messages  : every message, with the number it came in on, ad details and our copy of any attachment

Revision ID: 0078_whatsapp_leads
Revises: 0077_manual_pay_links
"""
from alembic import op

revision = "0078_whatsapp_leads"
down_revision = "0077_manual_pay_links"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE wa_webhook_events (
    id BIGSERIAL PRIMARY KEY,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    source VARCHAR(20) NOT NULL DEFAULT 'msg91',
    uuid VARCHAR(120),
    status VARCHAR(12) NOT NULL DEFAULT 'new'
        CONSTRAINT ck_wa_events_status CHECK (status IN ('new', 'processed', 'duplicate', 'ignored', 'error')),
    error TEXT,
    content_type VARCHAR(120),
    payload JSONB,
    raw_text TEXT,
    remote_ip VARCHAR(64),
    attempts INTEGER NOT NULL DEFAULT 0,
    processed_at TIMESTAMPTZ,
    lead_id BIGINT
);
CREATE INDEX ix_wa_events_received ON wa_webhook_events (received_at DESC);
CREATE INDEX ix_wa_events_uuid ON wa_webhook_events (uuid) WHERE uuid IS NOT NULL;
CREATE INDEX ix_wa_events_open ON wa_webhook_events (status) WHERE status IN ('new', 'error');

CREATE TABLE wa_leads (
    id BIGSERIAL PRIMARY KEY,
    phone VARCHAR(20) NOT NULL CONSTRAINT uq_wa_leads_phone UNIQUE,
    name VARCHAR(200),
    status VARCHAR(12) NOT NULL DEFAULT 'pending'
        CONSTRAINT ck_wa_leads_status CHECK (status IN ('pending', 'doctor', 'printer', 'other')),
    first_message_at TIMESTAMPTZ NOT NULL,
    last_message_at TIMESTAMPTZ NOT NULL,
    message_count INTEGER NOT NULL DEFAULT 0,
    first_number VARCHAR(20),
    last_number VARCHAR(20),
    first_text TEXT,
    ad_id VARCHAR(64),
    ad_source_url TEXT,
    ad_headline TEXT,
    ctwa_clid TEXT,
    referral JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_wa_leads_last ON wa_leads (last_message_at DESC);
CREATE INDEX ix_wa_leads_first ON wa_leads (first_message_at DESC);
CREATE INDEX ix_wa_leads_status ON wa_leads (status);

CREATE TABLE wa_lead_messages (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES wa_leads(id) ON DELETE CASCADE,
    event_id BIGINT REFERENCES wa_webhook_events(id) ON DELETE SET NULL,
    uuid VARCHAR(120),
    integrated_number VARCHAR(20),
    customer_name VARCHAR(200),
    content_type VARCHAR(40),
    text TEXT,
    caption TEXT,
    button JSONB,
    interactive JSONB,
    location JSONB,
    media_url TEXT,
    media_filename VARCHAR(255),
    media_stored VARCHAR(120),
    media_type VARCHAR(120),
    media_size INTEGER,
    media_status VARCHAR(10) NOT NULL DEFAULT 'none'
        CONSTRAINT ck_wa_msg_media CHECK (media_status IN ('none', 'pending', 'saved', 'failed')),
    media_error VARCHAR(300),
    media_attempts INTEGER NOT NULL DEFAULT 0,
    referral JSONB,
    sent_at TIMESTAMPTZ,
    received_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_wa_msg_uuid ON wa_lead_messages (uuid) WHERE uuid IS NOT NULL;
CREATE INDEX ix_wa_msg_lead ON wa_lead_messages (lead_id, received_at);
CREATE INDEX ix_wa_msg_media_pending ON wa_lead_messages (media_status) WHERE media_status = 'pending';

ALTER TABLE wa_webhook_events ADD CONSTRAINT fk_wa_events_lead
    FOREIGN KEY (lead_id) REFERENCES wa_leads(id) ON DELETE SET NULL;
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS wa_lead_messages;
ALTER TABLE wa_webhook_events DROP CONSTRAINT IF EXISTS fk_wa_events_lead;
DROP TABLE IF EXISTS wa_leads;
DROP TABLE IF EXISTS wa_webhook_events;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
