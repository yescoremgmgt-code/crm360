"""v2.40: a marketing client can have a different person for each area of work (Boss, 2 Dec 2026).

Revision ID: 0039_marketing_handlers
Revises: 0038_marketing
Create Date: 2026-12-02

- mk_client_handlers: one person per area per client. Areas: social (posts & reels), ads, seo, blogs, shoots.
  e.g. Ads -> Hitesh, Posts & Reels -> Aditi 1. Everyone handling any area sees the whole client, but can add or change
  only their own area. The Boss sees and changes everything.
- The old single "handled by" person is copied into every area (so nobody loses access), then that column is removed.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0039_marketing_handlers"
down_revision = "0038_marketing"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE mk_client_handlers (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id  BIGINT NOT NULL REFERENCES mk_clients(id) ON DELETE CASCADE,
    area       VARCHAR(10) NOT NULL CHECK (area IN ('social', 'ads', 'seo', 'blogs', 'shoots')),
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_mk_client_handler_area UNIQUE (client_id, area)
);
CREATE INDEX ix_mk_client_handlers_user ON mk_client_handlers (user_id);

INSERT INTO mk_client_handlers (client_id, area, user_id)
SELECT c.id, a.area, c.assigned_to_id
FROM mk_clients c CROSS JOIN (VALUES ('social'), ('ads'), ('seo'), ('blogs'), ('shoots')) AS a(area)
WHERE c.assigned_to_id IS NOT NULL;

ALTER TABLE mk_clients DROP COLUMN assigned_to_id;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "ALTER TABLE mk_clients ADD COLUMN assigned_to_id BIGINT REFERENCES users(id) ON DELETE SET NULL; "
        "UPDATE mk_clients c SET assigned_to_id = (SELECT h.user_id FROM mk_client_handlers h WHERE h.client_id = c.id "
        "ORDER BY h.id LIMIT 1); DROP TABLE IF EXISTS mk_client_handlers;")
