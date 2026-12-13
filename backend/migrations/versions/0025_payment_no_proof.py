"""v2.27: payments recorded without a proof (temporary, switchable).

Revision ID: 0025_payment_no_proof
Revises: 0024_three_proofs
Create Date: 2026-11-27

The Boss, Satish and Lallan can record a payment with no proof so a stuck order can move on. Such a payment is
verified at once and marked no_proof with the reason. The Boss can switch the option off any time
(app_settings 'payments_without_proof'); past no-proof payments stay marked.
"""
from alembic import op

revision = "0025_payment_no_proof"
down_revision = "0024_three_proofs"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE order_payments ADD COLUMN no_proof BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE order_payments ADD COLUMN no_proof_reason VARCHAR(500);
ALTER TABLE order_payments ADD CONSTRAINT ck_order_payments_no_proof
    CHECK (NOT no_proof OR (file_id IS NULL AND length(btrim(coalesce(no_proof_reason, ''))) >= 3));
INSERT INTO app_settings (key, value) VALUES ('payments_without_proof', '{"enabled": true}')
    ON CONFLICT (key) DO NOTHING;
"""

DOWNGRADE_SQL = """
ALTER TABLE order_payments DROP CONSTRAINT IF EXISTS ck_order_payments_no_proof;
ALTER TABLE order_payments DROP COLUMN IF EXISTS no_proof_reason;
ALTER TABLE order_payments DROP COLUMN IF EXISTS no_proof;
DELETE FROM app_settings WHERE key = 'payments_without_proof';
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
