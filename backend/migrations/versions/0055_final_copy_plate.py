"""v2.76: final copy before the plate; "Ready to send plate".

Orders waiting for Lallan Sir's plate approval now need the designer's final copy first; orders he already
approved (plate not started yet) go into "Ready to send plate".

Revision ID: 0055_final_copy_plate
Revises: 0054_task_cancel_request
"""
from alembic import op

revision = "0055_final_copy_plate"
down_revision = "0054_task_cancel_request"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
UPDATE sales_orders SET stage_status = 'final_copy_needed'
 WHERE stage = 'plate' AND stage_status = 'awaiting_approval';
UPDATE sales_orders SET stage_status = 'ready_to_send'
 WHERE stage = 'plate' AND stage_status = 'pending' AND plate_status IS NULL;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "UPDATE sales_orders SET stage_status = 'awaiting_approval' WHERE stage = 'plate' "
        "AND stage_status IN ('final_copy_needed', 'final_copy_review');"
        "UPDATE sales_orders SET stage_status = 'pending' WHERE stage = 'plate' AND stage_status = 'ready_to_send';")
