"""Initial schema: all core CoreTeam 360 tables.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-07

The DDL lives in 0001_initial_schema.sql next to this file so it can be reviewed
and tested directly with psql. It is a frozen snapshot: never edit it once applied.
"""
from pathlib import Path

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

_SQL_FILE = Path(__file__).with_suffix(".sql")

_TABLES_IN_DROP_ORDER = [
    "announcements",
    "notifications",
    "task_activity_logs",
    "task_approvals",
    "task_attachments",
    "task_comment_reads",
    "task_comment_revisions",
    "task_comments",
    "task_results",
    "task_milestones",
    "task_assignees",
    "tasks",
    "user_sessions",
    "users",
    "departments",
]


def upgrade() -> None:
    # exec_driver_sql sends the script to psycopg untouched (no bind-parameter parsing),
    # which allows a multi-statement script with plpgsql function bodies.
    op.get_bind().exec_driver_sql(_SQL_FILE.read_text(encoding="utf-8"))


def downgrade() -> None:
    for table in _TABLES_IN_DROP_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP SEQUENCE IF EXISTS task_number_seq")
    op.execute("DROP FUNCTION IF EXISTS forbid_modification()")
    op.execute("DROP FUNCTION IF EXISTS set_updated_at()")
