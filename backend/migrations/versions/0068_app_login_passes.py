"""v2.104 (Boss, 29 Dec 2026): one-click login for the CRM 360 Windows app — one-time passes made by a logged-in
browser (2 minutes, single use).

Revision ID: 0068_app_login_passes
Revises: 0067_analytics_satish
"""
from alembic import op

revision = "0068_app_login_passes"
down_revision = "0067_analytics_satish"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE IF NOT EXISTS app_login_passes (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash CHAR(64) NOT NULL UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ
);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("DROP TABLE IF EXISTS app_login_passes")
