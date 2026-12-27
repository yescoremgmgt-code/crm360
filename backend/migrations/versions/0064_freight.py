"""v2.96: transport / courier charges at dispatch, split by the order's delivery charges, and settlement.

Revision ID: 0064_freight
Revises: 0063_repair_stuck_design
"""
from alembic import op

revision = "0064_freight"
down_revision = "0063_repair_stuck_design"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    ADD COLUMN IF NOT EXISTS freight_amount NUMERIC(12, 2),
    ADD COLUMN IF NOT EXISTS freight_paid_by VARCHAR(10),
    ADD COLUMN IF NOT EXISTS freight_entered_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS freight_entered_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS freight_settled_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS freight_settled_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS freight_settled_on DATE,
    ADD COLUMN IF NOT EXISTS freight_settle_mode VARCHAR(30),
    ADD COLUMN IF NOT EXISTS freight_settle_ref VARCHAR(120),
    ADD COLUMN IF NOT EXISTS freight_settle_note TEXT;
ALTER TABLE sales_orders DROP CONSTRAINT IF EXISTS ck_sales_orders_freight_paid_by;
ALTER TABLE sales_orders ADD CONSTRAINT ck_sales_orders_freight_paid_by
    CHECK (freight_paid_by IS NULL OR freight_paid_by IN ('client', 'us'));
CREATE INDEX IF NOT EXISTS ix_sales_orders_freight ON sales_orders (freight_entered_at) WHERE freight_amount IS NOT NULL;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE sales_orders DROP COLUMN IF EXISTS freight_amount, DROP COLUMN IF EXISTS freight_paid_by, "
        "DROP COLUMN IF EXISTS freight_entered_by_id, DROP COLUMN IF EXISTS freight_entered_at, "
        "DROP COLUMN IF EXISTS freight_settled_at, DROP COLUMN IF EXISTS freight_settled_by_id, "
        "DROP COLUMN IF EXISTS freight_settled_on, DROP COLUMN IF EXISTS freight_settle_mode, "
        "DROP COLUMN IF EXISTS freight_settle_ref, DROP COLUMN IF EXISTS freight_settle_note;")
