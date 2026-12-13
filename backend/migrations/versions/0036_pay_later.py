"""v2.37: credit orders — payment later (agreed with the Boss, 1 Dec 2026).

Revision ID: 0036_pay_later
Revises: 0035_proof_files
Create Date: 2026-12-01

The Boss, Satish Sir and Lallan Sir can mark an order "Payment later (credit)". It then goes through submit,
management, designer assignment, plate and dispatch without any payment check. Payments can be added at any time,
even after delivery. Until fully paid it shows in Sales Orders as "Payment due".
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0036_pay_later"
down_revision = "0035_proof_files"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders ADD COLUMN pay_later BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE sales_orders ADD COLUMN pay_later_reason VARCHAR(500);
ALTER TABLE sales_orders ADD COLUMN pay_later_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE sales_orders ADD COLUMN pay_later_at TIMESTAMPTZ;
CREATE INDEX ix_sales_orders_pay_later ON sales_orders (pay_later) WHERE pay_later;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE sales_orders DROP COLUMN IF EXISTS pay_later_at; "
        "ALTER TABLE sales_orders DROP COLUMN IF EXISTS pay_later_by_id; "
        "ALTER TABLE sales_orders DROP COLUMN IF EXISTS pay_later_reason; "
        "ALTER TABLE sales_orders DROP COLUMN IF EXISTS pay_later;")
