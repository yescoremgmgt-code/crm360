"""Sales orders Phase O4: packaging, bill matching, dispatch approval gate, dispatch and delivery."""
import pytest

from tests.conftest import make_user
from tests.test_orders import _client, _order, people  # noqa: F401  (fixture)


@pytest.fixture
def ful_team(db, people):
    def mk(username, roles):
        u = make_user(db, username)
        u.work_roles = roles
        db.commit()
        return u
    return {"packer": mk("pack.one", ["packaging_incharge"]), "dispatch": mk("dispatch.one", ["dispatch"])}


def _at_packaging(db, people, **order):
    from app.models import SalesOrder

    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(submit=True, shipping_address="Plot 4, Civil Lines", **order)).json()
    _client("lallan.kumar").post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id})
    row = db.get(SalesOrder, o["id"])
    row.stage, row.stage_status, row.packaging_status = "packaging", "pending", "pending"
    db.commit()
    return o["id"]


def test_packaging_to_delivery(db, people, ful_team):
    oid = _at_packaging(db, people)
    pack, disp, sales = _client("pack.one"), _client("dispatch.one"), _client("sales.one")

    # Dispatch team can't see the order before approval; the packer can.
    assert disp.get(f"/api/orders/{oid}").status_code == 404
    assert pack.get(f"/api/orders/{oid}").status_code == 200
    assert pack.get("/api/orders?scope=queue").json()["total"] == 1

    url = f"/api/orders/{oid}"
    assert pack.post(f"{url}/packaging", json={"status": "in_progress"}).status_code == 200
    assert pack.post(f"{url}/packaging", json={"status": "quantity_verification"}).status_code == 400
    assert pack.post(f"{url}/packaging", json={"status": "quantity_verification", "packed_quantity": 1000,
                                               "damaged_quantity": 4}).status_code == 200
    assert pack.post(f"{url}/packaging", json={"status": "in_progress"}).status_code == 400  # no going back
    r = pack.post(f"{url}/packaging", json={"status": "bill_matching", "bill_number": "YCE/245",
                                           "bill_date": "2026-11-14", "billed_quantity": 980})
    assert r.status_code == 200 and r.json()["packaging"]["bill_matched"] is False
    # Bill mismatch blocks completion.
    r = pack.post(f"{url}/packaging", json={"status": "completed", "spec_check_ok": True, "condition_ok": True,
                                           "packages_count": 20})
    assert r.status_code == 400 and "does not match" in r.text
    r = pack.post(f"{url}/packaging", json={"status": "completed", "billed_quantity": 1000, "spec_check_ok": True,
                                           "condition_ok": True, "packages_count": 20})
    assert r.status_code == 200
    o = pack.get(url).json()
    assert o["stage_status"] == "awaiting_dispatch_approval" and o["can"]["approve_dispatch"]

    # Rejection needs a reason and sends it back for correction.
    assert pack.post(f"{url}/dispatch-approval", json={"approve": False}).status_code == 400
    r = pack.post(f"{url}/dispatch-approval", json={"approve": False, "reason": "Two cartons not sealed"})
    assert r.json()["approval"]["rejections"] == 1
    assert pack.get(url).json()["stage_status"] == "correction_required"
    assert disp.get(url).status_code == 404
    assert pack.post(f"{url}/packaging", json={"status": "completed"}).status_code == 200
    r = pack.post(f"{url}/dispatch-approval", json={"approve": True})
    assert r.status_code == 200 and r.json()["dispatch"]["delivery_address"] == "Plot 4, Civil Lines"

    # Now the dispatch team sees it and only they can dispatch.
    o = disp.get(url).json()
    assert o["stage"] == "dispatch" and o["can"]["dispatch"]
    assert pack.post(f"{url}/dispatch", json={"status": "dispatched"}).status_code == 403
    assert disp.post(f"{url}/dispatch", json={"status": "dispatched", "transporter": "VRL"}).status_code == 400
    r = disp.post(f"{url}/dispatch", json={"status": "dispatched", "transporter": "VRL Logistics",
                                          "lr_number": "LR-88812", "vehicle_number": "PB10 AB 1234"})
    assert r.status_code == 200 and r.json()["dispatch"]["dispatch_date"]
    assert disp.post(f"{url}/dispatch", json={"status": "in_transit"}).status_code == 200
    assert disp.post(f"{url}/dispatch", json={"status": "delivered"}).status_code == 400  # needs receiver
    assert disp.post(f"{url}/dispatch", json={"status": "delivered", "received_by": "Store keeper"}).status_code == 200

    o = sales.get(url).json()
    assert o["stage"] == "completed" and o["status_label"] == "Order Completed"
    actions = [e["action"] for e in sales.get(f"{url}/events").json()]
    for a in ("order.packaging", "order.dispatch_rejected", "order.dispatch_approved", "order.dispatch_update"):
        assert a in actions
    titles = [n["title"] for n in sales.get("/api/notifications").json()["items"]]
    assert any(t.startswith("Dispatched") for t in titles) and any(t.startswith("Delivered") for t in titles)


def test_database_refuses_unapproved_dispatch(db, people, ful_team):
    from sqlalchemy.exc import IntegrityError

    from app.models import SalesOrder

    oid = _at_packaging(db, people)
    row = db.get(SalesOrder, oid)
    row.dispatch_status = "dispatched"
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
