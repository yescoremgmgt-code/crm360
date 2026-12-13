"""v2.44: Ad Accounts merged into Marketing (Boss, 3 Dec 2026).

Each marketing client gets a funds account (the old Ad Accounts ledger): payments received add, ad spend and our fee
subtract. Campaign "funds consumed" is deducted automatically (one ledger entry per campaign). Alert when the balance
falls below an amount set per client.

- ad_clients.mk_client_id   : the marketing client this funds account belongs to (one each)
- ad_clients.alert_below    : warn the Boss + the Ads person when the balance drops below this (default 0)
- ad_clients.alert_sent     : so the alert goes once per drop, not on every entry
- ad_entries.mk_campaign_id : the campaign an automatic ad-spend entry came from
Every existing Ad Accounts client is attached to the marketing client with the same name, or a new marketing client is
made for it; its Ad Accounts person becomes the Ads handler; people who had Ad Accounts access get Marketing access.
"""
import sqlalchemy as sa
from alembic import op

revision = "0041_marketing_funds"
down_revision = "0040_product_list"
branch_labels = None
depends_on = None

AREAS = ("social", "ads", "seo", "blogs", "shoots")


def upgrade() -> None:
    b = op.get_bind()
    b.execute(sa.text("""
        ALTER TABLE ad_clients ADD COLUMN mk_client_id BIGINT REFERENCES mk_clients(id) ON DELETE SET NULL;
        ALTER TABLE ad_clients ADD COLUMN alert_below NUMERIC(14, 2) NOT NULL DEFAULT 0;
        ALTER TABLE ad_clients ADD COLUMN alert_sent BOOLEAN NOT NULL DEFAULT FALSE;
        CREATE UNIQUE INDEX uq_ad_clients_mk ON ad_clients (mk_client_id) WHERE mk_client_id IS NOT NULL;
        ALTER TABLE ad_entries ADD COLUMN mk_campaign_id BIGINT REFERENCES mk_campaigns(id) ON DELETE SET NULL;
        CREATE UNIQUE INDEX uq_ad_entries_campaign ON ad_entries (mk_campaign_id)
            WHERE mk_campaign_id IS NOT NULL AND deleted_at IS NULL;
        UPDATE users SET marketing_enabled = TRUE WHERE ads_enabled = TRUE;
    """))
    rows = b.execute(sa.text("SELECT id, name, business_name, phone, city, notes, is_active, handled_by_id, created_by_id "
                             "FROM ad_clients ORDER BY id")).mappings().all()
    for a in rows:
        mk = b.execute(sa.text("SELECT c.id FROM mk_clients c WHERE lower(c.name) = lower(:n) AND NOT EXISTS "
                               "(SELECT 1 FROM ad_clients x WHERE x.mk_client_id = c.id)"), {"n": a["name"]}).scalar()
        if mk is None:
            name = a["name"]
            taken = lambda n: b.execute(sa.text("SELECT 1 FROM mk_clients WHERE lower(name) = lower(:n)"), {"n": n}).scalar()  # noqa: E731
            if taken(name) and a["business_name"]:
                name = f"{a['name']} ({a['business_name']})"[:120]
            k = 2
            base = name
            while taken(name):
                name, k = f"{base[:110]} #{k}", k + 1
            mk = b.execute(sa.text(
                "INSERT INTO mk_clients (name, phone, business, city, note, is_active, created_by_id) "
                "VALUES (:name, :phone, :business, :city, :note, :active, :by) RETURNING id"),
                {"name": name[:120], "phone": (a["phone"] or "")[:20] or None, "business": a["business_name"],
                 "city": a["city"], "note": (a["notes"] or "")[:500] or None, "active": a["is_active"],
                 "by": a["created_by_id"]}).scalar()
        b.execute(sa.text("UPDATE ad_clients SET mk_client_id = :mk WHERE id = :id"), {"mk": mk, "id": a["id"]})
        if a["handled_by_id"]:
            b.execute(sa.text("INSERT INTO mk_client_handlers (client_id, area, user_id) VALUES (:c, 'ads', :u) "
                              "ON CONFLICT (client_id, area) DO NOTHING"), {"c": mk, "u": a["handled_by_id"]})
            b.execute(sa.text("UPDATE users SET marketing_enabled = TRUE WHERE id = :u"), {"u": a["handled_by_id"]})


def downgrade() -> None:
    op.get_bind().execute(sa.text("""
        DROP INDEX IF EXISTS uq_ad_entries_campaign; ALTER TABLE ad_entries DROP COLUMN IF EXISTS mk_campaign_id;
        DROP INDEX IF EXISTS uq_ad_clients_mk;
        ALTER TABLE ad_clients DROP COLUMN IF EXISTS alert_sent, DROP COLUMN IF EXISTS alert_below,
            DROP COLUMN IF EXISTS mk_client_id;
    """))
