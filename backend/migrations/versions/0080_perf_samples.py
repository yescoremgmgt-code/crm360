"""v2.119.0: Speed report — how long each page takes to open on each person's phone or PC.

Revision ID: 0080_perf_samples
Revises: 0079_wa_marking_meta
"""
from alembic import op

revision = "0080_perf_samples"
down_revision = "0079_wa_marking_meta"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE perf_samples (
    id BIGSERIAL PRIMARY KEY,
    at TIMESTAMPTZ NOT NULL DEFAULT now(),
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    kind VARCHAR(8) NOT NULL CONSTRAINT ck_perf_kind CHECK (kind IN ('open', 'page')),
    path VARCHAR(160) NOT NULL,
    ms INTEGER NOT NULL,
    timed_out BOOLEAN NOT NULL DEFAULT false,
    requests SMALLINT,
    device VARCHAR(80),
    os VARCHAR(40),
    browser VARCHAR(40),
    installed BOOLEAN,
    memory_gb NUMERIC(4, 2),
    cpus SMALLINT,
    net VARCHAR(12),
    screen_w SMALLINT,
    app_version VARCHAR(20)
);
CREATE INDEX ix_perf_at ON perf_samples (at DESC);
CREATE INDEX ix_perf_user_at ON perf_samples (user_id, at DESC);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS perf_samples;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
