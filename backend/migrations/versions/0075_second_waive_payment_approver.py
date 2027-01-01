"""v2.113.0: the Boss / Lallan Sir allow a job to go to the plate vendor / printer without a 2nd payment proof
(client paid 50% at once), and "Approved by" on every payment.

Revision ID: 0075_second_waive_approver
Revises: 0074_plate_counts
"""
from alembic import op

revision = "0075_second_waive_approver"
down_revision = "0074_plate_counts"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders ADD COLUMN second_waived_at TIMESTAMPTZ;
ALTER TABLE sales_orders ADD COLUMN second_waived_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE sales_orders ADD COLUMN second_waived_reason VARCHAR(500);
ALTER TABLE order_payments ADD COLUMN approved_by VARCHAR(40);
"""

DOWNGRADE_SQL = """
ALTER TABLE order_payments DROP COLUMN IF EXISTS approved_by;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS second_waived_reason;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS second_waived_by_id;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS second_waived_at;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
