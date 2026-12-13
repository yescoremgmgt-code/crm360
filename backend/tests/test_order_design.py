"""Sales orders Phase O2: 30-minute call, design versions, rejection limit, Lallan's permission, sales review."""
from datetime import timedelta

from tests.test_orders import _client, _order, people  # noqa: F401  (fixture)

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def _approved(people):
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(submit=True)).json()
    m = _client("lallan.kumar")
    o = m.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id}).json()
    return s, m, _client("designer.one"), o


def _send(d, oid, n=1):
    return d.post(f"/api/orders/{oid}/design/versions", files={"file": (f"v{n}.pdf", PDF, "application/pdf")},
                  data={"note": f"Version {n}", "channel": "whatsapp"})


def _answer(d, oid, approved, feedback="Change the logo colour"):
    vid = d.get(f"/api/orders/{oid}/design").json()["versions"][-1]["id"]
    return d.post(f"/api/orders/{oid}/design/versions/{vid}/response",
                  data={"result": "approved" if approved else "rejected", "feedback": feedback})


def test_call_must_come_first_and_is_logged(people):
    s, m, d, o = _approved(people)
    oid = o["id"]
    assert o["stage"] == "design" and o["can"]["send_version"] is False
    assert _send(d, oid).status_code == 400  # "Log your call first"
    assert s.post(f"/api/orders/{oid}/calls", json={"outcome": "connected", "remarks": "x"}).status_code == 403
    r = d.post(f"/api/orders/{oid}/calls", json={"outcome": "callback_required", "remarks": "Busy in OPD"})
    assert r.status_code == 400  # callback time needed
    r = d.post(f"/api/orders/{oid}/calls", json={"outcome": "connected", "remarks": "Took matter on WhatsApp"})
    assert r.status_code == 200 and r.json()["stage_status"] == "called" and r.json()["first_call_at"]
    calls = d.get(f"/api/orders/{oid}/design").json()["calls"]
    assert calls[0]["outcome_label"] == "Called – Connected"


def test_two_rejections_then_permission(people):
    s, m, d, o = _approved(people)
    oid = o["id"]
    d.post(f"/api/orders/{oid}/calls", json={"outcome": "connected", "remarks": "ok"})
    assert d.post(f"/api/orders/{oid}/design/status", json={"status": "matter_received"}).json()["stage"] == "designing"

    for n in (1, 2):
        assert _send(d, oid, n).json()["stage_status"] == "sent_for_approval"
        assert _send(d, oid, 99).status_code == 400  # one pending version at a time
        assert _answer(d, oid, False).status_code == 200
    o = d.get(f"/api/orders/{oid}").json()
    assert o["design_rejections"] == 2 and o["stage_status"] == "blocked" and o["can"]["send_version"] is False
    assert _send(d, oid, 3).status_code == 403

    # The designer asks; the designer and the salesperson can't grant it; Lallan can.
    assert d.post(f"/api/orders/{oid}/design/permission", json={"reason": "Customer wants a new theme"}).status_code == 200
    assert d.post(f"/api/orders/{oid}/design/permission", json={"reason": "again please"}).status_code == 400
    req = d.get(f"/api/orders/{oid}/design").json()["permissions"][0]
    assert d.post(f"/api/orders/{oid}/design/permission/{req['id']}", json={"grant": True}).status_code == 403
    r = m.post(f"/api/orders/{oid}/design/permission/{req['id']}", json={"grant": True, "remarks": "One more only"})
    assert r.status_code == 200 and r.json()["can"]["send_version"] is False  # designer's view differs
    assert d.get(f"/api/orders/{oid}").json()["can"]["send_version"] is True

    # v3 uses the grant; rejecting it blocks again (counter never resets).
    assert _send(d, oid, 3).status_code == 200
    _answer(d, oid, False)
    o = d.get(f"/api/orders/{oid}").json()
    assert o["design_rejections"] == 3 and o["stage_status"] == "blocked"
    ov = d.get(f"/api/orders/{oid}/design").json()
    assert [v["used_permission"] for v in ov["versions"]] == [False, False, True]

    # Second grant → v4 approved → salesperson review → plate.
    d.post(f"/api/orders/{oid}/design/permission", json={"reason": "Customer finalising tonight"})
    req = d.get(f"/api/orders/{oid}/design").json()["permissions"][-1]
    m.post(f"/api/orders/{oid}/design/permission/{req['id']}", json={"grant": True})
    _send(d, oid, 4)
    r = _answer(d, oid, True, feedback="Approved on WhatsApp")
    assert r.json()["stage"] == "sales_review" and r.json()["approved_version_id"]

    assert d.post(f"/api/orders/{oid}/sales-review/approve", json={}).status_code == 403
    r = s.post(f"/api/orders/{oid}/sales-review/approve", json={"remarks": "Matches the order"})
    assert r.json()["stage"] == "plate"
    notes = m.get("/api/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["type"] == "order.plate" for n in items)  # Lallan has the plate role


def test_design_files_cannot_be_deleted(people):
    s, m, d, o = _approved(people)
    oid = o["id"]
    d.post(f"/api/orders/{oid}/calls", json={"outcome": "connected", "remarks": "ok"})
    _send(d, oid)
    f = next(x for x in d.get(f"/api/orders/{oid}/files").json() if x["category"] == "design_proof")
    assert f["can_delete"] is False
    assert d.delete(f"/api/order-files/{f['id']}").status_code == 403


def test_missed_call_alerts_management(db, people):
    from app.models import SalesOrder
    from app.services.order_design import utcnow, watch_calls

    s, m, d, o = _approved(people)
    row = db.get(SalesOrder, o["id"])
    row.call_due_at = utcnow() + timedelta(minutes=5)
    db.commit()
    assert watch_calls(db) == {"reminded": 1, "missed": 0}
    db.commit()
    row.call_due_at = utcnow() - timedelta(minutes=1)
    db.commit()
    assert watch_calls(db) == {"reminded": 0, "missed": 1}
    db.commit()
    assert watch_calls(db) == {"reminded": 0, "missed": 0}  # only once
    notes = _client("satish").get("/api/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["type"] == "order.call_missed" for n in items)
    ev = s.get(f"/api/orders/{o['id']}/events").json()
    assert any(e["action"] == "order.call_missed" and e["actor"] is None for e in ev)


def test_management_can_change_designer(people, db):
    from app.services.users import create_user

    u, _ = create_user(db, actor_id=None, full_name="Designer Two", username="designer.two", password="Str0ngPass!word1",
                       must_change_password=False, work_roles=["designer"])
    db.commit()
    s, m, d, o = _approved(people)
    r = m.post(f"/api/orders/{o['id']}/designer", json={"designer_id": u.id, "reason": "Neha on leave"})
    assert r.status_code == 200 and r.json()["designer"]["id"] == u.id
    assert d.get(f"/api/orders/{o['id']}").status_code == 404  # old designer no longer sees it
