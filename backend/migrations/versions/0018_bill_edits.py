"""v2.16: bills are independent records that can be edited, with history.

Revision ID: 0018_bill_edits
Revises: 0017_order_gst
Create Date: 2026-11-22

- invoices.version / edited_at / edited_by_id: an issued bill can now be edited. The number, business, year,
  order link and who made it never change. Each edit stores the previous version in invoice_versions.
- bill_edit_requests: after the order is dispatched, Satish / Lallan Sir ask the Boss for permission to edit a
  bill; each approval allows one edit.
- The database still refuses changes to a bill (and its lines) unless the CRM's edit path marks the
  transaction with ct360.bill_edit — so a bill can't be changed by accident or from outside.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0018_bill_edits"
down_revision = "0017_order_gst"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE invoices
    ADD COLUMN version      INTEGER NOT NULL DEFAULT 1,
    ADD COLUMN edited_at    TIMESTAMPTZ,
    ADD COLUMN edited_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL;

CREATE TABLE invoice_versions (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id   BIGINT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    version      INTEGER NOT NULL,
    snapshot     JSONB NOT NULL,
    replaced_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    replaced_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    reason       TEXT NOT NULL,
    UNIQUE (invoice_id, version)
);
CREATE TRIGGER trg_invoice_versions_frozen BEFORE UPDATE OR DELETE ON invoice_versions
    FOR EACH ROW EXECUTE FUNCTION forbid_modification();

CREATE TABLE bill_edit_requests (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    invoice_id      BIGINT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    requested_by_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reason          TEXT NOT NULL,
    status          VARCHAR(10) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending', 'approved', 'refused', 'used')),
    decided_by_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    decided_at      TIMESTAMPTZ,
    decision_note   TEXT,
    used_at         TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_bill_edit_requests_open ON bill_edit_requests (invoice_id, status);

CREATE OR REPLACE FUNCTION invoices_guard() RETURNS trigger AS $$
DECLARE
    editing BOOLEAN := coalesce(current_setting('ct360.bill_edit', true), '') = 'on';
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Bills cannot be deleted; cancel them instead';
    END IF;
    IF OLD.status = 'cancelled' THEN
        RAISE EXCEPTION 'A cancelled bill cannot be changed';
    END IF;
    IF (NEW.invoice_no, NEW.business, NEW.fy, NEW.seq, NEW.order_id, NEW.created_by_id, NEW.created_at)
       IS DISTINCT FROM (OLD.invoice_no, OLD.business, OLD.fy, OLD.seq, OLD.order_id, OLD.created_by_id, OLD.created_at) THEN
        RAISE EXCEPTION 'A bill''s number, business, order and maker cannot be changed';
    END IF;
    IF NOT editing AND
       (NEW.invoice_date, NEW.seller, NEW.customer_name, NEW.customer_company, NEW.customer_address, NEW.customer_gstin,
        NEW.customer_phone, NEW.customer_state, NEW.customer_state_code, NEW.ship_to, NEW.supply_type, NEW.taxable_total,
        NEW.cgst_total, NEW.sgst_total, NEW.igst_total, NEW.round_off, NEW.grand_total, NEW.amount_in_words, NEW.notes,
        NEW.version)
       IS DISTINCT FROM
       (OLD.invoice_date, OLD.seller, OLD.customer_name, OLD.customer_company, OLD.customer_address, OLD.customer_gstin,
        OLD.customer_phone, OLD.customer_state, OLD.customer_state_code, OLD.ship_to, OLD.supply_type, OLD.taxable_total,
        OLD.cgst_total, OLD.sgst_total, OLD.igst_total, OLD.round_off, OLD.grand_total, OLD.amount_in_words, OLD.notes,
        OLD.version)
    THEN
        RAISE EXCEPTION 'A bill can only be changed with Edit bill in the CRM';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION invoice_items_guard() RETURNS trigger AS $$
BEGIN
    IF coalesce(current_setting('ct360.bill_edit', true), '') <> 'on' THEN
        RAISE EXCEPTION 'Bill lines can only be changed with Edit bill in the CRM';
    END IF;
    RETURN CASE WHEN TG_OP = 'DELETE' THEN OLD ELSE NEW END;
END;
$$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_invoice_items_frozen ON invoice_items;
CREATE TRIGGER trg_invoice_items_frozen BEFORE UPDATE OR DELETE ON invoice_items
    FOR EACH ROW EXECUTE FUNCTION invoice_items_guard();
"""

DOWNGRADE_SQL = """
DROP TRIGGER IF EXISTS trg_invoice_items_frozen ON invoice_items;
CREATE TRIGGER trg_invoice_items_frozen BEFORE UPDATE OR DELETE ON invoice_items
    FOR EACH ROW EXECUTE FUNCTION forbid_modification();
DROP FUNCTION IF EXISTS invoice_items_guard();
DROP TABLE IF EXISTS bill_edit_requests;
DROP TABLE IF EXISTS invoice_versions;
ALTER TABLE invoices DROP COLUMN IF EXISTS edited_by_id, DROP COLUMN IF EXISTS edited_at, DROP COLUMN IF EXISTS version;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
