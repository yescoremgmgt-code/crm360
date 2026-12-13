"""v2.21: share My Drive files in a task chat.

Revision ID: 0023_chat_drive_shares
Revises: 0022_task_labels
Create Date: 2026-11-25

task_comment_drive_files: a Drive file shared in a chat message. The file is not copied: everyone who can read
the task's chat can open or download that one file. The name / size / type are kept so the card still reads
"removed by owner" if the file is later deleted from the Drive (drive_file_id becomes NULL).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0023_chat_drive_shares"
down_revision = "0022_task_labels"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE task_comment_drive_files (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    comment_id    BIGINT NOT NULL REFERENCES task_comments(id) ON DELETE CASCADE,
    task_id       BIGINT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    drive_file_id BIGINT REFERENCES drive_files(id) ON DELETE SET NULL,
    shared_by_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    name          VARCHAR(255) NOT NULL,
    content_type  VARCHAR(120) NOT NULL,
    size_bytes    BIGINT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_tcdf_comment ON task_comment_drive_files (comment_id);
CREATE INDEX ix_tcdf_task ON task_comment_drive_files (task_id);
CREATE INDEX ix_tcdf_file ON task_comment_drive_files (drive_file_id);
"""

DOWNGRADE_SQL = "DROP TABLE IF EXISTS task_comment_drive_files;"


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
