"""v2.12: several products per sales order, and estimates (quotations).

Revision ID: 0016_items_estimates
Revises: 0015_bank_reconcile
Create Date: 2026-11-20

- order_items: the products of a sales order (one row per product, in order). Every existing order gets its
  current product copied in as product 1, so nothing changes for old orders. The order's own product /
  quantity columns stay as a short summary ("Visiting cards + 2 more", total quantity) used by boards,
  alerts and lists.
- estimates + estimate_items: a quotation for a customer (no GST), numbered EST-0001, valid for 10 days by
  default, with free terms & conditions. An accepted estimate can be turned into a draft sales order.
- billing_profiles.estimate_terms: default terms printed on new estimates (set by the Boss in Bill settings).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0016_items_estimates"
down_revision = "0015_bank_reconcile"
branch_labels = None
depends_on = None

ITEM_COLUMNS = """
    position         INTEGER       NOT NULL,
    product          VARCHAR(160)  NOT NULL,
    product_details  TEXT,
    finished_size    VARCHAR(80),
    quantity         INTEGER       NOT NULL CHECK (quantity > 0),
    unit             VARCHAR(20)   NOT NULL DEFAULT 'pcs',
    paper_type       VARCHAR(80),
    gsm              VARCHAR(20),
    paper_size       VARCHAR(40),
    printing_colours VARCHAR(40),
    printing_sides   VARCHAR(20),
    lamination       VARCHAR(60),
    finishing        TEXT,
    file_options     TEXT[]        NOT NULL DEFAULT '{}',
    rate             NUMERIC(12,2) CHECK (rate IS NULL OR rate >= 0),
    amount           NUMERIC(14,2) CHECK (amount IS NULL OR amount >= 0)
"""

UPGRADE_SQL = f"""
CREATE TABLE order_items (
    id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES sales_orders(id) ON DELETE CASCADE,
    {ITEM_COLUMNS},
    UNIQUE (order_id, position)
);
CREATE INDEX ix_order_items_product ON order_items (lower(product));

INSERT INTO order_items (order_id, position, product, product_details, finished_size, quantity, unit, paper_type,
                         gsm, paper_size, printing_colours, printing_sides, lamination, finishing, file_options,
                         rate, amount)
SELECT id, 1, product, product_details, finished_size, quantity, unit, paper_type, gsm, paper_size,
       printing_colours, printing_sides, lamination, finishing, file_options, rate, amount_total
FROM sales_orders;

CREATE SEQUENCE estimate_number_seq START 1;
CREATE TABLE estimates (
    id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    estimate_number  INTEGER      NOT NULL DEFAULT nextval('estimate_number_seq'),
    estimate_code    VARCHAR(20)  GENERATED ALWAYS AS (
        'EST-' || CASE WHEN estimate_number < 10000 THEN lpad(estimate_number::text, 4, '0')
                       ELSE estimate_number::text END) STORED,
    salesperson_id   BIGINT       NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_by_id    BIGINT       NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status           VARCHAR(20)  NOT NULL DEFAULT 'draft'
                     CHECK (status IN ('draft', 'sent', 'accepted', 'rejected')),
    customer_name    VARCHAR(160) NOT NULL,
    customer_company VARCHAR(160),
    customer_phone   VARCHAR(32)  NOT NULL,
    customer_email   VARCHAR(255),
    address          TEXT,
    city             VARCHAR(80),
    state            VARCHAR(80),
    estimate_date    DATE         NOT NULL,
    valid_until      DATE         NOT NULL,
    subtotal         NUMERIC(14,2) NOT NULL DEFAULT 0,
    discount         NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (discount >= 0),
    total            NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK (total >= 0),
    terms            TEXT,
    notes            TEXT,
    sent_at          TIMESTAMPTZ,
    decided_at       TIMESTAMPTZ,
    reject_reason    TEXT,
    order_id         BIGINT       REFERENCES sales_orders(id) ON DELETE SET NULL,
    converted_at     TIMESTAMPTZ,
    created_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    updated_at       TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CHECK (valid_until >= estimate_date)
);
CREATE UNIQUE INDEX uq_estimates_code ON estimates (estimate_code);
CREATE INDEX ix_estimates_salesperson ON estimates (salesperson_id, estimate_date);
CREATE INDEX ix_estimates_date ON estimates (estimate_date);
CREATE INDEX ix_estimates_phone ON estimates (customer_phone);

CREATE TABLE estimate_items (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    estimate_id BIGINT NOT NULL REFERENCES estimates(id) ON DELETE CASCADE,
    {ITEM_COLUMNS},
    UNIQUE (estimate_id, position)
);

ALTER TABLE billing_profiles ADD COLUMN estimate_terms TEXT;
"""

DOWNGRADE_SQL = """
ALTER TABLE billing_profiles DROP COLUMN IF EXISTS estimate_terms;
DROP TABLE IF EXISTS estimate_items;
DROP TABLE IF EXISTS estimates;
DROP SEQUENCE IF EXISTS estimate_number_seq;
DROP TABLE IF EXISTS order_items;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
