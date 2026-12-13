"""v2.17: My Drive (personal file storage) and Password Vault.

Revision ID: 0019_drive_vault
Revises: 0018_bill_edits
Create Date: 2026-11-23

- users.drive_enabled / vault_enabled / drive_quota_mb: the Boss switches each feature on per person and sets
  the storage limit (default 2 GB). The Boss always has both.
- drive_folders / drive_files: each person's own folders and files (files live under storage/drive/<user id>/).
  Deleted items go to Trash (deleted_at) and are removed for good after 30 days.
- drive_uploads: big files (e.g. reels) are uploaded in pieces; this keeps track of an upload so it can continue
  after a dropped connection.
- vault_entries: saved logins. Username, password and notes are encrypted with a key derived from the server's
  SECRET_KEY (so the Boss can always recover them). vault_shares: the Boss shares an entry with someone.
  vault_access_log: every view / copy / change, for the Boss.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0019_drive_vault"
down_revision = "0018_bill_edits"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE users
    ADD COLUMN drive_enabled  BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN vault_enabled  BOOLEAN NOT NULL DEFAULT false,
    ADD COLUMN drive_quota_mb INTEGER NOT NULL DEFAULT 2048 CHECK (drive_quota_mb BETWEEN 0 AND 10000000);

CREATE TABLE drive_folders (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id   BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    parent_id  BIGINT REFERENCES drive_folders(id) ON DELETE CASCADE,
    name       VARCHAR(120) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX uq_drive_folders_name ON drive_folders (owner_id, coalesce(parent_id, 0), lower(name))
    WHERE deleted_at IS NULL;

CREATE TABLE drive_files (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id        BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    folder_id       BIGINT REFERENCES drive_folders(id) ON DELETE CASCADE,
    name            VARCHAR(255) NOT NULL,
    stored_filename VARCHAR(80) NOT NULL UNIQUE,
    content_type    VARCHAR(120) NOT NULL,
    size_bytes      BIGINT NOT NULL CHECK (size_bytes >= 0),
    sha256          VARCHAR(64),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX ix_drive_files_owner ON drive_files (owner_id, folder_id) WHERE deleted_at IS NULL;

CREATE TABLE drive_uploads (
    id             VARCHAR(40) PRIMARY KEY,
    owner_id       BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    folder_id      BIGINT REFERENCES drive_folders(id) ON DELETE CASCADE,
    name           VARCHAR(255) NOT NULL,
    size_bytes     BIGINT NOT NULL CHECK (size_bytes >= 0),
    received_bytes BIGINT NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE vault_entries (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id     BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title        VARCHAR(120) NOT NULL,
    website      VARCHAR(300),
    username_enc TEXT,
    password_enc TEXT,
    notes_enc    TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_vault_entries_owner ON vault_entries (owner_id);

CREATE TABLE vault_shares (
    id           BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    entry_id     BIGINT NOT NULL REFERENCES vault_entries(id) ON DELETE CASCADE,
    user_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    can_edit     BOOLEAN NOT NULL DEFAULT false,
    shared_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (entry_id, user_id)
);

CREATE TABLE vault_access_log (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    entry_id   BIGINT,              -- no foreign keys: the log is frozen and outlives deleted entries
    entry_title VARCHAR(120) NOT NULL,
    user_id    BIGINT,
    user_name  VARCHAR(120),
    action     VARCHAR(20) NOT NULL,
    detail     TEXT,
    ip_address VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_vault_access_log_time ON vault_access_log (created_at DESC);
CREATE TRIGGER trg_vault_access_log_frozen BEFORE UPDATE OR DELETE ON vault_access_log
    FOR EACH ROW EXECUTE FUNCTION forbid_modification();
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS vault_access_log;
DROP TABLE IF EXISTS vault_shares;
DROP TABLE IF EXISTS vault_entries;
DROP TABLE IF EXISTS drive_uploads;
DROP TABLE IF EXISTS drive_files;
DROP TABLE IF EXISTS drive_folders;
ALTER TABLE users DROP COLUMN IF EXISTS drive_quota_mb, DROP COLUMN IF EXISTS vault_enabled,
    DROP COLUMN IF EXISTS drive_enabled;
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
