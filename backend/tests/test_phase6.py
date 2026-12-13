from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from app.services.reminders import run_due_checks
from app.services.tasks import today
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


def test_notifications_list_read_and_isolation(boss, team):
    t = boss.post("/api/tasks", json={"title": "Meta Ads", "assignee_ids": [team["hitesh"].id]}).json()
    emp = as_user("hitesh.sharma")
    page = emp.get("/api/notifications").json()
    assert page["unread"] == 1 and page["items"][0]["type"] == "task.assigned"
    n = page["items"][0]
    assert n["link"] == f"/employee/tasks/{t['id']}" and n["actor"]["id"] == team["admin"].id

    other = as_user("satish")
    assert other.post(f"/api/notifications/{n['id']}/read").status_code == 404
    assert other.get("/api/notifications").json()["total"] == 0

    assert emp.post(f"/api/notifications/{n['id']}/read").status_code == 204
    assert emp.get("/api/notifications/unread-count").json()["unread"] == 0

    emp.post(f"/api/tasks/{t['id']}/comments", json={"body": "Started"})
    boss_n = boss.get("/api/notifications", params={"unread_only": "true"}).json()["items"][0]
    assert boss_n["link"] == f"/admin/tasks/{t['id']}#conversation"
    assert boss.post("/api/notifications/read-all").status_code == 204
    assert boss.get("/api/notifications/unread-count").json()["unread"] == 0


def test_due_soon_and_overdue_reminders(boss, team, db):
    d = today()
    tomorrow = boss.post("/api/tasks", json={"title": "Due tomorrow", "assignee_ids": [team["hitesh"].id],
                                              "due_date": str(d + timedelta(days=1))}).json()
    late = boss.post("/api/tasks", json={"title": "Late", "assignee_ids": [team["hitesh"].id],
                                          "start_date": str(d - timedelta(days=5)),
                                          "due_date": str(d - timedelta(days=1))}).json()
    first = run_due_checks(db, d)
    assert first == {"due_soon": 1, "overdue": 1}
    # Running again the same day sends nothing new.
    assert run_due_checks(db, d) == {"due_soon": 0, "overdue": 0}

    types = db.execute(text("SELECT user_id, type, task_id FROM notifications WHERE type IN ('task.due_soon','task.overdue')")).all()
    assert (team["hitesh"].id, "task.due_soon", tomorrow["id"]) in types
    assert (team["hitesh"].id, "task.overdue", late["id"]) in types
    assert (team["admin"].id, "task.overdue", late["id"]) in types

    # Extending the deadline re-arms the overdue alert.
    boss.patch(f"/api/tasks/{late['id']}", json={"due_date": str(d + timedelta(days=3))})
    db.expire_all()
    assert db.execute(text("SELECT overdue_notified_at FROM tasks WHERE id=:i"), {"i": late["id"]}).scalar() is None

    # Completed tasks are never reported.
    boss.post(f"/api/tasks/{tomorrow['id']}/status", json={"status": "completed"})
    assert run_due_checks(db, d + timedelta(days=5))["due_soon"] == 0


def test_announcements(boss, team, db):
    r = boss.post("/api/announcements", json={"title": "Office closed Monday", "body": "Diwali holiday.", "is_pinned": True})
    assert r.status_code == 201
    ann = r.json()
    emp = as_user("hitesh.sharma")
    assert [a["title"] for a in emp.get("/api/announcements").json()] == ["Office closed Monday"]
    n = emp.get("/api/notifications").json()["items"][0]
    assert n["type"] == "announcement" and n["link"] == "/employee/dashboard"

    assert emp.post("/api/announcements", json={"title": "Hack", "body": "x"}).status_code == 403
    assert emp.delete(f"/api/announcements/{ann['id']}").status_code == 403

    assert boss.patch(f"/api/announcements/{ann['id']}", json={"is_pinned": False}).json()["is_pinned"] is False
    past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    assert boss.post("/api/announcements", json={"title": "Old news", "body": "x", "expires_at": past}).status_code == 400

    assert boss.delete(f"/api/announcements/{ann['id']}").status_code == 204
    assert emp.get("/api/announcements").json() == []
    acts = boss.get("/api/activity", params={"category": "announcements"}).json()["items"]
    assert {a["action"] for a in acts} == {"announcement.created", "announcement.updated", "announcement.deleted"}
