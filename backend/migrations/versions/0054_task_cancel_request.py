"""v2.75: an employee can ask the Boss to cancel a task.

Revision ID: 0054_task_cancel_request
Revises: 0053_free_modify
"""
from alembic import op

revision = "0054_task_cancel_request"
down_revision = "0053_free_modify"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE tasks
    ADD COLUMN IF NOT EXISTS cancel_requested_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cancel_requested_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS cancel_reason TEXT;
CREATE INDEX IF NOT EXISTS ix_tasks_cancel_requested ON tasks (cancel_requested_at) WHERE cancel_requested_at IS NOT NULL;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP INDEX IF EXISTS ix_tasks_cancel_requested;"
        "ALTER TABLE tasks DROP COLUMN IF EXISTS cancel_reason, DROP COLUMN IF EXISTS cancel_requested_by_id,"
        " DROP COLUMN IF EXISTS cancel_requested_at;")
