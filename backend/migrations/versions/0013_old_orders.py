"""v2.8: old (backlog) sales orders and order amounts.

Revision ID: 0013_old_orders
Revises: 0012_bills_boards
Create Date: 2026-11-18

- sales_orders.is_old: entered from older records (PDF import or the "old order" tick). Old orders follow the
  normal stages but get no 30-minute call timer, no delay alerts and are left out of performance reports.
- old_order_no / old_order_date: the number and date on the original sale order (an old number is imported once).
- rate / amount_total / advance: order amounts (all orders). Balance = total - advance.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0013_old_orders"
down_revision = "0012_bills_boards"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    ADD COLUMN is_old BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN old_order_no VARCHAR(30),
    ADD COLUMN old_order_date DATE,
    ADD COLUMN rate NUMERIC(12, 2),
    ADD COLUMN amount_total NUMERIC(14, 2),
    ADD COLUMN advance NUMERIC(14, 2),
    ADD CONSTRAINT ck_sales_orders_amounts CHECK (
        (rate IS NULL OR rate >= 0) AND (amount_total IS NULL OR amount_total >= 0)
        AND (advance IS NULL OR (advance >= 0 AND (amount_total IS NULL OR advance <= amount_total)))
    );
CREATE UNIQUE INDEX uq_sales_orders_old_no ON sales_orders (old_order_no) WHERE old_order_no IS NOT NULL;
CREATE INDEX ix_sales_orders_is_old ON sales_orders (is_old) WHERE is_old;
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS ix_sales_orders_is_old;
DROP INDEX IF EXISTS uq_sales_orders_old_no;
ALTER TABLE sales_orders DROP CONSTRAINT IF EXISTS ck_sales_orders_amounts,
    DROP COLUMN IF EXISTS advance, DROP COLUMN IF EXISTS amount_total, DROP COLUMN IF EXISTS rate,
    DROP COLUMN IF EXISTS old_order_date, DROP COLUMN IF EXISTS old_order_no, DROP COLUMN IF EXISTS is_old;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
