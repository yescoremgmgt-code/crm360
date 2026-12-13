"""v2.34: several payments per stage — no more "Extra payment".

Revision ID: 0032_payment_parts
Revises: 0031_paper_stock
Create Date: 2026-11-30

A customer can pay the advance, the 50% (2nd) payment and the final payment in several parts. Every payment now counts
under the stage the order was in when it was added. Existing "extra" payments are moved to that stage, worked out from
the order's stage history at the moment the payment was added (or, if the history has no answer, the order's stage now).
The payment guard trigger is switched off only for this one correction.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0032_payment_parts"
down_revision = "0031_paper_stock"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE order_payments DISABLE TRIGGER order_payments_guard;

UPDATE order_payments p
   SET checkpoint = CASE
       WHEN x.stage IN ('sales', 'management') THEN 'advance'
       WHEN x.stage IN ('design', 'designing', 'sales_review', 'plate', 'production') THEN 'second'
       ELSE 'final' END
  FROM (
       SELECT q.id, COALESCE(
                (SELECT t.stage FROM order_stage_times t
                  WHERE t.order_id = q.order_id AND t.entered_at <= q.added_at
                  ORDER BY t.entered_at DESC LIMIT 1),
                o.stage) AS stage
         FROM order_payments q JOIN sales_orders o ON o.id = q.order_id
        WHERE q.checkpoint = 'extra'
  ) x
 WHERE p.id = x.id;

ALTER TABLE order_payments ENABLE TRIGGER order_payments_guard;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    pass  # the old "extra" label isn't restored
