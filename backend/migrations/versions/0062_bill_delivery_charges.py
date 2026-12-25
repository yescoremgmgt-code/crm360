"""v2.91: invoices.delivery_charges — printed on printing bills (Boss, 25 Dec 2026).
Existing printing bills take their order's delivery charges.

Revision ID: 0062_bill_delivery_charges
Revises: 0061_bill_type
"""
from alembic import op

revision = "0062_bill_delivery_charges"
down_revision = "0061_bill_type"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS delivery_charges VARCHAR(20);

ALTER TABLE invoices DISABLE TRIGGER trg_invoices_guard;
UPDATE invoices i SET delivery_charges = o.delivery_charges
  FROM sales_orders o
 WHERE i.order_id = o.id AND i.bill_type = 'printing' AND o.delivery_charges IS NOT NULL
   AND i.delivery_charges IS NULL;
ALTER TABLE invoices ENABLE TRIGGER trg_invoices_guard;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE invoices DROP COLUMN IF EXISTS delivery_charges;")
