"""v2.18: Ad Accounts — YCE Network clients whose ads we run: ad spend, payments received and our fee.

Revision ID: 0021_ad_accounts
Revises: 0020_gst_zero
Create Date: 2026-11-24

- users.ads_enabled: the Boss switches Ad Accounts on per person (the Boss always has it). Everyone with it
  sees all ad clients.
- ad_clients: one row per client. opening_balance = the balance before we started recording here
  (plus = advance the client has with us, minus = the client owes us). default_fee = their usual monthly fee.
- ad_entries: the client's passbook. kind = spend (ad money spent on a platform), payment (money the client
  gave us) or fee (our management fee). Balance = opening + payments - spend - fees.
  Deleted entries are kept (deleted_at) so the history always adds up.
- ad_entry_history: every add / edit / delete with before and after; frozen (no edits or deletes).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0021_ad_accounts"
down_revision = "0020_gst_zero"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE users ADD COLUMN ads_enabled BOOLEAN NOT NULL DEFAULT false;

CREATE TABLE ad_clients (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            VARCHAR(160) NOT NULL,
    business_name   VARCHAR(200),
    phone           VARCHAR(40),
    city            VARCHAR(80),
    business_type   VARCHAR(80),
    handled_by_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    opening_balance NUMERIC(14, 2) NOT NULL DEFAULT 0,
    default_fee     NUMERIC(12, 2) CHECK (default_fee IS NULL OR default_fee >= 0),
    notes           TEXT,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_by_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_ad_clients_name ON ad_clients (lower(name), lower(coalesce(business_name, '')));

CREATE TABLE ad_entries (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id         BIGINT NOT NULL REFERENCES ad_clients(id) ON DELETE CASCADE,
    kind              VARCHAR(10) NOT NULL CHECK (kind IN ('spend', 'payment', 'fee')),
    entry_date        DATE NOT NULL,
    period_to         DATE,
    platform          VARCHAR(20) CHECK (platform IS NULL OR platform IN ('meta', 'google', 'youtube', 'linkedin', 'other')),
    campaign          VARCHAR(200),
    amount            NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    mode              VARCHAR(10) CHECK (mode IS NULL OR mode IN ('upi', 'bank', 'cash', 'cheque', 'card', 'other')),
    reference         VARCHAR(80),
    description       VARCHAR(200),
    note              TEXT,
    original_filename VARCHAR(200),
    stored_filename   VARCHAR(80),
    content_type      VARCHAR(120),
    created_by_id     BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by_id     BIGINT REFERENCES users(id) ON DELETE SET NULL,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at        TIMESTAMPTZ,
    deleted_by_id     BIGINT REFERENCES users(id) ON DELETE SET NULL,
    delete_reason     VARCHAR(300),
    CONSTRAINT ck_ad_entries_platform CHECK (kind <> 'spend' OR platform IS NOT NULL),
    CONSTRAINT ck_ad_entries_period CHECK (period_to IS NULL OR period_to >= entry_date)
);
CREATE INDEX ix_ad_entries_client ON ad_entries (client_id, entry_date) WHERE deleted_at IS NULL;
CREATE INDEX ix_ad_entries_date ON ad_entries (entry_date) WHERE deleted_at IS NULL;

CREATE TABLE ad_entry_history (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id   BIGINT,              -- no foreign keys: the history is frozen
    entry_id    BIGINT,
    action      VARCHAR(20) NOT NULL,
    before_data JSONB,
    after_data  JSONB,
    reason      VARCHAR(300),
    user_id     BIGINT,
    user_name   VARCHAR(120),
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_ad_entry_history_client ON ad_entry_history (client_id, created_at DESC);
CREATE TRIGGER trg_ad_entry_history_frozen BEFORE UPDATE OR DELETE ON ad_entry_history
    FOR EACH ROW EXECUTE FUNCTION forbid_modification();
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS ad_entry_history;
DROP TABLE IF EXISTS ad_entries;
DROP TABLE IF EXISTS ad_clients;
ALTER TABLE users DROP COLUMN IF EXISTS ads_enabled;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
