"""v2.36: several files in one design proof.

Revision ID: 0035_proof_files
Revises: 0034_proof_reading
Create Date: 2026-12-01

order_design_version_files lists every file of a proof, in order. order_design_versions.file_id stays as the first
file (so everything that shows "the" design keeps working). Existing proofs get their one file listed.
A designer can add a forgotten file to a proof while it is still with the customer.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0035_proof_files"
down_revision = "0034_proof_reading"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE order_design_version_files (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    version_id  BIGINT NOT NULL REFERENCES order_design_versions(id) ON DELETE CASCADE,
    file_id     BIGINT NOT NULL REFERENCES order_files(id) ON DELETE RESTRICT,
    position    INTEGER NOT NULL DEFAULT 0,
    added_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    added_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (version_id, file_id)
);
CREATE INDEX ix_design_version_files ON order_design_version_files (version_id, position);

INSERT INTO order_design_version_files (version_id, file_id, position, added_by_id, added_at)
SELECT id, file_id, 0, sent_by_id, sent_at FROM order_design_versions;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql("DROP TABLE IF EXISTS order_design_version_files")
