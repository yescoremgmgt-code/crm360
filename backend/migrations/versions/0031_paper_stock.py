"""v2.33: paper stock held at vendors.

Revision ID: 0031_paper_stock
Revises: 0030_vendor_sent_date
Create Date: 2026-11-30

- paper_types: the list of papers (one name each, e.g. "Art Card 300 GSM 20x30"). No unit for now.
- paper_stock_moves: every movement of our paper at a vendor.
    in      paper we sent to the vendor            (+qty)
    return  paper taken back from the vendor       (-qty)
    adjust  correction after a count, with reason  (+/- qty)
    used    paper used for an order, written by the order's Paper Arrangement step (-qty); one per order
  Stock may go below zero (allowed; the Boss and the Paper team are told).
- Also links production steps to their vendor by name (the id was never saved before).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0031_paper_stock"
down_revision = "0030_vendor_sent_date"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE paper_types (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(120) NOT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT true,
    created_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_paper_types_name ON paper_types (lower(name));

CREATE TABLE paper_stock_moves (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    vendor_id     BIGINT NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    paper_type_id BIGINT NOT NULL REFERENCES paper_types(id) ON DELETE RESTRICT,
    kind          VARCHAR(8) NOT NULL CHECK (kind IN ('in', 'return', 'adjust', 'used')),
    qty           NUMERIC(14, 2) NOT NULL,
    order_id      BIGINT REFERENCES sales_orders(id) ON DELETE CASCADE,
    moved_on      DATE NOT NULL,
    note          VARCHAR(500),
    created_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (kind = 'adjust' OR qty > 0),
    CHECK ((kind = 'used') = (order_id IS NOT NULL))
);
CREATE INDEX ix_paper_moves_vendor ON paper_stock_moves (vendor_id, paper_type_id);
CREATE INDEX ix_paper_moves_day ON paper_stock_moves (moved_on);
CREATE UNIQUE INDEX uq_paper_moves_order ON paper_stock_moves (order_id) WHERE kind = 'used';

-- Fix: production steps saved the vendor's name but not its id, so those jobs were missing from the Vendors Board.
-- Link them by name (only where exactly one vendor has that name).
UPDATE order_processes p
   SET vendor_id = v.id
  FROM vendors v
 WHERE p.vendor_id IS NULL AND p.vendor_name IS NOT NULL
   AND lower(v.name) = lower(p.vendor_name)
   AND (SELECT count(*) FROM vendors v2 WHERE lower(v2.name) = lower(p.vendor_name)) = 1;
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS paper_stock_moves;
DROP TABLE IF EXISTS paper_types;
"""

assert "%" not in UPGRADE_SQL


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
