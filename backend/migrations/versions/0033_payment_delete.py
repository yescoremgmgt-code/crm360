"""v2.34.2: payments can be deleted (to fix mistakes), with a reason recorded on the order timeline.

Revision ID: 0033_payment_delete
Revises: 0032_payment_parts
Create Date: 2026-11-30

The payment guard used to refuse every DELETE. Now a delete is allowed only when the CRM's delete action switches on
ct360.payment_delete for that one statement (the app checks who may delete and writes the timeline entry).
Everything else in the guard is unchanged from 0017.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0033_payment_delete"
down_revision = "0032_payment_parts"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE OR REPLACE FUNCTION order_payments_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    details_changed BOOLEAN;
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF coalesce(current_setting('ct360.payment_delete', true), '') = 'on' THEN
            RETURN OLD;
        END IF;
        RAISE EXCEPTION 'Payment proofs can only be deleted with the Delete action (a reason is recorded)';
    END IF;
    IF NEW.order_id <> OLD.order_id OR NEW.checkpoint <> OLD.checkpoint
       OR NEW.added_by_id IS DISTINCT FROM OLD.added_by_id OR NEW.added_at <> OLD.added_at THEN
        RAISE EXCEPTION 'The order, checkpoint and who added a payment cannot be changed';
    END IF;
    details_changed := NEW.amount <> OLD.amount OR NEW.mode <> OLD.mode OR NEW.paid_on <> OLD.paid_on
       OR NEW.reference IS DISTINCT FROM OLD.reference OR NEW.note IS DISTINCT FROM OLD.note
       OR NEW.file_id IS DISTINCT FROM OLD.file_id;
    IF details_changed AND NOT (OLD.status = 'pending' AND OLD.bank_line_id IS NULL)
       AND coalesce(current_setting('ct360.payment_correction', true), '') <> 'on' THEN
        RAISE EXCEPTION 'A checked payment can only be changed by a correction';
    END IF;
    IF OLD.status <> 'pending' AND (NEW.status <> OLD.status OR NEW.verified_by_id IS DISTINCT FROM OLD.verified_by_id
       OR NEW.verified_at IS DISTINCT FROM OLD.verified_at OR NEW.reject_reason IS DISTINCT FROM OLD.reject_reason)
       AND coalesce(current_setting('ct360.payment_correction', true), '') <> 'on' THEN
        RAISE EXCEPTION 'A checked payment cannot be changed';
    END IF;
    RETURN NEW;
END $$;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    pass
