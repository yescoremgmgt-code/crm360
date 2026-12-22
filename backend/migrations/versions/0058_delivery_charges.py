"""v2.85: delivery charges on a sales order (50% OFF / 100% OFF / Client side) — needed before the bill.

Revision ID: 0058_delivery_charges
Revises: 0057_analytics_role
"""
from alembic import op

revision = "0058_delivery_charges"
down_revision = "0057_analytics_role"
branch_labels = None
depends_on = None

UPGRADE_SQL = "ALTER TABLE sales_orders ADD COLUMN IF NOT EXISTS delivery_charges VARCHAR(20);"


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE sales_orders DROP COLUMN IF EXISTS delivery_charges;")
