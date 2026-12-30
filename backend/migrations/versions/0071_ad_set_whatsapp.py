"""v2.106.1: ad sets get the WhatsApp number leads come to, and who holds that phone.

Revision ID: 0071_ad_set_whatsapp
Revises: 0070_lead_ad_sets
"""
from alembic import op

revision = "0071_ad_set_whatsapp"
down_revision = "0070_lead_ad_sets"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE lead_ad_sets ADD COLUMN whatsapp_number VARCHAR(20);
ALTER TABLE lead_ad_sets ADD COLUMN whatsapp_holder VARCHAR(120);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE lead_ad_sets DROP COLUMN IF EXISTS whatsapp_holder; ALTER TABLE lead_ad_sets DROP COLUMN IF EXISTS whatsapp_number;")
