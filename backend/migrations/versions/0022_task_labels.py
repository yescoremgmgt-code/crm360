"""v2.19: personal task labels and stars.

Revision ID: 0022_task_labels
Revises: 0021_ad_accounts
Create Date: 2026-11-24

- task_labels: each person's own labels (name + colour). The Boss can see everyone's.
- task_label_links: which of a person's labels are on which task.
- task_stars: tasks a person starred (pinned to the top of their list).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0022_task_labels"
down_revision = "0021_ad_accounts"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE task_labels (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id   BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       VARCHAR(40) NOT NULL,
    color      VARCHAR(12) NOT NULL DEFAULT 'blue',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_task_labels_owner_name ON task_labels (owner_id, lower(name));

CREATE TABLE task_label_links (
    label_id   BIGINT NOT NULL REFERENCES task_labels(id) ON DELETE CASCADE,
    task_id    BIGINT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (label_id, task_id)
);
CREATE INDEX ix_task_label_links_task ON task_label_links (task_id);

CREATE TABLE task_stars (
    user_id    BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    task_id    BIGINT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, task_id)
);
CREATE INDEX ix_task_stars_task ON task_stars (task_id);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS task_stars;
DROP TABLE IF EXISTS task_label_links;
DROP TABLE IF EXISTS task_labels;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
