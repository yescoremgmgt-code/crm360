"""v2.114.0: a designer's work counts every graphic — each image = 1, each PDF = its number of pages —
and the Boss can correct a job's count.

Revision ID: 0076_graphics_count
Revises: 0075_second_waive_approver
"""
from alembic import op

revision = "0076_graphics_count"
down_revision = "0075_second_waive_approver"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE video_job_files ADD COLUMN page_count INTEGER;
ALTER TABLE video_jobs ADD COLUMN graphics_count INTEGER;
ALTER TABLE video_jobs ADD COLUMN graphics_count_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE video_jobs ADD COLUMN graphics_count_at TIMESTAMPTZ;
"""

DOWNGRADE_SQL = """
ALTER TABLE video_jobs DROP COLUMN IF EXISTS graphics_count_at;
ALTER TABLE video_jobs DROP COLUMN IF EXISTS graphics_count_by_id;
ALTER TABLE video_jobs DROP COLUMN IF EXISTS graphics_count;
ALTER TABLE video_job_files DROP COLUMN IF EXISTS page_count;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
