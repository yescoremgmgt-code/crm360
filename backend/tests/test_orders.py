"""Sales Order to Dispatch — Phase O1: entry, management review, roles, audit."""
from datetime import date, timedelta

import pytest

from tests.conftest import Client, login, make_user
from app.main import app


def _client(username):
    c = Client(app)
    c.__enter__()
    assert login(c, username).status_code == 200
    return c


@pytest.fixture
def people(db, admin):
    def mk(username, roles):
        u = make_user(db, username)
        u.work_roles = roles
        db.commit()
        return u
    return {
        "sales": mk("sales.one", ["salesperson"]),
        "sales2": mk("sales.two", ["salesperson"]),
        "satish": mk("satish", ["management", "salesperson"]),
        "lallan": mk("lallan.kumar", ["management", "design_escalation", "plate"]),
        "designer": mk("designer.one", ["designer"]),
        "printer": mk("printer.one", ["printing"]),
    }


def _order(**extra):
    body = {
        "customer_name": "Dr. Mehta", "customer_company": "Mehta Ortho Clinic", "customer_phone": "98140 12345",
        "product": "File cover", "quantity": 1000, "paper_type": "Art card", "gsm": "300",
        "delivery_date": (date.today() + timedelta(days=10)).isoformat(), "file_options": ["right_pocket", "left_pocket", "clip"],
    }
    body.update(extra)
    return body


def test_full_review_cycle_with_audit(people):
    s = _client("sales.one")
    r = s.post("/api/orders", json=_order(submit=True))
    assert r.status_code == 201, r.text
    o = r.json()
    assert o["order_code"].startswith("SO-") and o["stage"] == "management" and o["stage_status"] == "pending"
    assert o["can"]["approve"] is False  # salesperson can't approve

    m = _client("satish")
    notes = m.get("/api/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["type"] == "order.submitted" for n in items)

    # Reject needs a reason; it returns to the salesperson.
    assert m.post(f"/api/orders/{o['id']}/reject", json={"reason": ""}).status_code == 422
    r = m.post(f"/api/orders/{o['id']}/reject", json={"reason": "GSM missing for inner pages"})
    assert r.json()["stage_status"] == "returned"

    # Salesperson corrects and resubmits.
    assert s.patch(f"/api/orders/{o['id']}", json={"gsm": "350"}).status_code == 200
    assert s.post(f"/api/orders/{o['id']}/submit").json()["stage"] == "management"

    # Management modifies (remark required), old/new recorded.
    assert m.patch(f"/api/orders/{o['id']}", json={"quantity": 1200}).status_code == 400
    r = m.patch(f"/api/orders/{o['id']}", json={"quantity": 1200, "remarks": "Customer confirmed 1200 on call"})
    assert r.status_code == 200 and r.json()["was_modified"] is True

    # Approve without designer → refused; with a non-designer → refused; with designer → ok.
    assert m.post(f"/api/orders/{o['id']}/approve", json={}).status_code == 422
    assert m.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["printer"].id}).status_code == 400
    r = m.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id})
    assert r.status_code == 200, r.text
    assert r.json()["stage_status"] == "designer_assigned" and r.json()["call_due_at"]

    ev = s.get(f"/api/orders/{o['id']}/events").json()
    actions = [e["action"] for e in ev]
    assert actions[:2] == ["order.created", "order.submitted"]
    assert "order.rejected" in actions and "order.resubmitted" in actions and "order.approved" in actions
    mod = next(e for e in ev if e["action"] == "order.modified")
    assert mod["changes"][0] == {"field": "quantity", "label": "Quantity", "old": "1000", "new": "1200"}

    # The designer now sees it; the other salesperson does not.
    d = _client("designer.one")
    assert d.get(f"/api/orders/{o['id']}").status_code == 200
    assert _client("sales.two").get(f"/api/orders/{o['id']}").status_code == 404


def test_roles_are_enforced_on_the_server(people):
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(submit=True)).json()
    # Salesperson can't approve or modify; printer can't even see it; designer not yet assigned can't see it.
    assert s.post(f"/api/orders/{o['id']}/approve", json={"designer_id": people["designer"].id}).status_code == 403
    assert s.patch(f"/api/orders/{o['id']}", json={"quantity": 5}).status_code == 403
    assert _client("printer.one").get(f"/api/orders/{o['id']}").status_code == 404
    assert _client("printer.one").post("/api/orders", json=_order()).status_code == 403
    assert _client("designer.one").get(f"/api/orders/{o['id']}").status_code == 404


def test_submit_requires_fields_and_draft_works(people):
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order(delivery_date=None)).json()
    assert o["stage_status"] == "draft"
    r = s.post(f"/api/orders/{o['id']}/submit")
    assert r.status_code == 400 and "Delivery date" in r.text


def test_timeline_cannot_be_altered(db, people):
    from sqlalchemy import text

    s = _client("sales.one")
    s.post("/api/orders", json=_order(submit=True))
    with pytest.raises(Exception):
        db.execute(text("UPDATE order_events SET remarks = 'x'"))
        db.commit()
    db.rollback()


def test_file_cover_options(people):
    s = _client("sales.one")
    o = s.post("/api/orders", json=_order()).json()
    assert o["file_options"] == ["left_pocket", "right_pocket", "clip"]  # stored in a fixed order
    r = s.patch(f"/api/orders/{o['id']}", json={"file_options": ["spine", "right_attach_pocket"]})
    assert r.json()["file_options"] == ["spine", "right_attach_pocket"]
    assert s.patch(f"/api/orders/{o['id']}", json={"file_options": ["wings"]}).status_code == 400
    ev = s.get(f"/api/orders/{o['id']}/events").json()
    change = next(e for e in ev if e["action"] == "order.edited")["changes"][0]
    assert change == {"field": "file_options", "label": "File cover options",
                      "old": "Left pocket, Right pocket, Clip", "new": "Spine, Right attach pocket"}


def test_vendors_management_only(people):
    m = _client("satish")
    r = m.post("/api/vendors", json={"name": "Sharma Lamination", "services": ["lamination"], "phone": "9876543210"})
    assert r.status_code == 201, r.text
    assert m.post("/api/vendors", json={"name": "sharma lamination", "services": []}).status_code == 400
    assert _client("sales.one").post("/api/vendors", json={"name": "X Printers", "services": []}).status_code == 403
    assert [v["name"] for v in _client("printer.one").get("/api/vendors", params={"service": "lamination"}).json()] == ["Sharma Lamination"]


def test_work_roles_on_employees(admin_client, people):
    r = admin_client.patch(f"/api/users/{people['sales2'].id}", json={"work_roles": ["salesperson", "dispatch"]})
    assert r.status_code == 200 and r.json()["work_roles"] == ["salesperson", "dispatch"]
    assert admin_client.patch(f"/api/users/{people['sales2'].id}", json={"work_roles": ["ceo"]}).status_code == 400
