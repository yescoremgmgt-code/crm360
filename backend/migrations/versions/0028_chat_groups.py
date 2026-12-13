"""v2.30: group chats made by the Boss, with a notification priority per group.

Revision ID: 0028_chat_groups
Revises: 0027_designer_attendance
Create Date: 2026-11-29

- chat_groups: only the Boss creates them. priority (high / normal / low / muted) decides how EVERY member is
  notified. confidential = phone notifications never show the message text; file downloads are recorded.
- chat_group_members: members can't leave; only the Boss removes (removed_at kept for history).
- chat_group_messages / chat_group_files: the conversation and its files (files stored under storage\\groups).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0028_chat_groups"
down_revision = "0027_designer_attendance"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE chat_groups (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(80) NOT NULL,
    description   VARCHAR(300),
    color         VARCHAR(12) NOT NULL DEFAULT 'navy',
    priority      VARCHAR(10) NOT NULL DEFAULT 'normal' CHECK (priority IN ('high', 'normal', 'low', 'muted')),
    confidential  BOOLEAN NOT NULL DEFAULT false,
    created_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    closed_at     TIMESTAMPTZ
);

CREATE TABLE chat_group_members (
    group_id      BIGINT NOT NULL REFERENCES chat_groups(id) ON DELETE CASCADE,
    user_id       BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    added_by_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    added_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    removed_at    TIMESTAMPTZ,
    last_read_id  BIGINT NOT NULL DEFAULT 0,
    last_read_at  TIMESTAMPTZ,
    PRIMARY KEY (group_id, user_id)
);
CREATE INDEX ix_chat_group_members_user ON chat_group_members (user_id) WHERE removed_at IS NULL;

CREATE TABLE chat_group_messages (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    group_id   BIGINT NOT NULL REFERENCES chat_groups(id) ON DELETE CASCADE,
    author_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    parent_id  BIGINT REFERENCES chat_group_messages(id) ON DELETE SET NULL,
    body       TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    edited_at  TIMESTAMPTZ,
    deleted_at TIMESTAMPTZ
);
CREATE INDEX ix_chat_group_messages_group ON chat_group_messages (group_id, id DESC);

CREATE TABLE chat_group_files (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    message_id        BIGINT NOT NULL REFERENCES chat_group_messages(id) ON DELETE CASCADE,
    group_id          BIGINT NOT NULL REFERENCES chat_groups(id) ON DELETE CASCADE,
    original_filename VARCHAR(255) NOT NULL,
    stored_filename   VARCHAR(80),
    content_type      VARCHAR(120) NOT NULL,
    size_bytes        BIGINT NOT NULL,
    drive_file_id     BIGINT REFERENCES drive_files(id) ON DELETE SET NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_chat_group_files_message ON chat_group_files (message_id);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS chat_group_files;
DROP TABLE IF EXISTS chat_group_messages;
DROP TABLE IF EXISTS chat_group_members;
DROP TABLE IF EXISTS chat_groups;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
