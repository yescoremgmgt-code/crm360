"""v2.80: the Paper arrangement step is switched off for now; open paper steps become "not required".

Revision ID: 0056_hide_paper_step
Revises: 0055_final_copy_plate
"""
from alembic import op

revision = "0056_hide_paper_step"
down_revision = "0055_final_copy_plate"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
UPDATE order_processes
   SET status = 'not_required',
       remarks = CASE WHEN remarks IS NULL OR remarks = '' THEN 'Paper step switched off (v2.80).'
                      ELSE remarks || ' · Paper step switched off (v2.80).' END
 WHERE process = 'paper' AND status NOT IN ('received', 'not_required');

-- orders whose only open step was paper are now finished with production: move them to packaging
UPDATE sales_orders so
   SET stage = 'packaging', stage_status = 'pending', packaging_status = 'pending',
       production_completed_at = now()
 WHERE so.stage = 'production'
   AND EXISTS (SELECT 1 FROM order_processes op WHERE op.order_id = so.id)
   AND NOT EXISTS (
       SELECT 1 FROM order_processes op
         JOIN (VALUES ('printing','completed'), ('paper','received'), ('lamination','received'),
                      ('creasing','completed'), ('die_cutting','received'), ('pocklet_clipping','completed'))
              AS d(process, done) ON d.process = op.process
        WHERE op.order_id = so.id AND op.status <> 'not_required' AND op.status <> d.done);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    pass  # nothing to undo safely (the earlier statuses are not kept)
