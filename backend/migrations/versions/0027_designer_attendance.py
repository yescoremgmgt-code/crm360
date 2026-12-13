"""v2.29: designers mark themselves present; submitted orders go to a present designer automatically.

Revision ID: 0027_designer_attendance
Revises: 0026_design_per_product
Create Date: 2026-11-28

designer_attendance: one row per designer per day they are (or were) marked present. present = false keeps the
row when someone is marked absent later that day.
"""
from alembic import op

revision = "0027_designer_attendance"
down_revision = "0026_design_per_product"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE designer_attendance (
    user_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day          DATE NOT NULL,
    present      BOOLEAN NOT NULL DEFAULT true,
    marked_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    marked_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    PRIMARY KEY (user_id, day)
);
CREATE INDEX ix_designer_attendance_day ON designer_attendance (day) WHERE present;
"""

DOWNGRADE_SQL = "DROP TABLE IF EXISTS designer_attendance;"


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
