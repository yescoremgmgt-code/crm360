"""v2.115.0: cash / manual payments without a screenshot (count only after they are verified), and linking a client's
orders so their payments are checked together.

Revision ID: 0077_manual_pay_links
Revises: 0076_graphics_count
"""
from alembic import op

revision = "0077_manual_pay_links"
down_revision = "0076_graphics_count"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE order_payments ADD COLUMN manual BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE sales_orders ADD COLUMN pay_link_id BIGINT REFERENCES sales_orders(id) ON DELETE SET NULL;
CREATE INDEX ix_sales_orders_pay_link ON sales_orders (pay_link_id) WHERE pay_link_id IS NOT NULL;
"""

DOWNGRADE_SQL = """
DROP INDEX IF EXISTS ix_sales_orders_pay_link;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS pay_link_id;
ALTER TABLE order_payments DROP COLUMN IF EXISTS manual;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
