"""v2.7: GST bills, design previews and the vendors / designers boards."""
from tests.conftest import login, make_user  # noqa: F401
from tests.test_order_production import _at_plate, _vendor
from tests.test_orders import _client, people  # noqa: F401  (fixture)

PROFILE = {"legal_name": "YCE Industries Private Limited", "trade_name": "Yes Print",
           "address": "SCO 1213, Sai Market, Dhakoli, Zirakpur", "state_code": "03", "gstin": "03AABCY1234F1Z5",
           "invoice_prefix": "YP", "default_hsn": "4820", "default_gst": 18}
ITEMS = [{"description": "File covers", "hsn": "4820", "quantity": 1000, "unit": "pcs", "rate": "12.50", "gst_rate": 18}]


def _boss():
    return _client("boss")


def test_bill_needs_profile_then_gst_split_and_numbering(db, people):
    order_id, _ = _at_plate(db, people)
    s = _client("sales.one")
    body = {"business": "yes_print", "order_id": order_id, "customer_name": "Dr. Mehta",
            "customer_gstin": "03AAACM1234A1Z1", "items": ITEMS}
    r = s.post("/api/bills", json=body)
    assert r.status_code == 400 and "Billing businesses" in r.json()["error"]["message"]

    assert _client("sales.one").put("/api/bills/settings/yes_print", json=PROFILE).status_code in (401, 403)
    boss = _boss()
    assert boss.put("/api/bills/settings/yes_print", json=PROFILE).status_code == 200

    r = s.post("/api/bills", json=body)
    assert r.status_code == 200, r.text
    bill = s.get(f"/api/bills/{r.json()['id']}").json()
    assert bill["invoice_no"].startswith("YP/") and bill["invoice_no"].endswith("/0001")
    assert bill["supply_type"] == "intra" and float(bill["cgst_total"]) == 1125.0 and float(bill["igst_total"]) == 0
    assert float(bill["grand_total"]) == 14750 and "Fourteen Thousand" in bill["amount_in_words"]
    # One live bill per order; packaging bill matching is filled.
    assert s.post("/api/bills", json=body).status_code == 400
    o = s.get(f"/api/orders/{order_id}").json()
    assert o["can"]["make_bill"] is True

    # Another state → IGST; numbers continue.
    r2 = s.post("/api/bills", json={**body, "order_id": None, "customer_gstin": None, "customer_state": "Delhi"})
    assert r2.status_code == 200, r2.text
    b2 = s.get(f"/api/bills/{r2.json()['id']}").json()
    assert b2["supply_type"] == "inter" and float(b2["igst_total"]) == 2250.0 and b2["invoice_no"].endswith("/0002")

    # Only management / Boss cancel, with a reason; then the order can be billed again.
    assert s.post(f"/api/bills/{bill['id']}/cancel", json={"reason": "Wrong rate"}).status_code == 403
    m = _client("lallan.kumar")
    assert m.post(f"/api/bills/{bill['id']}/cancel", json={"reason": "Wrong rate entered"}).json()["status"] == "cancelled"
    assert s.post("/api/bills", json=body).status_code == 200

    # Others can't see a salesperson's bills.
    assert _client("sales.two").get(f"/api/bills/{bill['id']}").status_code == 404
    assert _client("designer.one").post("/api/bills", json=body).status_code == 403


def test_boards_and_design_rules(db, people):
    order_id, m = _at_plate(db, people)
    assert _client("sales.one").get("/api/boards/vendors").status_code == 403
    v = m.get("/api/boards/vendors")
    assert v.status_code == 200 and "totals" in v.json()
    d = m.get("/api/boards/designers").json()
    assert any(row["name"] for row in d["designers"])
    # Plate-step orders show in Lallan Sir's review box; the designer sees plate progress of their own order.
    assert any(c["order_id"] == order_id for c in m.get("/api/orders/design-reviews").json())
    plate = _client("designer.one").get("/api/orders/my-plate").json()
    assert [p["order_id"] for p in plate] == [order_id] and plate[0]["plate_label"] == "Pending"
    assert _client("sales.two").get("/api/orders/my-plate").json() == []
    # No design sent in this shortcut → the preview says so.
    assert _client("sales.one").get(f"/api/orders/{order_id}/design/preview").status_code == 404
    _vendor(m, "Sharma Plates", ["plate"])
