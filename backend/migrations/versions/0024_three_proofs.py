"""v2.23: three design proofs before Lallan Sir's permission is needed.

Revision ID: 0024_three_proofs
Revises: 0023_chat_drive_shares
Create Date: 2026-11-26

Orders that were blocked after 2 customer rejections (with no unused permission) can carry on: the designer may
send a third version. Nothing else changes.
"""
from alembic import op

revision = "0024_three_proofs"
down_revision = "0023_chat_drive_shares"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
UPDATE sales_orders
   SET stage_status = 'revision_required'
 WHERE stage = 'designing' AND stage_status = 'blocked' AND design_rejections < 3;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    pass  # nothing to undo safely
