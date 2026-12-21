"""v2.83: "analytics" work role (sees the order Analytics page); given to Lalan Sir (Boss, 21 Dec 2026).

Revision ID: 0057_analytics_role
Revises: 0056_hide_paper_step
"""
from alembic import op

revision = "0057_analytics_role"
down_revision = "0056_hide_paper_step"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
UPDATE users SET work_roles = array_append(work_roles, 'analytics')
 WHERE username = 'lalan.kumar' AND NOT ('analytics' = ANY(work_roles));
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("UPDATE users SET work_roles = array_remove(work_roles, 'analytics')")
