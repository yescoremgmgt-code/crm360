"""v2.9: payment proofs on sales orders (three checkpoints).

Revision ID: 0014_order_payments
Revises: 0013_old_orders
Create Date: 2026-11-19

- order_payments: one row per payment proof (advance / second / final / extra), with the proof file,
  amount, mode, date, reference. Status: pending -> verified or rejected (by the Boss or Accounts).
- A payment row is never deleted. Only its check (status, verified_by, verified_at, reject_reason) can be set,
  once, from pending. Everything else is fixed after it is added.
- Old orders imported with an advance get that advance as a verified payment 1 (no proof file).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0014_order_payments"
down_revision = "0013_old_orders"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE order_payments (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES sales_orders(id) ON DELETE CASCADE,
    checkpoint VARCHAR(10) NOT NULL CHECK (checkpoint IN ('advance', 'second', 'final', 'extra')),
    amount NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    mode VARCHAR(12) NOT NULL CHECK (mode IN ('upi', 'bank', 'cash', 'cheque', 'card', 'other')),
    paid_on DATE NOT NULL,
    reference VARCHAR(80),
    note TEXT,
    file_id BIGINT REFERENCES order_files(id) ON DELETE RESTRICT,
    status VARCHAR(10) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'verified', 'rejected')),
    added_by_id BIGINT REFERENCES users(id) ON DELETE RESTRICT,
    added_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    verified_by_id BIGINT REFERENCES users(id) ON DELETE RESTRICT,
    verified_at TIMESTAMPTZ,
    reject_reason TEXT,
    CONSTRAINT ck_order_payments_reject CHECK (status <> 'rejected' OR length(btrim(coalesce(reject_reason, ''))) >= 3),
    CONSTRAINT ck_order_payments_checked CHECK (status = 'pending' OR verified_at IS NOT NULL)
);
CREATE INDEX ix_order_payments_order ON order_payments (order_id);
CREATE INDEX ix_order_payments_pending ON order_payments (added_at) WHERE status = 'pending';

CREATE OR REPLACE FUNCTION order_payments_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Payment proofs cannot be deleted';
    END IF;
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'A checked payment cannot be changed';
    END IF;
    IF NEW.order_id <> OLD.order_id OR NEW.checkpoint <> OLD.checkpoint OR NEW.amount <> OLD.amount
       OR NEW.mode <> OLD.mode OR NEW.paid_on <> OLD.paid_on
       OR NEW.reference IS DISTINCT FROM OLD.reference OR NEW.note IS DISTINCT FROM OLD.note
       OR NEW.file_id IS DISTINCT FROM OLD.file_id OR NEW.added_by_id IS DISTINCT FROM OLD.added_by_id
       OR NEW.added_at <> OLD.added_at THEN
        RAISE EXCEPTION 'Only the check of a payment can be recorded';
    END IF;
    RETURN NEW;
END $$;
CREATE TRIGGER order_payments_guard BEFORE UPDATE OR DELETE ON order_payments
    FOR EACH ROW EXECUTE FUNCTION order_payments_guard();

INSERT INTO order_payments (order_id, checkpoint, amount, mode, paid_on, note, status, verified_at, added_at)
SELECT id, 'advance', advance, 'other', coalesce(old_order_date, created_at::date),
       'Advance from the old sale order ' || coalesce(old_order_no, ''), 'verified', now(), now()
FROM sales_orders WHERE is_old AND advance > 0;
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS order_payments;
DROP FUNCTION IF EXISTS order_payments_guard();
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
