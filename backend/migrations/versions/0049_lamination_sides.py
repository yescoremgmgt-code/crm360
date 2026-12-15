"""v2.65: lamination Single side / Double side (Boss, 15 Dec 2026).

Laminated products (sales orders and estimates) now say whether one or both sides are laminated. Required when a
lamination type is chosen; empty for older products and products without lamination.
"""
from alembic import op

revision = "0049_lamination_sides"
down_revision = "0048_lead_funds"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders   ADD COLUMN IF NOT EXISTS lamination_sides VARCHAR(20);
ALTER TABLE order_items    ADD COLUMN IF NOT EXISTS lamination_sides VARCHAR(20);
ALTER TABLE estimate_items ADD COLUMN IF NOT EXISTS lamination_sides VARCHAR(20);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE sales_orders DROP COLUMN IF EXISTS lamination_sides;"
        "ALTER TABLE order_items DROP COLUMN IF EXISTS lamination_sides;"
        "ALTER TABLE estimate_items DROP COLUMN IF EXISTS lamination_sides;"
    )
