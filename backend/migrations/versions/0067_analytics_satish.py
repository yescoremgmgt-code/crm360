"""v2.100.2: the "analytics" work role (order Analytics page) for Satish Sir too (Boss, 29 Dec 2026).

Revision ID: 0067_analytics_satish
Revises: 0066_other_software_bills
"""
from alembic import op

revision = "0067_analytics_satish"
down_revision = "0066_other_software_bills"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
UPDATE users SET work_roles = array_append(coalesce(work_roles, '{}'), 'analytics')
 WHERE username = 'satish' AND NOT ('analytics' = ANY(coalesce(work_roles, '{}')));
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("UPDATE users SET work_roles = array_remove(work_roles, 'analytics') WHERE username = 'satish'")
