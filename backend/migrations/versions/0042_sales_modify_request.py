"""v2.45: a salesperson asks to modify a submitted order; the Boss, Satish or Lalan approves (4 Dec 2026).

The current request lives on the order (one at a time); the full history is in the order's timeline.
- sp_modify_state      : NULL | 'pending' | 'approved'
- sp_modify_reason     : why the salesperson needs the change
- sp_modify_by_id / _at: who asked and when
- sp_modify_decided_by_id / _at, sp_modify_until: who approved, when, and the day the approval is good for
No percent sign in this SQL.
"""
from alembic import op

revision = "0042_sales_modify_request"
down_revision = "0041_marketing_funds"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    ADD COLUMN sp_modify_state VARCHAR(10) CHECK (sp_modify_state IN ('pending', 'approved')),
    ADD COLUMN sp_modify_reason TEXT,
    ADD COLUMN sp_modify_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN sp_modify_at TIMESTAMPTZ,
    ADD COLUMN sp_modify_decided_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN sp_modify_decided_at TIMESTAMPTZ,
    ADD COLUMN sp_modify_until DATE;
CREATE INDEX ix_sales_orders_sp_modify_pending ON sales_orders (sp_modify_state) WHERE sp_modify_state IS NOT NULL;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP INDEX IF EXISTS ix_sales_orders_sp_modify_pending; ALTER TABLE sales_orders "
        "DROP COLUMN IF EXISTS sp_modify_state, DROP COLUMN IF EXISTS sp_modify_reason, DROP COLUMN IF EXISTS sp_modify_by_id, "
        "DROP COLUMN IF EXISTS sp_modify_at, DROP COLUMN IF EXISTS sp_modify_decided_by_id, "
        "DROP COLUMN IF EXISTS sp_modify_decided_at, DROP COLUMN IF EXISTS sp_modify_until;")
