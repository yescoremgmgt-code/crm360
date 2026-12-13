"""File cover options: left/right pocket, clip, spine, left/right attach pocket (replaces pocket + clip).

Revision ID: 0005_file_cover_options
Revises: 0004_sales_orders
Create Date: 2026-11-14

Existing orders: "Clip" stays Clip; the old single "Pocket" tick becomes "Left pocket"
(the old form did not say which side) — check those orders. No percent sign in this SQL.
"""
from alembic import op

revision = "0005_file_cover_options"
down_revision = "0004_sales_orders"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders ADD COLUMN file_options TEXT[] NOT NULL DEFAULT '{}';
UPDATE sales_orders SET file_options =
    (CASE WHEN pocket_required THEN ARRAY['left_pocket'] ELSE ARRAY[]::text[] END)
 || (CASE WHEN clip_required THEN ARRAY['clip'] ELSE ARRAY[]::text[] END);
ALTER TABLE sales_orders DROP COLUMN pocket_required;
ALTER TABLE sales_orders DROP COLUMN clip_required;
ALTER TABLE sales_orders ADD CONSTRAINT ck_sales_orders_file_options CHECK (
    file_options <@ ARRAY['left_pocket', 'right_pocket', 'clip', 'spine', 'left_attach_pocket', 'right_attach_pocket']::text[]
);
"""

DOWNGRADE_SQL = """
ALTER TABLE sales_orders DROP CONSTRAINT IF EXISTS ck_sales_orders_file_options;
ALTER TABLE sales_orders ADD COLUMN pocket_required BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE sales_orders ADD COLUMN clip_required BOOLEAN NOT NULL DEFAULT FALSE;
UPDATE sales_orders SET
    pocket_required = file_options && ARRAY['left_pocket', 'right_pocket', 'left_attach_pocket', 'right_attach_pocket']::text[],
    clip_required = 'clip' = ANY(file_options);
ALTER TABLE sales_orders DROP COLUMN file_options;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
