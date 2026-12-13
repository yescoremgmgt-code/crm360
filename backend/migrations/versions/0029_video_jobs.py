"""v2.31: Video Jobs for the new Video Editor work role.

Revision ID: 0029_video_jobs
Revises: 0028_chat_groups
Create Date: 2026-11-29

- video_clients: the Video Jobs client list. Video editors, job givers and the Boss add clients; jobs sit under them.
- video_jobs: one editing job. giver_id = the person who checks and verifies it (the Boss or someone allowed to assign
  tasks). A video editor may create a job for himself; it still goes to a giver for checking.
  status: assigned -> in_progress -> submitted -> verified, or returned (sent back) -> in_progress again; cancelled.
- video_job_files: reference files (from the giver) and output files (from the editor), stored in storage\\video_jobs,
  NOT in anyone's My Drive. Up to 5 GB each, uploaded in pieces (resumable).
- video_job_uploads: a file still arriving in pieces.
- video_job_events: history and comments.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0029_video_jobs"
down_revision = "0028_chat_groups"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE video_clients (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(120) NOT NULL,
    phone         VARCHAR(20),
    note          VARCHAR(300),
    created_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    hidden_at     TIMESTAMPTZ
);
CREATE UNIQUE INDEX uq_video_clients_name ON video_clients (lower(name));

CREATE TABLE video_jobs (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id      BIGINT NOT NULL REFERENCES video_clients(id) ON DELETE RESTRICT,
    title          VARCHAR(160) NOT NULL,
    instructions   TEXT,
    editor_id      BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    giver_id       BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_by_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    status         VARCHAR(12) NOT NULL DEFAULT 'assigned'
                   CHECK (status IN ('assigned', 'in_progress', 'submitted', 'returned', 'verified', 'cancelled')),
    due_date       DATE,
    submitted_at   TIMESTAMPTZ,
    verified_at    TIMESTAMPTZ,
    verified_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    return_note    VARCHAR(1000),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_video_jobs_editor ON video_jobs (editor_id, status);
CREATE INDEX ix_video_jobs_giver ON video_jobs (giver_id, status);
CREATE INDEX ix_video_jobs_client ON video_jobs (client_id);

CREATE TABLE video_job_files (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id          BIGINT NOT NULL REFERENCES video_jobs(id) ON DELETE CASCADE,
    kind            VARCHAR(10) NOT NULL CHECK (kind IN ('reference', 'output')),
    name            VARCHAR(255) NOT NULL,
    stored_filename VARCHAR(80) NOT NULL UNIQUE,
    content_type    VARCHAR(120) NOT NULL,
    size_bytes      BIGINT NOT NULL,
    sha256          VARCHAR(64),
    uploaded_by_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at      TIMESTAMPTZ
);
CREATE INDEX ix_video_job_files_job ON video_job_files (job_id);

CREATE TABLE video_job_uploads (
    id             VARCHAR(40) PRIMARY KEY,
    job_id         BIGINT NOT NULL REFERENCES video_jobs(id) ON DELETE CASCADE,
    user_id        BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind           VARCHAR(10) NOT NULL CHECK (kind IN ('reference', 'output')),
    name           VARCHAR(255) NOT NULL,
    size_bytes     BIGINT NOT NULL,
    received_bytes BIGINT NOT NULL DEFAULT 0,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE video_job_events (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id     BIGINT NOT NULL REFERENCES video_jobs(id) ON DELETE CASCADE,
    actor_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    action     VARCHAR(30) NOT NULL,
    note       TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_video_job_events_job ON video_job_events (job_id, id);
"""

DOWNGRADE_SQL = """
DROP TABLE IF EXISTS video_job_events;
DROP TABLE IF EXISTS video_job_uploads;
DROP TABLE IF EXISTS video_job_files;
DROP TABLE IF EXISTS video_jobs;
DROP TABLE IF EXISTS video_clients;
"""

assert "%" not in UPGRADE_SQL


def upgrade() -> None:
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(DOWNGRADE_SQL)
