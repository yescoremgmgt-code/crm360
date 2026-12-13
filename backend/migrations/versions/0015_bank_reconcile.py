"""v2.10: bank reconciliation — statements, their credit lines, and the bank result on each payment.

Revision ID: 0015_bank_reconcile
Revises: 0014_order_payments
Create Date: 2026-11-19

- bank_statements: each uploaded statement (account, period, who uploaded it).
- bank_lines: the CREDIT lines read from statements; the same line in a later upload is not stored twice.
  One bank line can be matched to one payment only.
- order_payments.bank_*: matched / not_found / no_reference, with the matched line. These columns can change
  at any time (re-matching), so the payment guard is rewritten to allow them while keeping everything else fixed.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0015_bank_reconcile"
down_revision = "0014_order_payments"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE bank_statements (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_no VARCHAR(40) NOT NULL,
    bank VARCHAR(80),
    period_from DATE,
    period_to DATE,
    filename VARCHAR(255) NOT NULL,
    stored_filename VARCHAR(80) NOT NULL,
    sha256 CHAR(64) NOT NULL,
    lines_read INTEGER NOT NULL DEFAULT 0,
    lines_new INTEGER NOT NULL DEFAULT 0,
    credits_total NUMERIC(16, 2) NOT NULL DEFAULT 0,
    matched INTEGER NOT NULL DEFAULT 0,
    flagged INTEGER NOT NULL DEFAULT 0,
    uploaded_by_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    uploaded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_bank_statements_account ON bank_statements (account_no, period_to);

CREATE TABLE bank_lines (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    statement_id BIGINT NOT NULL REFERENCES bank_statements(id) ON DELETE CASCADE,
    account_no VARCHAR(40) NOT NULL,
    txn_date DATE NOT NULL,
    value_date DATE,
    narration TEXT NOT NULL,
    ref_no VARCHAR(80),
    refs TEXT NOT NULL DEFAULT '',
    amount NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    balance NUMERIC(16, 2),
    kind VARCHAR(10) NOT NULL DEFAULT 'other',
    payment_id BIGINT UNIQUE REFERENCES order_payments(id) ON DELETE SET NULL,
    matched_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX uq_bank_lines_same ON bank_lines (account_no, txn_date, coalesce(ref_no, ''), amount, coalesce(balance, 0));
CREATE INDEX ix_bank_lines_open ON bank_lines (txn_date) WHERE payment_id IS NULL;

ALTER TABLE order_payments
    ADD COLUMN bank_status VARCHAR(14) CHECK (bank_status IN ('matched', 'not_found', 'no_reference')),
    ADD COLUMN bank_line_id BIGINT REFERENCES bank_lines(id) ON DELETE SET NULL,
    ADD COLUMN bank_checked_at TIMESTAMPTZ,
    ADD COLUMN bank_flag_notified_at TIMESTAMPTZ;

CREATE OR REPLACE FUNCTION order_payments_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Payment proofs cannot be deleted';
    END IF;
    IF NEW.order_id <> OLD.order_id OR NEW.checkpoint <> OLD.checkpoint OR NEW.amount <> OLD.amount
       OR NEW.mode <> OLD.mode OR NEW.paid_on <> OLD.paid_on
       OR NEW.reference IS DISTINCT FROM OLD.reference OR NEW.note IS DISTINCT FROM OLD.note
       OR NEW.file_id IS DISTINCT FROM OLD.file_id OR NEW.added_by_id IS DISTINCT FROM OLD.added_by_id
       OR NEW.added_at <> OLD.added_at THEN
        RAISE EXCEPTION 'Only the check of a payment can be recorded';
    END IF;
    IF OLD.status <> 'pending' AND (NEW.status <> OLD.status OR NEW.verified_by_id IS DISTINCT FROM OLD.verified_by_id
       OR NEW.verified_at IS DISTINCT FROM OLD.verified_at OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason) THEN
        RAISE EXCEPTION 'A checked payment cannot be changed';
    END IF;
    RETURN NEW;
END $$;
"""

DOWNGRADE_SQL = """
ALTER TABLE order_payments DROP COLUMN IF EXISTS bank_flag_notified_at, DROP COLUMN IF EXISTS bank_checked_at,
    DROP COLUMN IF EXISTS bank_line_id, DROP COLUMN IF EXISTS bank_status;
DROP TABLE IF EXISTS bank_lines;
DROP TABLE IF EXISTS bank_statements;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
