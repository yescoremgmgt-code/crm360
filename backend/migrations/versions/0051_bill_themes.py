"""v2.71: bill look per business — logo, theme colour, design, bank details on/off.

Revision ID: 0051_bill_themes
Revises: 0050_recurring_responsibilities
"""
from alembic import op

revision = "0051_bill_themes"
down_revision = "0050_recurring_responsibilities"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE billing_profiles
    ADD COLUMN IF NOT EXISTS theme_design VARCHAR(10) NOT NULL DEFAULT 'classic',
    ADD COLUMN IF NOT EXISTS theme_color VARCHAR(7),
    ADD COLUMN IF NOT EXISTS logo_file VARCHAR(80),
    ADD COLUMN IF NOT EXISTS show_bank BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE billing_profiles DROP CONSTRAINT IF EXISTS ck_billing_profiles_theme_design;
ALTER TABLE billing_profiles ADD CONSTRAINT ck_billing_profiles_theme_design
    CHECK (theme_design IN ('classic', 'modern', 'bold'));
"""

DOWNGRADE_SQL = """
ALTER TABLE billing_profiles DROP CONSTRAINT IF EXISTS ck_billing_profiles_theme_design;
ALTER TABLE billing_profiles
    DROP COLUMN IF EXISTS show_bank,
    DROP COLUMN IF EXISTS logo_file,
    DROP COLUMN IF EXISTS theme_color,
    DROP COLUMN IF EXISTS theme_design;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
