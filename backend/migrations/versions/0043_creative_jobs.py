"""v2.46: Graphic Jobs + two-level approval + posting, for graphic designers and video editors (Boss, 5 Dec 2026).

Graphic jobs use the same tables as Video Jobs (video_jobs.kind = 'graphic' | 'video'); each job is one design/video.
- Steps: assigned -> in_progress -> submitted -> (level 1: the assignee approves) client_review
         -> (level 2: the assignee records the client's answer) verified = client approved, or back to the designer.
- Every send-back is counted: internal_rejections (assignee) and client_rejections (client).
- Jobs belong to a Marketing client (one client list). Existing Video Jobs clients move into Marketing by name.
- A client-approved job is posted from the Marketing client page (posted_on / platform / link); posting also records
  a "work done" entry (mk_items.job_id) so the monthly plan counts it.
- job_date: the day the job is for (may be in the past).
"""
import sqlalchemy as sa
from alembic import op

revision = "0043_creative_jobs"
down_revision = "0042_sales_modify_request"
branch_labels = None
depends_on = None


def upgrade() -> None:
    b = op.get_bind()
    b.execute(sa.text("""
        ALTER TABLE video_jobs DROP CONSTRAINT IF EXISTS video_jobs_status_check;
        ALTER TABLE video_jobs ADD CONSTRAINT video_jobs_status_check CHECK (status IN
            ('assigned', 'in_progress', 'submitted', 'returned', 'client_review', 'verified', 'cancelled'));
        ALTER TABLE video_jobs ALTER COLUMN status TYPE VARCHAR(14);
        ALTER TABLE video_jobs ALTER COLUMN client_id DROP NOT NULL;
        ALTER TABLE video_jobs
            ADD COLUMN kind VARCHAR(10) NOT NULL DEFAULT 'video' CHECK (kind IN ('video', 'graphic')),
            ADD COLUMN category VARCHAR(20) CHECK (category IN
                ('static_post', 'carousel', 'reel', 'thumbnail', 'festival_post', 'video', 'other')),
            ADD COLUMN mk_client_id BIGINT REFERENCES mk_clients(id) ON DELETE RESTRICT,
            ADD COLUMN job_date DATE,
            ADD COLUMN internal_rejections INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN client_rejections INTEGER NOT NULL DEFAULT 0,
            ADD COLUMN level1_at TIMESTAMPTZ,
            ADD COLUMN level1_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
            ADD COLUMN client_feedback TEXT,
            ADD COLUMN posted_on DATE,
            ADD COLUMN posted_platform VARCHAR(30),
            ADD COLUMN posted_link VARCHAR(500),
            ADD COLUMN posted_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
            ADD COLUMN posted_at TIMESTAMPTZ;
        UPDATE video_jobs SET job_date = (created_at AT TIME ZONE 'Asia/Kolkata')::date, category = 'reel',
            level1_at = verified_at, level1_by_id = verified_by_id;
        UPDATE video_jobs j SET internal_rejections =
            (SELECT count(*) FROM video_job_events e WHERE e.job_id = j.id AND e.action = 'returned');
        ALTER TABLE video_jobs ALTER COLUMN job_date SET NOT NULL;
        ALTER TABLE video_jobs ALTER COLUMN job_date SET DEFAULT CURRENT_DATE;
        CREATE INDEX ix_video_jobs_kind_date ON video_jobs (kind, job_date);
        CREATE INDEX ix_video_jobs_mk_client ON video_jobs (mk_client_id, status);
        ALTER TABLE mk_items ADD COLUMN job_id BIGINT REFERENCES video_jobs(id) ON DELETE SET NULL;
        CREATE UNIQUE INDEX uq_mk_items_job ON mk_items (job_id) WHERE job_id IS NOT NULL;
    """))
    for c in b.execute(sa.text("SELECT id, name, phone, note, created_by_id, hidden_at FROM video_clients ORDER BY id")).mappings().all():
        mk = b.execute(sa.text("SELECT id FROM mk_clients WHERE lower(name) = lower(:n)"), {"n": c["name"]}).scalar()
        if mk is None:
            mk = b.execute(sa.text(
                "INSERT INTO mk_clients (name, phone, note, is_active, created_by_id) "
                "VALUES (:name, :phone, :note, :active, :by) RETURNING id"),
                {"name": c["name"][:120], "phone": c["phone"], "note": c["note"], "active": c["hidden_at"] is None,
                 "by": c["created_by_id"]}).scalar()
        b.execute(sa.text("UPDATE video_jobs SET mk_client_id = :mk WHERE client_id = :c"), {"mk": mk, "c": c["id"]})


def downgrade() -> None:
    op.get_bind().execute(sa.text("""
        DROP INDEX IF EXISTS uq_mk_items_job; ALTER TABLE mk_items DROP COLUMN IF EXISTS job_id;
        DELETE FROM video_jobs WHERE kind = 'graphic';
        UPDATE video_jobs SET status = 'submitted' WHERE status = 'client_review';
        ALTER TABLE video_jobs DROP CONSTRAINT IF EXISTS video_jobs_status_check;
        ALTER TABLE video_jobs ADD CONSTRAINT video_jobs_status_check CHECK (status IN
            ('assigned', 'in_progress', 'submitted', 'returned', 'verified', 'cancelled'));
        ALTER TABLE video_jobs DROP COLUMN kind, DROP COLUMN category, DROP COLUMN mk_client_id, DROP COLUMN job_date,
            DROP COLUMN internal_rejections, DROP COLUMN client_rejections, DROP COLUMN level1_at,
            DROP COLUMN level1_by_id, DROP COLUMN client_feedback, DROP COLUMN posted_on, DROP COLUMN posted_platform,
            DROP COLUMN posted_link, DROP COLUMN posted_by_id, DROP COLUMN posted_at;
    """))
