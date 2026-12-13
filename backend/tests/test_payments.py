"""v2.9: payment proofs — advance before submit, 2nd before plate, final before dispatch; Boss / Accounts verify."""
import io

import pytest

from tests.test_orders import _client, _order, people  # noqa: F401  (fixture)

pytestmark = pytest.mark.payment_gates
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _pay(c, order_id, amount, mode="upi"):
    return c.post(f"/api/orders/{order_id}/payments",
                  data={"amount": str(amount), "mode": mode, "paid_on": "2026-11-18", "reference": "UTR1"},
                  files={"file": ("proof.png", io.BytesIO(PNG), "image/png")})


def test_advance_needed_to_submit_and_verified_to_approve(db, people):
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(amount_total="13000")).json()
    r = s.post(f"/api/orders/{o['id']}/submit")
    assert r.status_code == 400 and "advance payment proof" in r.json()["error"]["message"]

    r = _pay(s, o["id"], 2000)
    assert r.status_code == 200, r.text
    pay = r.json()
    assert pay["checkpoints"]["advance"] == {"attached": True, "verified": False}
    assert s.post(f"/api/orders/{o['id']}/submit").status_code == 200

    m = _client("satish")
    r = m.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id})
    assert r.status_code == 400 and "verified" in r.json()["error"]["message"]

    pid = pay["items"][0]["id"]
    assert s.post(f"/api/payments/{pid}/check", json={"verify": True}).status_code == 403  # salesperson can't verify
    boss = _client("boss")
    assert boss.post(f"/api/payments/{pid}/check", json={"verify": True}).json()["checkpoints"]["advance"]["verified"]
    assert boss.post(f"/api/payments/{pid}/check", json={"verify": True}).status_code == 400  # already checked
    assert m.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id}).status_code == 200

    # More than the balance is refused; a proof file can't be deleted.
    assert _pay(s, o["id"], 20000).status_code == 400


def test_full_payment_upfront_passes_everything(db, people):
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(amount_total="5000")).json()
    pay = _pay(s, o["id"], 5000).json()
    _client("boss").post(f"/api/payments/{pay['items'][0]['id']}/check", json={"verify": True})
    summary = s.get(f"/api/orders/{o['id']}/payments").json()
    assert all(v["verified"] for v in summary["checkpoints"].values())
    assert float(summary["balance"]) == 0
