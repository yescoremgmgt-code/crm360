import pytest
from sqlalchemy import text

from tests.conftest import Client, login, make_user


def _app():
    from app.main import app

    return app


def as_user(username):
    c = Client(_app())
    c.__enter__()
    assert login(c, username).status_code == 200
    return c


@pytest.fixture
def team(db, admin):
    return {"admin": admin, "hitesh": make_user(db, "hitesh.sharma"), "satish": make_user(db, "satish")}


@pytest.fixture
def boss(team):
    return as_user("boss")


@pytest.fixture
def started(boss, team):
    """A task assigned to Hitesh that he has started."""
    t = boss.post("/api/tasks", json={"title": "Meta Ads Campaign", "assignee_ids": [team["hitesh"].id]}).json()
    emp = as_user("hitesh.sharma")
    assert emp.post(f"/api/tasks/{t['id']}/status", json={"status": "in_progress"}).status_code == 200
    return t, emp


def test_full_cycle_with_revision(boss, team, started, db):
    t, emp = started
    tid = t["id"]

    r = emp.post(f"/api/tasks/{tid}/submit", json={"note": "Report attached"})
    assert r.status_code == 200 and r.json()["status"] == "under_review" and r.json()["submitted_at"]

    pending = boss.get("/api/approvals/pending").json()
    assert [p["task_id"] for p in pending] == [tid]
    assert pending[0]["submitted_by"]["id"] == team["hitesh"].id
    assert pending[0]["submission_note"] == "Report attached"

    # Revision needs a reason.
    assert boss.post(f"/api/tasks/{tid}/review", json={"decision": "revision_requested"}).status_code == 422
    r = boss.post(f"/api/tasks/{tid}/review", json={"decision": "revision_requested", "note": "Add CTR numbers"})
    assert r.json()["status"] == "revision_required"
    assert boss.get("/api/approvals/pending").json() == []

    # Employee updates and resubmits.
    assert emp.post(f"/api/tasks/{tid}/status", json={"status": "in_progress"}).status_code == 200
    assert emp.post(f"/api/tasks/{tid}/submit", json={}).status_code == 200
    assert boss.get("/api/approvals/pending").json()[0]["previous_submissions"] == 1

    r = boss.post(f"/api/tasks/{tid}/review", json={"decision": "approved", "note": "Good work"})
    body = r.json()
    assert body["status"] == "completed" and body["completed_at"] and body["progress"] == 100

    history = emp.get(f"/api/tasks/{tid}/approvals").json()
    assert [h["decision"] for h in history] == ["approved", "revision_requested"]
    assert history[1]["review_note"] == "Add CTR numbers"
    assert history[0]["reviewer"]["id"] == team["admin"].id

    acts = [a["action"] for a in boss.get(f"/api/tasks/{tid}/activity").json()]
    assert acts.count("task.submitted") == 2
    assert "task.revision_requested" in acts and "task.approved" in acts

    notes = db.execute(text("SELECT user_id, type FROM notifications")).all()
    assert (team["admin"].id, "task.submitted") in notes
    assert (team["hitesh"].id, "task.revision_requested") in notes
    assert (team["hitesh"].id, "task.approved") in notes


def test_employee_cannot_approve_or_self_complete(started):
    t, emp = started
    emp.post(f"/api/tasks/{t['id']}/submit", json={})
    assert emp.post(f"/api/tasks/{t['id']}/review", json={"decision": "approved"}).status_code == 403
    assert emp.post(f"/api/tasks/{t['id']}/status", json={"status": "completed"}).status_code == 400
    assert emp.get("/api/approvals/pending").status_code == 403


def test_submit_rules(boss, team, started):
    t, emp = started
    # Not someone else's task.
    other = as_user("satish")
    assert other.post(f"/api/tasks/{t['id']}/submit", json={}).status_code == 404
    # Admin does not submit.
    assert boss.post(f"/api/tasks/{t['id']}/submit", json={}).status_code == 403
    # Cannot submit twice.
    assert emp.post(f"/api/tasks/{t['id']}/submit", json={}).status_code == 200
    assert emp.post(f"/api/tasks/{t['id']}/submit", json={}).status_code == 400
    # Not Started tasks cannot be submitted.
    t2 = boss.post("/api/tasks", json={"title": "Second task", "assignee_ids": [team["hitesh"].id]}).json()
    assert emp.post(f"/api/tasks/{t2['id']}/submit", json={}).status_code == 400


def test_under_review_freezes_direct_status_changes(boss, started):
    t, emp = started
    emp.post(f"/api/tasks/{t['id']}/submit", json={})
    assert boss.post(f"/api/tasks/{t['id']}/status", json={"status": "completed"}).status_code == 400
    assert emp.post(f"/api/tasks/{t['id']}/status", json={"status": "on_hold"}).status_code == 400
    # Review without a pending submission is refused.
    boss.post(f"/api/tasks/{t['id']}/review", json={"decision": "approved"})
    assert boss.post(f"/api/tasks/{t['id']}/review", json={"decision": "approved"}).status_code == 400


def test_reject_returns_to_in_progress(boss, started):
    t, emp = started
    emp.post(f"/api/tasks/{t['id']}/submit", json={})
    r = boss.post(f"/api/tasks/{t['id']}/review", json={"decision": "rejected", "note": "Wrong campaign"})
    assert r.json()["status"] == "in_progress" and r.json()["completed_at"] is None
    assert emp.get(f"/api/tasks/{t['id']}/approvals").json()[0]["decision"] == "rejected"


def test_dashboard_counts_under_review(boss, started):
    t, emp = started
    emp.post(f"/api/tasks/{t['id']}/submit", json={})
    assert boss.get("/api/dashboard/admin").json()["counts"]["under_review"] == 1
