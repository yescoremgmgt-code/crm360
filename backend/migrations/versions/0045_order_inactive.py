"""v2.51: inactive orders in design (Boss, 8 Dec 2026).

An order in design / designing whose client hasn't responded for 5 working days (Sunday off) becomes inactive
automatically, or the Boss, Satish, Lalan or the order's designer marks it inactive. It shows under the designer's
"Inactive" tab on the Designers board, gets no delay warnings and doesn't count in the designer's workload.

- inactive_at      : when it became inactive (NULL = active)
- inactive_by_id   : who marked it (NULL = automatic)
- inactive_reason  : the reason typed, or the automatic reason
"""
from alembic import op

revision = "0045_order_inactive"
down_revision = "0044_attendance_first_mark"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    ADD COLUMN inactive_at TIMESTAMPTZ,
    ADD COLUMN inactive_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN inactive_reason TEXT;
CREATE INDEX ix_sales_orders_inactive ON sales_orders (inactive_at) WHERE inactive_at IS NOT NULL;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP INDEX IF EXISTS ix_sales_orders_inactive; ALTER TABLE sales_orders "
        "DROP COLUMN IF EXISTS inactive_at, DROP COLUMN IF EXISTS inactive_by_id, DROP COLUMN IF EXISTS inactive_reason;")
