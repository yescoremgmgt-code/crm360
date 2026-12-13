"""v2.8: old (backlog) orders — no call timer, no delay alerts, out of reports; amounts; PDF reading."""
from datetime import date, timedelta
from pathlib import Path

import pytest

from tests.test_orders import _client, _order, people  # noqa: F401  (fixture)

SAMPLE = Path(__file__).parent / "fixtures" / "sale_order_sample.pdf"


def test_old_order_without_phone_past_date_and_no_timer(db, people):
    s = _client("sales.one")
    past = (date.today() - timedelta(days=20)).isoformat()
    body = _order(customer_phone=None, delivery_date=past, submit=True, is_old=True, old_order_no="4245",
                  old_order_date=past, rate="13", amount_total="13000", advance="2000")
    r = s.post("/api/orders", json=body)
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["is_old"] and o["old_order_no"] == "4245" and float(o["balance"]) == 11000
    assert o["stage"] == "management"
    # The same old number can't be entered twice.
    assert s.post("/api/orders", json=body).status_code == 400
    # A normal order still needs a phone and a future delivery date.
    assert s.post("/api/orders", json=_order(customer_phone=None)).status_code == 400
    # Advance can't be more than the total.
    assert s.post("/api/orders", json=_order(amount_total="100", advance="200")).status_code == 400

    m = _client("satish")
    assert any(x["id"] == o["id"] for x in m.get("/api/orders?scope=review&old=only").json()["items"])
    assert all(x["id"] != o["id"] for x in m.get("/api/orders?scope=review&old=exclude").json()["items"])
    r = m.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id})
    assert r.status_code == 200, r.text
    assert r.json()["call_due_at"] is None  # no 30-minute timer for old orders

    # Old orders never show as delayed and stay out of the performance report.
    board = m.get("/api/orders/pipeline").json()
    cards = [c for col in board["columns"] for c in col["orders"] if c["id"] == o["id"]]
    assert cards and cards[0]["delayed"] is False and cards[0]["delivery_overdue"] is False


@pytest.mark.skipif(not SAMPLE.is_file(), reason="sample PDF not present")
def test_read_sample_pdf():
    from app.services.order_import import parse_pdf, to_order_values

    p = parse_pdf(SAMPLE.read_bytes())
    assert p["errors"] == []
    assert p["old_order_no"] == "4245" and p["order_by"] == "Nisha" and p["customer_name"] == "Vaitik Dental Care"
    v, _ = to_order_values(p)
    assert v["quantity"] == 1000 and v["lamination"] == "Gloss" and float(v["amount_total"]) == 13000
