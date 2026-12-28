"""v2.97: plate designers (role), paired plate proofs, and edits made after design approval.

Revision ID: 0065_plate_designers
Revises: 0064_freight
"""
from alembic import op

revision = "0065_plate_designers"
down_revision = "0064_freight"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    ADD COLUMN IF NOT EXISTS plate_designer_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS plate_pair_id BIGINT REFERENCES sales_orders(id) ON DELETE SET NULL,
    ADD COLUMN IF NOT EXISTS plate_edit_changes JSONB,
    ADD COLUMN IF NOT EXISTS plate_edit_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS plate_edit_ack_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS plate_edit_ack_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL;
UPDATE sales_orders SET plate_designer_id = designer_id
 WHERE stage = 'plate' AND plate_designer_id IS NULL AND designer_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_sales_orders_plate_designer ON sales_orders (plate_designer_id) WHERE stage = 'plate';
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE sales_orders DROP COLUMN IF EXISTS plate_designer_id, DROP COLUMN IF EXISTS plate_pair_id, "
        "DROP COLUMN IF EXISTS plate_edit_changes, DROP COLUMN IF EXISTS plate_edit_at, "
        "DROP COLUMN IF EXISTS plate_edit_ack_at, DROP COLUMN IF EXISTS plate_edit_ack_by_id;")
