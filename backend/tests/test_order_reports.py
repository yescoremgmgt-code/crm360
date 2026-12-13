"""Sales orders Phase O5: stage times, delay alerts, pipeline, reports and exports."""
from datetime import date, datetime, timedelta, timezone

from tests.conftest import make_user
from tests.test_orders import _client, _order, people  # noqa: F401  (fixture)


def _submitted(people):
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(submit=True)).json()
    return o["id"]


def test_stage_times_recorded_by_database(db, people):
    from sqlalchemy import select

    from app.models import OrderStageTime, SalesOrder

    oid = _submitted(people)
    _client("lallan.kumar").post(f"/api/orders/{oid}/approve", json={"designer_id": people["designer"].id})
    stays = db.scalars(select(OrderStageTime).where(OrderStageTime.order_id == oid).order_by(OrderStageTime.id)).all()
    assert [s.stage for s in stays] == ["sales", "management", "design"]
    assert stays[0].left_at and stays[1].left_at and stays[2].left_at is None
    assert db.get(SalesOrder, oid).stage_entered_at == stays[2].entered_at


def test_delay_alert_once_and_pipeline(db, people):
    from app.models import Notification, SalesOrder
    from app.services.order_reports import watch_delays

    oid = _submitted(people)
    row = db.get(SalesOrder, oid)
    row.stage_entered_at = datetime.now(timezone.utc) - timedelta(hours=5)  # management target is 4 h
    db.commit()
    assert watch_delays(db) == 1
    db.commit()
    assert watch_delays(db) == 0  # only once per stage
    titles = [n.title for n in db.query(Notification).all()]
    assert any(t.startswith("Delayed in Management Review") for t in titles)

    satish = _client("satish")
    board = satish.get("/api/orders/pipeline").json()
    col = next(c for c in board["columns"] if c["stage"] == "management")
    assert col["orders"][0]["delayed"] is True and board["delayed"] == 1
    # Plain staff can't see the board or reports.
    assert _client("sales.two").get("/api/orders/pipeline").status_code == 403


def test_reports_and_exports(db, people):
    _submitted(people)
    boss = _client("boss")
    today = date.today().isoformat()
    r = boss.get(f"/api/orders/reports?start={today}&end={today}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["summary"]["submitted"] == 1 and body["salespeople"][0]["submitted"] == 1
    x = boss.get(f"/api/orders/reports/export?start={today}&end={today}&format=xlsx")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    c = boss.get(f"/api/orders/reports/export?start={today}&end={today}&format=csv&section=salespeople")
    assert c.status_code == 200 and "Salesperson" in c.text


def test_targets_boss_only(db, people):
    boss = _client("boss")
    assert boss.put("/api/settings/order-targets", json={"hours": {"management": 2}}).json()["hours"]["management"] == 2
    assert boss.put("/api/settings/order-targets", json={"hours": {"nope": 2}}).status_code == 400
    assert _client("satish").put("/api/settings/order-targets", json={"hours": {"management": 9}}).status_code == 403
