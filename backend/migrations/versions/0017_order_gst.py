"""v2.14: GST on sales orders; corrections to payment entries.

Revision ID: 0017_order_gst
Revises: 0016_items_estimates
Create Date: 2026-11-21

- sales_orders.tax_mode: 'inclusive' (prices already include GST) or 'exclusive' (GST added on top).
  New orders must choose before submitting; existing orders become 'inclusive' so their amounts don't change.
  sales_orders.taxable_total / gst_total: the breakup of the order amount.
- order_items.gst_rate (5 or 18, default 18) and the item's taxable / gst / line_total. Existing products are
  treated as 18% inclusive: the amount stays, the breakup is worked out.
- order_payments: a payment can now be edited while it is unchecked (pending, not matched to the bank). A checked
  payment can be changed only by a correction from the Boss / Accounts — the service sets
  ct360.payment_correction for that transaction. Deleting is still blocked.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0017_order_gst"
down_revision = "0016_items_estimates"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    ADD COLUMN tax_mode      VARCHAR(10) CHECK (tax_mode IS NULL OR tax_mode IN ('inclusive', 'exclusive')),
    ADD COLUMN taxable_total NUMERIC(14,2),
    ADD COLUMN gst_total     NUMERIC(14,2);

ALTER TABLE order_items
    ADD COLUMN gst_rate   NUMERIC(4,2) NOT NULL DEFAULT 18 CHECK (gst_rate IN (5, 18)),
    ADD COLUMN taxable    NUMERIC(14,2),
    ADD COLUMN gst        NUMERIC(14,2),
    ADD COLUMN line_total NUMERIC(14,2);

UPDATE sales_orders SET tax_mode = 'inclusive';

-- Existing products: amount is the price including 18 GST; work out the breakup.
UPDATE order_items
   SET taxable = round(amount * 100 / 118, 2)
 WHERE amount IS NOT NULL;
UPDATE order_items
   SET gst = round(taxable * 18 / 100, 2)
 WHERE taxable IS NOT NULL;
UPDATE order_items
   SET line_total = taxable + gst
 WHERE taxable IS NOT NULL;

UPDATE sales_orders o
   SET taxable_total = s.taxable, gst_total = s.gst
  FROM (SELECT order_id, sum(taxable) AS taxable, sum(gst) AS gst, count(*) AS n, count(taxable) AS priced
          FROM order_items GROUP BY order_id) s
 WHERE s.order_id = o.id AND s.n = s.priced;

CREATE OR REPLACE FUNCTION order_payments_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    details_changed BOOLEAN;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Payment proofs cannot be deleted';
    END IF;
    IF NEW.order_id <> OLD.order_id OR NEW.checkpoint <> OLD.checkpoint
       OR NEW.added_by_id IS DISTINCT FROM OLD.added_by_id OR NEW.added_at <> OLD.added_at THEN
        RAISE EXCEPTION 'The order, checkpoint and who added a payment cannot be changed';
    END IF;
    details_changed := NEW.amount <> OLD.amount OR NEW.mode <> OLD.mode OR NEW.paid_on <> OLD.paid_on
       OR NEW.reference IS DISTINCT FROM OLD.reference OR NEW.note IS DISTINCT FROM OLD.note
       OR NEW.file_id IS DISTINCT FROM OLD.file_id;
    IF details_changed AND NOT (OLD.status = 'pending' AND OLD.bank_line_id IS NULL)
       AND coalesce(current_setting('ct360.payment_correction', true), '') <> 'on' THEN
        RAISE EXCEPTION 'A checked payment can only be changed by a correction from the Boss or Accounts';
    END IF;
    IF OLD.status <> 'pending' AND (NEW.status <> OLD.status OR NEW.verified_by_id IS DISTINCT FROM OLD.verified_by_id
       OR NEW.verified_at IS DISTINCT FROM OLD.verified_at OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason)
       AND coalesce(current_setting('ct360.payment_correction', true), '') <> 'on' THEN
        RAISE EXCEPTION 'A checked payment cannot be changed';
    END IF;
    RETURN NEW;
END $$;
"""

DOWNGRADE_SQL = """
ALTER TABLE order_items DROP COLUMN IF EXISTS line_total, DROP COLUMN IF EXISTS gst, DROP COLUMN IF EXISTS taxable,
    DROP COLUMN IF EXISTS gst_rate;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS gst_total, DROP COLUMN IF EXISTS taxable_total,
    DROP COLUMN IF EXISTS tax_mode;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
