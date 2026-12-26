"""v2.93: one-time repair — orders stuck in Designing although every product's design is approved
(e.g. SO-0183: the not-yet-approved product was deleted from the order). They move to Sales review.

Revision ID: 0063_repair_stuck_design
Revises: 0062_bill_delivery_charges
"""
from alembic import op

revision = "0063_repair_stuck_design"
down_revision = "0062_bill_delivery_charges"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
WITH stuck AS (
    SELECT o.id, o.stage_status
      FROM sales_orders o
     WHERE o.stage = 'designing'
       AND EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id)
       AND NOT EXISTS (
           SELECT 1 FROM order_items i
             LEFT JOIN order_item_designs d ON d.item_id = i.id
            WHERE i.order_id = o.id AND (d.status IS NULL OR d.status <> 'approved'))
), ev AS (
    INSERT INTO order_events (order_id, actor_id, action, from_stage, from_status, to_stage, to_status, remarks, details)
    SELECT id, NULL, 'order.customer_approved', 'designing', stage_status, 'sales_review', 'pending_review',
           'Every product already had an approved design; moved to Sales review by the v2.93 repair.',
           '{"automatic": true}'::jsonb
      FROM stuck
    RETURNING order_id
)
UPDATE sales_orders
   SET stage = 'sales_review', stage_status = 'pending_review',
       design_approved_at = coalesce(design_approved_at, now()), stage_entered_at = now(),
       inactive_at = NULL, inactive_by_id = NULL, inactive_reason = NULL
 WHERE id IN (SELECT order_id FROM ev);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    pass
