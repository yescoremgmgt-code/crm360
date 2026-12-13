"""Sales orders Phase O5: time spent in each stage, stage target alerts.

Revision ID: 0009_order_stage_times
Revises: 0008_order_dispatch
Create Date: 2026-11-14

The database records every stage change itself (trigger), so stage times stay correct whichever
screen or tool moves an order. No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0009_order_stage_times"
down_revision = "0008_order_dispatch"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    ADD COLUMN stage_entered_at TIMESTAMPTZ,
    ADD COLUMN delay_alerted_at TIMESTAMPTZ;

CREATE TABLE order_stage_times (
    id          BIGSERIAL PRIMARY KEY,
    order_id    BIGINT NOT NULL REFERENCES sales_orders(id) ON DELETE RESTRICT,
    stage       VARCHAR(30) NOT NULL,
    entered_at  TIMESTAMPTZ NOT NULL,
    left_at     TIMESTAMPTZ,
    CONSTRAINT ck_order_stage_times_order CHECK (left_at IS NULL OR left_at >= entered_at)
);
CREATE INDEX ix_order_stage_times_order ON order_stage_times (order_id, entered_at);
CREATE INDEX ix_order_stage_times_stage ON order_stage_times (stage, entered_at);
CREATE UNIQUE INDEX uq_order_stage_times_open ON order_stage_times (order_id) WHERE left_at IS NULL;

-- History for orders that already exist, rebuilt from the timeline.
WITH moves AS (
    SELECT e.order_id, e.from_stage, e.to_stage, e.created_at,
           row_number() OVER (PARTITION BY e.order_id ORDER BY e.created_at, e.id) AS n
    FROM order_events e
    WHERE e.to_stage IS NOT NULL AND e.from_stage IS DISTINCT FROM e.to_stage
),
entries AS (
    SELECT o.id AS order_id, coalesce(m.from_stage, o.stage) AS stage, least(o.created_at, m.created_at) AS entered_at
    FROM sales_orders o LEFT JOIN moves m ON m.order_id = o.id AND m.n = 1
    UNION ALL
    SELECT order_id, to_stage, created_at FROM moves
)
INSERT INTO order_stage_times (order_id, stage, entered_at, left_at)
SELECT order_id, stage, entered_at,
       lead(entered_at) OVER (PARTITION BY order_id ORDER BY entered_at)
FROM entries;

UPDATE sales_orders o SET stage_entered_at = t.entered_at
FROM order_stage_times t WHERE t.order_id = o.id AND t.left_at IS NULL;
UPDATE sales_orders SET stage_entered_at = created_at WHERE stage_entered_at IS NULL;

CREATE OR REPLACE FUNCTION order_stage_before() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        NEW.stage_entered_at := coalesce(NEW.stage_entered_at, now());
    ELSIF NEW.stage IS DISTINCT FROM OLD.stage THEN
        NEW.stage_entered_at := now();
        NEW.delay_alerted_at := NULL;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION order_stage_after() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO order_stage_times (order_id, stage, entered_at) VALUES (NEW.id, NEW.stage, NEW.stage_entered_at);
    ELSIF NEW.stage IS DISTINCT FROM OLD.stage THEN
        UPDATE order_stage_times SET left_at = NEW.stage_entered_at WHERE order_id = NEW.id AND left_at IS NULL;
        INSERT INTO order_stage_times (order_id, stage, entered_at) VALUES (NEW.id, NEW.stage, NEW.stage_entered_at);
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_sales_orders_stage_before BEFORE INSERT OR UPDATE OF stage ON sales_orders
    FOR EACH ROW EXECUTE FUNCTION order_stage_before();
CREATE TRIGGER trg_sales_orders_stage_after AFTER INSERT OR UPDATE OF stage ON sales_orders
    FOR EACH ROW EXECUTE FUNCTION order_stage_after();

-- Rows may only be added by the trigger and closed once; never deleted.
CREATE TRIGGER trg_order_stage_times_no_delete BEFORE DELETE ON order_stage_times
    FOR EACH ROW EXECUTE FUNCTION forbid_modification();
"""

DOWNGRADE_SQL = """
DROP TRIGGER IF EXISTS trg_sales_orders_stage_after ON sales_orders;
DROP TRIGGER IF EXISTS trg_sales_orders_stage_before ON sales_orders;
DROP FUNCTION IF EXISTS order_stage_after();
DROP FUNCTION IF EXISTS order_stage_before();
DROP TABLE IF EXISTS order_stage_times;
ALTER TABLE sales_orders DROP COLUMN IF EXISTS delay_alerted_at, DROP COLUMN IF EXISTS stage_entered_at;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
