"""v2.55: GST on estimates (Boss, 9 Dec 2026).

- estimates.tax_mode: inclusive / exclusive (NULL = an older estimate without GST, shown as before)
- estimates.gstin: the client's GSTIN (optional)
- estimates.taxable_total / gst_total: after the discount (the discount comes off before GST)
- estimate_items: GST rate per product (0 / 5 / 18) and its breakup, like sales order products
"""
from alembic import op

revision = "0047_estimate_gst"
down_revision = "0046_dm_orders"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE estimates
    ADD COLUMN tax_mode VARCHAR(10),
    ADD COLUMN gstin VARCHAR(15),
    ADD COLUMN taxable_total NUMERIC(14, 2),
    ADD COLUMN gst_total NUMERIC(14, 2),
    ADD CONSTRAINT ck_estimates_tax_mode CHECK (tax_mode IS NULL OR tax_mode IN ('inclusive', 'exclusive'));
ALTER TABLE estimate_items
    ADD COLUMN gst_rate NUMERIC(4, 2) NOT NULL DEFAULT 18,
    ADD COLUMN taxable NUMERIC(14, 2),
    ADD COLUMN gst NUMERIC(14, 2),
    ADD COLUMN line_total NUMERIC(14, 2);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("""
ALTER TABLE estimate_items DROP COLUMN IF EXISTS line_total, DROP COLUMN IF EXISTS gst,
    DROP COLUMN IF EXISTS taxable, DROP COLUMN IF EXISTS gst_rate;
ALTER TABLE estimates DROP CONSTRAINT IF EXISTS ck_estimates_tax_mode, DROP COLUMN IF EXISTS gst_total,
    DROP COLUMN IF EXISTS taxable_total, DROP COLUMN IF EXISTS gstin, DROP COLUMN IF EXISTS tax_mode;
""")
