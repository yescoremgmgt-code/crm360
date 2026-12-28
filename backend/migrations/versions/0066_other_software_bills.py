"""v2.98 (Boss, 28 Dec 2026): bills made in other software, recorded in the CRM with their own number.

invoices.source = 'crm' (made here) or 'other'; invoices.original_file_id = the original PDF (kept as an order file).
Such a bill's seq is negative, so it never takes a number from the 3861 series.
"""
from alembic import op

revision = "0066_other_software_bills"
down_revision = "0065_plate_designers"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS source VARCHAR(10) NOT NULL DEFAULT 'crm';
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS original_file_id BIGINT;
"""

DOWNGRADE_SQL = """
ALTER TABLE invoices DROP COLUMN IF EXISTS original_file_id;
ALTER TABLE invoices DROP COLUMN IF EXISTS source;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
