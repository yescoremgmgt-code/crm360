"""v2.17.1: 0% GST allowed on sales order products (with 5% and 18%).

Revision ID: 0020_gst_zero
Revises: 0019_drive_vault
Create Date: 2026-11-23
"""
from alembic import op

revision = "0020_gst_zero"
down_revision = "0019_drive_vault"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
DO $$
DECLARE c TEXT;
BEGIN
    FOR c IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'order_items'::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%gst_rate%'
    LOOP
        EXECUTE 'ALTER TABLE order_items DROP CONSTRAINT ' || quote_ident(c);
    END LOOP;
END $$;
ALTER TABLE order_items ADD CONSTRAINT ck_order_items_gst_rate CHECK (gst_rate IN (0, 5, 18));
"""

DOWNGRADE_SQL = """
ALTER TABLE order_items DROP CONSTRAINT IF EXISTS ck_order_items_gst_rate;
ALTER TABLE order_items ADD CONSTRAINT ck_order_items_gst_rate CHECK (gst_rate IN (5, 18));
"""


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE_SQL.replace("%", "%%"))


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
