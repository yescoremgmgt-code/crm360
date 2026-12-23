"""v2.88: invoices.bill_type — Printing or Digital Marketing (Boss, 23 Dec 2026).
Bills from an order take the order's type; direct bills: YCE Network = Digital Marketing, others = Printing.

Revision ID: 0061_bill_type
Revises: 0060_plain_bill_numbers
"""
from alembic import op

revision = "0061_bill_type"
down_revision = "0060_plain_bill_numbers"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS bill_type VARCHAR(10) NOT NULL DEFAULT 'printing';
ALTER TABLE invoices DROP CONSTRAINT IF EXISTS ck_invoices_bill_type;
ALTER TABLE invoices ADD CONSTRAINT ck_invoices_bill_type CHECK (bill_type IN ('printing', 'digital'));

ALTER TABLE invoices DISABLE TRIGGER trg_invoices_guard;
UPDATE invoices i SET bill_type = 'digital'
  FROM sales_orders o
 WHERE i.order_id = o.id AND o.order_type = 'digital';
UPDATE invoices SET bill_type = 'digital' WHERE order_id IS NULL AND business = 'yce_network';
ALTER TABLE invoices ENABLE TRIGGER trg_invoices_guard;

CREATE INDEX IF NOT EXISTS ix_invoices_bill_type ON invoices (bill_type);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE invoices DROP COLUMN IF EXISTS bill_type;")
