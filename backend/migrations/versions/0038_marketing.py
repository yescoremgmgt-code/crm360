"""v2.39: digital marketing deliverables (YCE Network), agreed with the Boss, 2 Dec 2026.

Revision ID: 0038_marketing
Revises: 0037_expenses
Create Date: 2026-12-02

- users.marketing_enabled: the Boss ticks it on the Feature access page.
- mk_clients: the marketing client list, each with an assigned person (who sees only their own clients; the Boss sees all).
- mk_plans: what the client gets per month (posts, reels, platforms, SEO scope + keywords, blogs, shoots). A plan applies
  from its month until a newer plan starts, so old months keep their old plan.
- mk_items: each deliverable done (post / reel / blog / shoot / SEO work) with date, platform, link, note.
- mk_campaigns + mk_campaign_metrics: ad campaigns (Meta / Google) per month — budget, amount spent (typed here, not from
  Ad Accounts), objective, and any number of results with their own target (leads, messages, website visits, …).
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0038_marketing"
down_revision = "0037_expenses"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
ALTER TABLE users ADD COLUMN marketing_enabled BOOLEAN NOT NULL DEFAULT false;

CREATE TABLE mk_clients (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name           VARCHAR(120) NOT NULL,
    phone          VARCHAR(20),
    business       VARCHAR(160),
    city           VARCHAR(80),
    assigned_to_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    note           VARCHAR(500),
    is_active      BOOLEAN NOT NULL DEFAULT true,
    created_by_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_mk_clients_name ON mk_clients (lower(name));

CREATE TABLE mk_plans (
    id             BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id      BIGINT NOT NULL REFERENCES mk_clients(id) ON DELETE CASCADE,
    effective_from DATE NOT NULL,
    posts          INTEGER NOT NULL DEFAULT 0 CHECK (posts >= 0),
    reels          INTEGER NOT NULL DEFAULT 0 CHECK (reels >= 0),
    blogs          INTEGER NOT NULL DEFAULT 0 CHECK (blogs >= 0),
    shoots         INTEGER NOT NULL DEFAULT 0 CHECK (shoots >= 0),
    platforms      TEXT[] NOT NULL DEFAULT '{}',
    seo_scope      VARCHAR(8) NOT NULL DEFAULT 'none' CHECK (seo_scope IN ('none', 'gmb', 'website', 'both')),
    keywords       TEXT[] NOT NULL DEFAULT '{}',
    ads_platforms  TEXT[] NOT NULL DEFAULT '{}',
    note           VARCHAR(1000),
    created_by_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (client_id, effective_from)
);

CREATE TABLE mk_items (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id   BIGINT NOT NULL REFERENCES mk_clients(id) ON DELETE CASCADE,
    month       DATE NOT NULL,
    kind        VARCHAR(8) NOT NULL CHECK (kind IN ('post', 'reel', 'blog', 'shoot', 'seo')),
    done_on     DATE NOT NULL,
    platform    VARCHAR(30),
    title       VARCHAR(200),
    link        VARCHAR(500),
    note        VARCHAR(1000),
    done_by_id  BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_mk_items_client_month ON mk_items (client_id, month);

CREATE TABLE mk_campaigns (
    id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    client_id     BIGINT NOT NULL REFERENCES mk_clients(id) ON DELETE CASCADE,
    month         DATE NOT NULL,
    platform      VARCHAR(10) NOT NULL CHECK (platform IN ('meta', 'google')),
    name          VARCHAR(160) NOT NULL,
    objective     VARCHAR(160),
    budget        NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (budget >= 0),
    spent         NUMERIC(14, 2) NOT NULL DEFAULT 0 CHECK (spent >= 0),
    start_date    DATE,
    end_date      DATE,
    note          VARCHAR(1000),
    created_by_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_mk_campaigns_client_month ON mk_campaigns (client_id, month);

CREATE TABLE mk_campaign_metrics (
    id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    campaign_id BIGINT NOT NULL REFERENCES mk_campaigns(id) ON DELETE CASCADE,
    metric      VARCHAR(60) NOT NULL,
    target      NUMERIC(14, 2),
    achieved    NUMERIC(14, 2) NOT NULL DEFAULT 0,
    position    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_mk_metrics_campaign ON mk_campaign_metrics (campaign_id, position);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP TABLE IF EXISTS mk_campaign_metrics; DROP TABLE IF EXISTS mk_campaigns; DROP TABLE IF EXISTS mk_items; "
        "DROP TABLE IF EXISTS mk_plans; DROP TABLE IF EXISTS mk_clients; "
        "ALTER TABLE users DROP COLUMN IF EXISTS marketing_enabled;")
