"""v2.35: the UTR / reference number read from the payment proof.

Revision ID: 0034_proof_reading
Revises: 0033_payment_delete
Create Date: 2026-12-01

- proof_read_status: found / none / failed — what the AI made of the screenshot when it was added.
- proof_read_ref: the number the AI read (kept even if the salesperson corrected it, so Accounts can compare).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0034_proof_reading"
down_revision = "0033_payment_delete"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE order_payments ADD COLUMN proof_read_status VARCHAR(8);
ALTER TABLE order_payments ADD COLUMN proof_read_ref VARCHAR(80);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE order_payments DROP COLUMN IF EXISTS proof_read_ref; "
        "ALTER TABLE order_payments DROP COLUMN IF EXISTS proof_read_status;")
