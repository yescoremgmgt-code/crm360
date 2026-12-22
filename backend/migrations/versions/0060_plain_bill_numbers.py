"""v2.87 (Boss, 22 Dec 2026): plain bill numbers, each business its own series starting at 3861,
running on across financial years. Every existing bill is renumbered once, oldest bill date first
(same date: the one made first); the old number is kept in invoices.old_invoice_no.

Revision ID: 0060_plain_bill_numbers
Revises: 0059_bill_replaces
"""
from alembic import op

revision = "0060_plain_bill_numbers"
down_revision = "0059_bill_replaces"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE invoices ADD COLUMN IF NOT EXISTS old_invoice_no VARCHAR(30);

ALTER TABLE invoices DROP CONSTRAINT IF EXISTS invoices_invoice_no_key;
ALTER TABLE invoices DROP CONSTRAINT IF EXISTS uq_invoices_seq;

ALTER TABLE invoices DISABLE TRIGGER trg_invoices_guard;

UPDATE invoices SET seq = -seq;

WITH r AS (
    SELECT id, 3860 + row_number() OVER (PARTITION BY business ORDER BY invoice_date, created_at, id) AS n
      FROM invoices
)
UPDATE invoices i
   SET old_invoice_no = coalesce(i.old_invoice_no, i.invoice_no),
       seq = r.n,
       invoice_no = r.n::text
  FROM r
 WHERE r.id = i.id;

ALTER TABLE invoices ENABLE TRIGGER trg_invoices_guard;

ALTER TABLE invoices ADD CONSTRAINT uq_invoices_business_no UNIQUE (business, invoice_no);
ALTER TABLE invoices ADD CONSTRAINT uq_invoices_business_seq UNIQUE (business, seq);

INSERT INTO invoice_counters (business, fy, last_no)
SELECT bp.business, 'all', coalesce((SELECT max(seq) FROM invoices i WHERE i.business = bp.business), 3860)
  FROM billing_profiles bp
ON CONFLICT (business, fy) DO UPDATE SET last_no = EXCLUDED.last_no;

CREATE INDEX IF NOT EXISTS ix_invoices_old_no ON invoices (old_invoice_no) WHERE old_invoice_no IS NOT NULL;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    # Restore from the database backup taken by update.sh before this ran (numbers can't be rebuilt reliably).
    pass
