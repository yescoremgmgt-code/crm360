"""v2.50: keep the first time a designer marked present each day (Boss, 8 Dec 2026).

designer_attendance.first_marked_at: the first "present" mark of the day. A later change (absent / present again)
updates marked_at but never this. Existing rows get their current marked_at.
"""
from alembic import op

revision = "0044_attendance_first_mark"
down_revision = "0043_creative_jobs"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE designer_attendance ADD COLUMN first_marked_at TIMESTAMPTZ;
UPDATE designer_attendance SET first_marked_at = marked_at WHERE present;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("ALTER TABLE designer_attendance DROP COLUMN IF EXISTS first_marked_at;")
