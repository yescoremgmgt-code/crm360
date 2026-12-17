"""v2.73: a salesperson's first modification of a submitted order needs no approval.

Revision ID: 0053_free_modify
Revises: 0052_desktop_devices
"""
from alembic import op

revision = "0053_free_modify"
down_revision = "0052_desktop_devices"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders ADD COLUMN IF NOT EXISTS sp_free_modify_used BOOLEAN NOT NULL DEFAULT FALSE;
-- orders the salesperson already modified (with an approval) count as having used the free change
UPDATE sales_orders SET sp_free_modify_used = TRUE
 WHERE id IN (SELECT order_id FROM order_events
               WHERE action = 'order.modified' AND details->>'by_salesperson' = 'true');
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE sales_orders DROP COLUMN IF EXISTS sp_free_modify_used;")
