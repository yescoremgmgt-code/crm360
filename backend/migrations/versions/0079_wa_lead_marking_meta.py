"""v2.118.0: WhatsApp Leads phase 2 — Doctor / Printer / Other marking with history, and the Meta reporting queue.

wa_leads          : + marked_by_id, marked_at
wa_lead_history   : every change of marking (who, when, old, new)
meta_sync_log     : every Meta call — Conversions API QualifiedLead (Doctor) and Custom Audience add / remove (Printer)
                    queued until the Meta keys are set on the server; one successful QualifiedLead per lead.

Revision ID: 0079_wa_marking_meta
Revises: 0078_whatsapp_leads
"""
from alembic import op

revision = "0079_wa_marking_meta"
down_revision = "0078_whatsapp_leads"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE wa_leads ADD COLUMN marked_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE wa_leads ADD COLUMN marked_at TIMESTAMPTZ;

CREATE TABLE wa_lead_history (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES wa_leads(id) ON DELETE CASCADE,
    user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    field VARCHAR(20) NOT NULL DEFAULT 'status',
    old_value VARCHAR(40),
    new_value VARCHAR(40),
    note VARCHAR(300),
    at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_wa_history_lead ON wa_lead_history (lead_id, at);

CREATE TABLE meta_sync_log (
    id BIGSERIAL PRIMARY KEY,
    lead_id BIGINT NOT NULL REFERENCES wa_leads(id) ON DELETE CASCADE,
    action VARCHAR(20) NOT NULL
        CONSTRAINT ck_meta_sync_action CHECK (action IN ('qualified_lead', 'audience_add', 'audience_remove')),
    status VARCHAR(16) NOT NULL DEFAULT 'queued'
        CONSTRAINT ck_meta_sync_status CHECK (status IN ('queued', 'sent', 'failed', 'not_reportable', 'cancelled')),
    event_id VARCHAR(80),
    event_time TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_try_at TIMESTAMPTZ,
    last_error TEXT,
    response JSONB,
    fbtrace_id VARCHAR(80),
    requested_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    sent_at TIMESTAMPTZ
);
CREATE INDEX ix_meta_sync_lead ON meta_sync_log (lead_id, id);
CREATE INDEX ix_meta_sync_open ON meta_sync_log (status, next_try_at) WHERE status IN ('queued', 'failed');
CREATE UNIQUE INDEX uq_meta_sync_qualified_sent ON meta_sync_log (lead_id) WHERE action = 'qualified_lead' AND status = 'sent';
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS meta_sync_log;
DROP TABLE IF EXISTS wa_lead_history;
ALTER TABLE wa_leads DROP COLUMN IF EXISTS marked_at;
ALTER TABLE wa_leads DROP COLUMN IF EXISTS marked_by_id;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
