"""v2.86: invoices.replaces_id — a bill moved to another business (old one cancelled, new one made).

Revision ID: 0059_bill_replaces
Revises: 0058_delivery_charges
"""
from alembic import op

revision = "0059_bill_replaces"
down_revision = "0058_delivery_charges"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS replaces_id BIGINT REFERENCES invoices(id) ON DELETE RESTRICT;
CREATE INDEX IF NOT EXISTS ix_invoices_replaces ON invoices (replaces_id) WHERE replaces_id IS NOT NULL;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE invoices DROP COLUMN IF EXISTS replaces_id;")
