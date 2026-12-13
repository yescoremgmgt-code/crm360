"""Sales orders Phase O3: plate, printing & paper, lamination, creasing, die cutting, pocklet & clipping."""
import pytest

from tests.conftest import make_user
from tests.test_orders import _client, _order, people  # noqa: F401  (fixture)


@pytest.fixture
def prod_team(db, people):
    def mk(username, roles):
        u = make_user(db, username)
        u.work_roles = roles
        db.commit()
        return u
    return {
        "printer": people["printer"],  # printing
        "paper": mk("paper.one", ["paper"]),
        "finisher": mk("finish.one", ["lamination", "creasing_diecut", "pocklet_clipping"]),
        "packer": mk("pack.one", ["packaging_incharge"]),
    }


def _at_plate(db, people, **order):
    from app.models import SalesOrder

    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(submit=True, **order)).json()
    m = _client("lallan.kumar")
    m.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id})
    row = db.get(SalesOrder, o["id"])
    row.stage, row.stage_status = "plate", "pending"
    db.commit()
    return o["id"], m


def _vendor(m, name, services):
    r = m.post("/api/vendors", json={"name": name, "services": services, "phone": "9876500000", "contact_person": "Owner"})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_full_production_flow(db, people, prod_team):
    oid, lallan = _at_plate(db, people, lamination="Matt", file_options=["left_pocket", "clip"])
    printer, paper, fin = _client("printer.one"), _client("paper.one"), _client("finish.one")
    v_print = _vendor(lallan, "Shree Offset", ["printing"])
    v_lam = _vendor(lallan, "Sharma Lamination", ["lamination"])
    v_crease = _vendor(lallan, "Gupta Creasing", ["creasing", "die_cutting"])

    # Production staff see the order once it reaches plate; printing can't act until the plate is sent.
    assert printer.get(f"/api/orders/{oid}").status_code == 200
    assert printer.post(f"/api/orders/{oid}/plate", json={"status": "sent"}).status_code == 403
    assert lallan.post(f"/api/orders/{oid}/plate", json={"status": "in_process"}).json()["stage"] == "plate"
    assert lallan.post(f"/api/orders/{oid}/plate", json={"status": "pending"}).status_code == 400  # no going back
    o = lallan.post(f"/api/orders/{oid}/plate", json={"status": "sent", "remarks": "4 plates"}).json()
    assert o["stage"] == "production"

    ov = printer.get(f"/api/orders/{oid}/production").json()
    keys = {p["process"]: p for p in ov["processes"]}
    assert list(keys) == ["printing", "paper", "lamination", "creasing", "die_cutting", "pocklet_clipping"]
    assert keys["lamination"]["details"]["lamination_type"] == "Matt"
    assert keys["pocklet_clipping"]["status"] == "pending"

    url = f"/api/orders/{oid}/processes"
    # Each department only its own process.
    assert paper.post(f"{url}/printing", json={"status": "vendor_assigned", "vendor_id": v_print}).status_code == 403
    # Vendor must offer the service; status needs its fields.
    assert printer.post(f"{url}/printing", json={"status": "vendor_assigned", "vendor_id": v_lam}).status_code == 400
    assert printer.post(f"{url}/printing", json={"status": "vendor_assigned"}).status_code == 400
    assert printer.post(f"{url}/printing", json={"status": "vendor_assigned", "vendor_id": v_print}).status_code == 200
    # Lamination can be planned but not started before printing is complete.
    assert fin.post(f"{url}/lamination", json={"status": "vendor_assigned", "vendor_id": v_lam}).status_code == 200
    r = fin.post(f"{url}/lamination", json={"status": "sent", "quantity_sent": 1000})
    assert r.status_code == 400 and "Printing" in r.text

    assert printer.post(f"{url}/printing", json={"status": "in_progress"}).status_code == 200
    r = printer.post(f"{url}/printing", json={"status": "completed", "quantity_done": 1020})
    assert r.status_code == 200
    printed = next(p for p in r.json()["processes"] if p["process"] == "printing")
    assert printed["completed_on"] and printed["vendor_name"] == "Shree Offset"

    # Paper: shortage needs a remark; can go back to arranged; received needs quantity.
    assert paper.post(f"{url}/paper", json={"status": "shortage"}).status_code == 400
    assert paper.post(f"{url}/paper", json={"status": "shortage", "remarks": "Only 6 reams in stock"}).status_code == 200
    assert paper.post(f"{url}/paper", json={"status": "arranged", "details": {"arranged_qty": "8 reams"}}).status_code == 200
    assert paper.post(f"{url}/paper", json={"status": "received", "quantity_received": 1100}).status_code == 200

    fin.post(f"{url}/lamination", json={"status": "sent", "quantity_sent": 1020})
    fin.post(f"{url}/lamination", json={"status": "received", "quantity_received": 1015})
    # Creasing not needed → die cutting opens directly.
    assert fin.post(f"{url}/creasing/skip", json={"reason": "Plain cover, no crease"}).status_code == 200
    fin.post(f"{url}/die_cutting", json={"status": "sent", "vendor_id": v_crease, "quantity_sent": 1015})
    fin.post(f"{url}/die_cutting", json={"status": "received", "quantity_received": 1010})
    r = fin.post(f"{url}/pocklet_clipping", json={"status": "in_progress", "assigned_to": "Pocklet table 2"})
    assert r.status_code == 200
    assert fin.post(f"{url}/pocklet_clipping", json={"status": "completed", "quantity_done": 1000,
                                                    "quantity_rejected": 2000}).status_code == 400
    fin.post(f"{url}/pocklet_clipping", json={"status": "completed", "quantity_done": 1005, "quantity_rejected": 5})

    o = lallan.get(f"/api/orders/{oid}").json()
    assert o["stage"] == "packaging"
    items = _client("pack.one").get("/api/notifications").json()
    items = items["items"] if isinstance(items, dict) else items
    assert any(n["type"] == "order.packaging" for n in items)

    ev = lallan.get(f"/api/orders/{oid}/events").json()
    proc = [e for e in ev if e["action"] == "order.process"]
    assert any(c["label"] == "Vendor" and c["new"] == "Shree Offset" for e in proc for c in e["changes"])
    assert any(e["action"] == "order.production_done" for e in ev)


def test_auto_skip_and_queue(db, people, prod_team):
    oid, lallan = _at_plate(db, people, lamination=None, file_options=[])
    lallan.post(f"/api/orders/{oid}/plate", json={"status": "sent"})
    ov = lallan.get(f"/api/orders/{oid}/production").json()
    st = {p["process"]: p["status"] for p in ov["processes"]}
    assert st["lamination"] == "not_required" and st["pocklet_clipping"] == "not_required"
    q = _client("printer.one").get("/api/orders", params={"scope": "queue"}).json()
    assert [x["id"] for x in q["items"]] == [oid]
    assert _client("sales.two").get(f"/api/orders/{oid}").status_code == 404
    # Printing can't be skipped.
    assert _client("printer.one").post(f"/api/orders/{oid}/processes/printing/skip", json={"reason": "no"}).status_code == 400
