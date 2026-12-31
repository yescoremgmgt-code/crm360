"""v2.109.0: products that need no plate — "direct print" straight to the printer, and print groups.

- sales_orders.no_plate: the job is printed without a plate (No plates board; e-mail goes to the printer).
- sales_orders.print_group_id: jobs grouped as ONE print job (one final copy, one approval, one e-mail);
  every member points at the group's first order (that order points at itself).

Revision ID: 0073_direct_print
Revises: 0072_order_parts
"""
from alembic import op

revision = "0073_direct_print"
down_revision = "0072_order_parts"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders ADD COLUMN no_plate BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE sales_orders ADD COLUMN print_group_id BIGINT REFERENCES sales_orders(id) ON DELETE SET NULL;
CREATE INDEX ix_sales_orders_print_group ON sales_orders (print_group_id) WHERE print_group_id IS NOT NULL;
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS ix_sales_orders_print_group;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS print_group_id;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS no_plate;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
