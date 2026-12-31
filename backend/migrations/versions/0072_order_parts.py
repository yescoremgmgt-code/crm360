"""v2.108.0: product-wise work — an order's approved products can go on ahead as a PART (SO-0341-1, -2 …).

- sales_orders.parent_id / part_no: a part belongs to its main order; the order code gets "-<part_no>".
- order_items.part_order_id: on the main order, the product that went on in that part;
  order_items.source_item_id: on the part, the main order's product it was copied from.

Revision ID: 0072_order_parts
Revises: 0071_ad_set_whatsapp
"""
from alembic import op

revision = "0072_order_parts"
down_revision = "0071_ad_set_whatsapp"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders ADD COLUMN parent_id BIGINT REFERENCES sales_orders(id) ON DELETE RESTRICT;
ALTER TABLE sales_orders ADD COLUMN part_no SMALLINT;
ALTER TABLE sales_orders ADD CONSTRAINT ck_sales_orders_part CHECK ((parent_id IS NULL) = (part_no IS NULL));
CREATE INDEX ix_sales_orders_parent ON sales_orders (parent_id) WHERE parent_id IS NOT NULL;

DROP INDEX IF EXISTS uq_sales_orders_code;
ALTER TABLE sales_orders DROP COLUMN order_code;
ALTER TABLE sales_orders ADD COLUMN order_code VARCHAR(20) GENERATED ALWAYS AS (
    'SO-' || CASE WHEN order_number < 10000 THEN lpad(order_number::text, 4, '0') ELSE order_number::text END
    || CASE WHEN part_no IS NULL THEN '' ELSE '-' || part_no::text END
) STORED;
CREATE UNIQUE INDEX uq_sales_orders_code ON sales_orders (order_code);
CREATE UNIQUE INDEX uq_sales_orders_part ON sales_orders (parent_id, part_no) WHERE parent_id IS NOT NULL;

ALTER TABLE order_items ADD COLUMN part_order_id BIGINT REFERENCES sales_orders(id) ON DELETE SET NULL;
ALTER TABLE order_items ADD COLUMN source_item_id BIGINT REFERENCES order_items(id) ON DELETE SET NULL;
CREATE INDEX ix_order_items_part ON order_items (part_order_id) WHERE part_order_id IS NOT NULL;
"""

DOWNGRADE_SQL = """
ALTER TABLE order_items DROP COLUMN IF EXISTS source_item_id;
ALTER TABLE order_items DROP COLUMN IF EXISTS part_order_id;
DROP INDEX IF EXISTS uq_sales_orders_part;
DROP INDEX IF EXISTS uq_sales_orders_code;
ALTER TABLE sales_orders DROP COLUMN order_code;
ALTER TABLE sales_orders ADD COLUMN order_code VARCHAR(20) GENERATED ALWAYS AS (
    'SO-' || CASE WHEN order_number < 10000 THEN lpad(order_number::text, 4, '0') ELSE order_number::text END
) STORED;
CREATE UNIQUE INDEX uq_sales_orders_code ON sales_orders (order_code);
ALTER TABLE sales_orders DROP CONSTRAINT IF EXISTS ck_sales_orders_part;
DROP INDEX IF EXISTS ix_sales_orders_parent;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS part_no;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS parent_id;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
