"""Sales orders Phase O4: packaging, bill matching, dispatch approval, dispatch and delivery (stages 11–12).

Revision ID: 0008_order_dispatch
Revises: 0007_order_production
Create Date: 2026-11-14

No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0008_order_dispatch"
down_revision = "0007_order_production"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE sales_orders
    -- packaging
    ADD COLUMN packaging_status          VARCHAR(30),
    ADD COLUMN packing_started_at        TIMESTAMPTZ,
    ADD COLUMN packed_quantity           INTEGER,
    ADD COLUMN shortage_quantity         INTEGER,
    ADD COLUMN excess_quantity           INTEGER,
    ADD COLUMN damaged_quantity          INTEGER,
    ADD COLUMN packages_count            INTEGER,
    ADD COLUMN spec_check_ok             BOOLEAN,
    ADD COLUMN condition_ok              BOOLEAN,
    ADD COLUMN quantity_verified_at      TIMESTAMPTZ,
    ADD COLUMN quantity_verified_by_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN bill_number               VARCHAR(40),
    ADD COLUMN bill_date                 DATE,
    ADD COLUMN billed_quantity           INTEGER,
    ADD COLUMN bill_matched_at           TIMESTAMPTZ,
    ADD COLUMN packaging_remarks         TEXT,
    ADD COLUMN packaging_completed_at    TIMESTAMPTZ,
    ADD COLUMN packaging_by_id           BIGINT REFERENCES users(id) ON DELETE SET NULL,
    -- dispatch approval gate
    ADD COLUMN dispatch_approval         VARCHAR(20),
    ADD COLUMN dispatch_approved_by_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN dispatch_approved_at      TIMESTAMPTZ,
    ADD COLUMN dispatch_rejections       INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN dispatch_rejection_reason TEXT,
    -- dispatch and delivery
    ADD COLUMN dispatch_status           VARCHAR(20),
    ADD COLUMN dispatch_date             DATE,
    ADD COLUMN transporter               VARCHAR(160),
    ADD COLUMN transporter_vendor_id     BIGINT REFERENCES vendors(id) ON DELETE SET NULL,
    ADD COLUMN vehicle_number            VARCHAR(30),
    ADD COLUMN lr_number                 VARCHAR(60),
    ADD COLUMN dispatch_packages         INTEGER,
    ADD COLUMN dispatch_quantity         INTEGER,
    ADD COLUMN delivery_address          TEXT,
    ADD COLUMN dispatch_remarks          TEXT,
    ADD COLUMN dispatched_at             TIMESTAMPTZ,
    ADD COLUMN dispatch_by_id            BIGINT REFERENCES users(id) ON DELETE SET NULL,
    ADD COLUMN delivered_on              DATE,
    ADD COLUMN received_by               VARCHAR(120),
    ADD COLUMN delivered_at              TIMESTAMPTZ,
    ADD COLUMN completed_at              TIMESTAMPTZ,
    ADD CONSTRAINT ck_sales_orders_packaging_status CHECK (
        packaging_status IS NULL OR packaging_status IN
        ('pending', 'in_progress', 'quantity_verification', 'bill_matching', 'completed')
    ),
    ADD CONSTRAINT ck_sales_orders_dispatch_approval CHECK (
        dispatch_approval IS NULL OR dispatch_approval IN ('pending', 'approved', 'rejected')
    ),
    ADD CONSTRAINT ck_sales_orders_dispatch_status CHECK (
        dispatch_status IS NULL OR dispatch_status IN ('ready', 'dispatched', 'in_transit', 'delivered')
    ),
    ADD CONSTRAINT ck_sales_orders_packaging_quantities CHECK (
        coalesce(packed_quantity, 0) >= 0 AND coalesce(shortage_quantity, 0) >= 0
        AND coalesce(excess_quantity, 0) >= 0 AND coalesce(damaged_quantity, 0) >= 0
        AND coalesce(packages_count, 0) >= 0 AND coalesce(billed_quantity, 0) >= 0
        AND coalesce(dispatch_packages, 0) >= 0 AND coalesce(dispatch_quantity, 0) >= 0
    ),
    -- Dispatch can only start after the Packaging In-charge approved it.
    ADD CONSTRAINT ck_sales_orders_dispatch_needs_approval CHECK (
        dispatch_status IS NULL OR coalesce(dispatch_approval, '') = 'approved'
    );

-- Orders that reached packaging before this update used the generic "pending" status.
UPDATE sales_orders SET packaging_status = 'pending' WHERE stage = 'packaging' AND packaging_status IS NULL;
"""

DOWNGRADE_SQL = """
ALTER TABLE sales_orders
    DROP CONSTRAINT IF EXISTS ck_sales_orders_dispatch_needs_approval,
    DROP CONSTRAINT IF EXISTS ck_sales_orders_packaging_quantities,
    DROP CONSTRAINT IF EXISTS ck_sales_orders_dispatch_status,
    DROP CONSTRAINT IF EXISTS ck_sales_orders_dispatch_approval,
    DROP CONSTRAINT IF EXISTS ck_sales_orders_packaging_status,
    DROP COLUMN IF EXISTS packaging_status, DROP COLUMN IF EXISTS packing_started_at,
    DROP COLUMN IF EXISTS packed_quantity, DROP COLUMN IF EXISTS shortage_quantity,
    DROP COLUMN IF EXISTS excess_quantity, DROP COLUMN IF EXISTS damaged_quantity,
    DROP COLUMN IF EXISTS packages_count, DROP COLUMN IF EXISTS spec_check_ok, DROP COLUMN IF EXISTS condition_ok,
    DROP COLUMN IF EXISTS quantity_verified_at, DROP COLUMN IF EXISTS quantity_verified_by_id,
    DROP COLUMN IF EXISTS bill_number, DROP COLUMN IF EXISTS bill_date, DROP COLUMN IF EXISTS billed_quantity,
    DROP COLUMN IF EXISTS bill_matched_at, DROP COLUMN IF EXISTS packaging_remarks,
    DROP COLUMN IF EXISTS packaging_completed_at, DROP COLUMN IF EXISTS packaging_by_id,
    DROP COLUMN IF EXISTS dispatch_approval, DROP COLUMN IF EXISTS dispatch_approved_by_id,
    DROP COLUMN IF EXISTS dispatch_approved_at, DROP COLUMN IF EXISTS dispatch_rejections,
    DROP COLUMN IF EXISTS dispatch_rejection_reason, DROP COLUMN IF EXISTS dispatch_status,
    DROP COLUMN IF EXISTS dispatch_date, DROP COLUMN IF EXISTS transporter, DROP COLUMN IF EXISTS transporter_vendor_id,
    DROP COLUMN IF EXISTS vehicle_number, DROP COLUMN IF EXISTS lr_number, DROP COLUMN IF EXISTS dispatch_packages,
    DROP COLUMN IF EXISTS dispatch_quantity, DROP COLUMN IF EXISTS delivery_address,
    DROP COLUMN IF EXISTS dispatch_remarks, DROP COLUMN IF EXISTS dispatched_at, DROP COLUMN IF EXISTS dispatch_by_id,
    DROP COLUMN IF EXISTS delivered_on, DROP COLUMN IF EXISTS received_by, DROP COLUMN IF EXISTS delivered_at,
    DROP COLUMN IF EXISTS completed_at;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
