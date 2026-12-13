"""v2.42: the Boss's product list for the sales order / estimate product dropdown (3 Dec 2026).

Revision ID: 0040_product_list
Revises: 0039_marketing_handlers
Create Date: 2026-12-03

Salespeople pick a product from this list; the Boss adds, renames, reorders or hides products on the Products page.
Old orders keep whatever product name they already have. No percent sign in this SQL.
"""
from alembic import op

revision = "0040_product_list"
down_revision = "0039_marketing_handlers"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE product_list (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       VARCHAR(80) NOT NULL,
    position   INTEGER NOT NULL DEFAULT 0,
    is_active  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_product_list_name ON product_list (lower(name));

INSERT INTO product_list (name, position) VALUES
    ('File Cover', 1), ('Pamphlets', 2), ('Visiting Cards', 3), ('Brochure', 4), ('Catalogue', 5),
    ('Sticker', 6), ('Letterhead', 7), ('Envelope', 8), ('Prescription Pad', 9), ('Bill Book', 10);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("DROP TABLE IF EXISTS product_list;")
