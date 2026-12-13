"""v2.38: the Boss's private Expenses section (agreed with the Boss, 2 Dec 2026).

Revision ID: 0037_expenses
Revises: 0036_pay_later
Create Date: 2026-12-02

- fin_accounts: money accounts (starts with "Cash"; the Boss adds banks later). Balance = opening + income + transfers
  in - expenses - transfers out.
- fin_categories: the Boss's own categories (none to start with).
- fin_parties: optional ledgers for parties / persons. Balance = what you owe them (+) or they owe you (-):
  opening + bills from them + money received from them - payments to them - charges to them.
- fin_entries: expense / income / transfer / bill (you owe them) / charge (they owe you).
Only the Boss can see or change any of it.
No percent sign in this SQL (the driver treats it as a placeholder).
"""
from alembic import op

revision = "0037_expenses"
down_revision = "0036_pay_later"
branch_labels = None
depends_on = None

UPGRADE_SQL = """
CREATE TABLE fin_accounts (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            VARCHAR(80) NOT NULL,
    kind            VARCHAR(10) NOT NULL DEFAULT 'bank' CHECK (kind IN ('cash', 'bank', 'other')),
    opening_balance NUMERIC(14, 2) NOT NULL DEFAULT 0,
    note            VARCHAR(300),
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_fin_accounts_name ON fin_accounts (lower(name));
INSERT INTO fin_accounts (name, kind) VALUES ('Cash', 'cash');

CREATE TABLE fin_categories (
    id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name       VARCHAR(80) NOT NULL,
    kind       VARCHAR(8) NOT NULL DEFAULT 'expense' CHECK (kind IN ('expense', 'income', 'both')),
    is_active  BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_fin_categories_name ON fin_categories (lower(name));

CREATE TABLE fin_parties (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            VARCHAR(120) NOT NULL,
    phone           VARCHAR(20),
    note            VARCHAR(300),
    opening_balance NUMERIC(14, 2) NOT NULL DEFAULT 0,
    is_active       BOOLEAN NOT NULL DEFAULT true,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_fin_parties_name ON fin_parties (lower(name));

CREATE TABLE fin_entries (
    id              BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    kind            VARCHAR(8) NOT NULL CHECK (kind IN ('expense', 'income', 'transfer', 'bill', 'charge')),
    entry_date      DATE NOT NULL,
    amount          NUMERIC(14, 2) NOT NULL CHECK (amount > 0),
    account_id      BIGINT REFERENCES fin_accounts(id) ON DELETE RESTRICT,
    to_account_id   BIGINT REFERENCES fin_accounts(id) ON DELETE RESTRICT,
    category_id     BIGINT REFERENCES fin_categories(id) ON DELETE SET NULL,
    party_id        BIGINT REFERENCES fin_parties(id) ON DELETE RESTRICT,
    note            VARCHAR(500),
    file_name       VARCHAR(255),
    file_stored     VARCHAR(80),
    file_type       VARCHAR(120),
    created_by_id   BIGINT REFERENCES users(id) ON DELETE SET NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (kind NOT IN ('expense', 'income') OR account_id IS NOT NULL),
    CHECK (kind <> 'transfer' OR (account_id IS NOT NULL AND to_account_id IS NOT NULL AND account_id <> to_account_id)),
    CHECK (kind NOT IN ('bill', 'charge') OR (party_id IS NOT NULL AND account_id IS NULL))
);
CREATE INDEX ix_fin_entries_date ON fin_entries (entry_date);
CREATE INDEX ix_fin_entries_account ON fin_entries (account_id);
CREATE INDEX ix_fin_entries_party ON fin_entries (party_id);
"""


def upgrade() -> None:
    assert "%" not in UPGRADE_SQL
    op.get_bind().exec_driver_sql(UPGRADE_SQL)


def downgrade() -> None:
    op.get_bind().exec_driver_sql(
        "DROP TABLE IF EXISTS fin_entries; DROP TABLE IF EXISTS fin_parties; "
        "DROP TABLE IF EXISTS fin_categories; DROP TABLE IF EXISTS fin_accounts;")
