"""v2.28: designs per product — each product of an order has its own proofs, approval and 3 free rejections.

Revision ID: 0026_design_per_product
Revises: 0025_payment_no_proof
Create Date: 2026-11-27

- order_design_versions.item_ids: the products a proof is for (one file may cover several products).
- order_item_designs: per product — status (not_started / pending / changes / approved), customer rejections,
  extra proofs granted / used by Lallan Sir, the approved version.
- order_design_permissions.item_id: which product a permission request is for.
- One pending / one approved version per ORDER no longer applies (several products can be with the customer).
Orders already in design keep working as before: their existing proofs are taken as covering every product,
and every product starts with the order's own rejection / permission counts.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0026_design_per_product"
down_revision = "0025_payment_no_proof"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE order_design_versions ADD COLUMN item_ids BIGINT[] NOT NULL DEFAULT '{}';
ALTER TABLE order_design_permissions ADD COLUMN item_id BIGINT REFERENCES order_items(id) ON DELETE SET NULL;
DROP INDEX IF EXISTS uq_order_design_versions_one_pending;
DROP INDEX IF EXISTS uq_order_design_versions_one_approved;
DROP INDEX IF EXISTS uq_order_design_permissions_one_pending;
CREATE INDEX ix_order_design_permissions_pending ON order_design_permissions (order_id, item_id) WHERE status = 'pending';

CREATE TABLE order_item_designs (
    item_id             BIGINT PRIMARY KEY REFERENCES order_items(id) ON DELETE CASCADE,
    order_id            BIGINT NOT NULL REFERENCES sales_orders(id) ON DELETE CASCADE,
    status              VARCHAR(20) NOT NULL DEFAULT 'not_started'
                        CHECK (status IN ('not_started', 'pending', 'changes', 'approved')),
    rejections          INTEGER NOT NULL DEFAULT 0,
    extra_granted       INTEGER NOT NULL DEFAULT 0,
    extra_used          INTEGER NOT NULL DEFAULT 0,
    pending_version_id  BIGINT REFERENCES order_design_versions(id) ON DELETE SET NULL,
    approved_version_id BIGINT REFERENCES order_design_versions(id) ON DELETE SET NULL,
    approved_at         TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_order_item_designs_order ON order_item_designs (order_id);

-- existing proofs covered the whole order
UPDATE order_design_versions v
   SET item_ids = coalesce((SELECT array_agg(i.id ORDER BY i.position) FROM order_items i WHERE i.order_id = v.order_id), '{}');

-- every product starts from the order's own state
INSERT INTO order_item_designs (item_id, order_id, status, rejections, extra_granted, extra_used,
                                pending_version_id, approved_version_id, approved_at)
SELECT i.id, o.id,
       CASE
         WHEN o.approved_version_id IS NOT NULL THEN 'approved'
         WHEN EXISTS (SELECT 1 FROM order_design_versions v WHERE v.order_id = o.id AND v.result = 'pending') THEN 'pending'
         WHEN o.design_rejections > 0 THEN 'changes'
         ELSE 'not_started'
       END,
       o.design_rejections, o.extra_attempts_granted, o.extra_attempts_used,
       (SELECT v.id FROM order_design_versions v WHERE v.order_id = o.id AND v.result = 'pending' ORDER BY v.id DESC LIMIT 1),
       o.approved_version_id, o.design_approved_at
  FROM order_items i JOIN sales_orders o ON o.id = i.order_id;

UPDATE order_design_permissions p
   SET item_id = (SELECT i.id FROM order_items i WHERE i.order_id = p.order_id ORDER BY i.position LIMIT 1)
 WHERE p.status = 'pending';
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS order_item_designs;
DROP INDEX IF EXISTS ix_order_design_permissions_pending;
ALTER TABLE order_design_permissions DROP COLUMN IF EXISTS item_id;
ALTER TABLE order_design_versions DROP COLUMN IF EXISTS item_ids;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
