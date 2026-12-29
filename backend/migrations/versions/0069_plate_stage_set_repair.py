"""v2.104.2 (Boss, 29 Dec 2026): orders put at Plate with "Set stage" / "Move back" went straight to
"Ready to send plate" (status 'pending') without a final copy or Lallan Sir's approval. Those orders go back to
"Final copy needed" — only when the last move into Plate was a Set stage / Move back, the plate hasn't started,
and no final copy was approved after it.

Revision ID: 0069_plate_stage_set_repair
Revises: 0068_app_login_passes
"""
from alembic import op

revision = "0069_plate_stage_set_repair"
down_revision = "0068_app_login_passes"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
UPDATE sales_orders o
   SET stage_status = 'final_copy_needed',
       plate_designer_id = COALESCE(o.plate_designer_id, o.designer_id),
       plate_pair_id = NULL
 WHERE o.stage = 'plate'
   AND o.stage_status = 'pending'
   AND COALESCE(o.plate_status, 'pending') = 'pending'
   AND (SELECT e.action FROM order_events e
         WHERE e.order_id = o.id AND e.to_stage = 'plate' AND e.action <> 'order.plate_approved'
         ORDER BY e.id DESC LIMIT 1) IN ('order.stage_set', 'order.stage_moved_back')
   AND NOT EXISTS (SELECT 1 FROM order_events a
                    WHERE a.order_id = o.id AND a.action = 'order.plate_approved'
                      AND a.id > (SELECT max(e.id) FROM order_events e
                                   WHERE e.order_id = o.id AND e.action IN ('order.stage_set', 'order.stage_moved_back')));
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    pass
