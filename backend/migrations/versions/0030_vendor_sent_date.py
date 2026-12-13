"""v2.32: "Sent to vendor on" date + Boss switch to pause order warnings.

Revision ID: 0030_vendor_sent_date
Revises: 0029_video_jobs
Create Date: 2026-11-30

- sales_orders.plate_vendor_sent_on: the day the plate job went to the plate vendor (the person can set a past date).
  Existing plate jobs with a vendor get the day the plate step started, as the CRM recorded it.
- *_sent_backdated: true when the sent date was entered more than 3 days in the past (an old job). Such jobs never raise
  vendor warnings, even after warnings are resumed.
- The pause switch itself lives in app_settings (key "order_warnings"); no table needed.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0030_vendor_sent_date"
down_revision = "0029_video_jobs"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders ADD COLUMN plate_vendor_sent_on DATE;
ALTER TABLE sales_orders ADD COLUMN plate_sent_backdated BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE order_processes ADD COLUMN sent_backdated BOOLEAN NOT NULL DEFAULT false;

UPDATE sales_orders
   SET plate_vendor_sent_on = (plate_started_at AT TIME ZONE 'Asia/Kolkata')::date
 WHERE plate_vendor_id IS NOT NULL AND plate_started_at IS NOT NULL AND plate_vendor_sent_on IS NULL;
"""

DOWNGRADE_SQL = """
ALTER TABLE order_processes DROP COLUMN IF EXISTS sent_backdated;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS plate_sent_backdated;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS plate_vendor_sent_on;
"""

assert "%" not in UPGRADE_SQL


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
