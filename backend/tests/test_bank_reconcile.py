"""v2.10: bank statement reading and matching (synthetic statement, same layout as the AU Bank download)."""
import io

import pytest

from tests.test_orders import _client, _order, people  # noqa: F401  (fixture)

pytestmark = pytest.mark.payment_gates
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
CSV = """STATEMENT BY PERIOD,,,,,,
Account No:,,9999990000001234-INR,,,,
,,,,,,
Trans Date,Value Date,Description/Narration,Chq./Ref.No.,Debit(Dr.) INR,Credit(Cr.) INR,Balance INR
{d},{d},UPI/CR/632340362078/YCE INDUSTRIES/AUBL/9999990000001234/PAID VIA PAYTM,632340362078,-,"2,000.00","12,000.00"
{d},{d},UPI/CR/668901562038/YCE INDUSTRIES/AUBL/9999990000001234/PAID VIA WHATSAPP,668901562038,-,500.00,"12,500.00"
,,,Total,0.00,"2,500.00",
"""


def test_statement_confirms_matching_payment(db, people):
    from datetime import date, timedelta

    d = (date.today() - timedelta(days=1)).isoformat()
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(amount_total="10000")).json()
    r = s.post(f"/api/orders/{o['id']}/payments",
               data={"amount": "2000", "mode": "upi", "paid_on": d, "reference": "632340362078"},
               files={"file": ("proof.png", io.BytesIO(PNG), "image/png")})
    assert r.status_code == 200, r.text
    # Same reference on another order is refused.
    o2 = s.post("/api/orders", json=_order(amount_total="10000")).json()
    r2 = s.post(f"/api/orders/{o2['id']}/payments",
                data={"amount": "2000", "mode": "upi", "paid_on": d, "reference": "632340362078"},
                files={"file": ("proof.png", io.BytesIO(PNG), "image/png")})
    assert r2.status_code == 400
    assert _client("sales.one").post("/api/bank/statements", files={"file": ("s.csv", io.BytesIO(b"x"), "text/csv")}).status_code == 403

    boss = _client("boss")
    up = boss.post("/api/bank/statements", files={"file": ("s.csv", io.BytesIO(CSV.format(d=d).encode()), "text/csv")})
    assert up.status_code == 200, up.text
    res = up.json()
    assert res["statement"]["lines_read"] == 2 and len(res["matched"]) == 1
    pay = s.get(f"/api/orders/{o['id']}/payments").json()["items"][0]
    assert pay["status"] == "verified" and pay["bank_status"] == "matched" and pay["verified_by"] == "Bank statement"
    # Uploading it again adds nothing new.
    again = boss.post("/api/bank/statements", files={"file": ("s.csv", io.BytesIO(CSV.format(d=d).encode()), "text/csv")}).json()
    assert again["statement"]["lines_new"] == 0
    ov = boss.get("/api/bank/overview").json()
    assert [u["ref_no"] for u in ov["unclaimed"]] == ["668901562038"]
