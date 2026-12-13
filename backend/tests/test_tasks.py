from datetime import timedelta

import pytest
from sqlalchemy import text

from app.services.tasks import today
from tests.conftest import Client, login, make_user


def _app():
    from app.main import app

    return app


@pytest.fixture
def team(db, admin):
    hitesh = make_user(db, "hitesh.sharma")
    satish = make_user(db, "satish")
    return {"admin": admin, "hitesh": hitesh, "satish": satish}


@pytest.fixture
def boss(team):
    with Client(_app()) as c:
        assert login(c, "boss").status_code == 200
        yield c


def as_user(username):
    c = Client(_app())
    c.__enter__()
    assert login(c, username).status_code == 200
    return c


def create(boss, assignees, **extra):
    body = {"title": "Launch Meta Ads Campaign", "assignee_ids": assignees, **extra}
    r = boss.post("/api/tasks", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_admin_creates_task_with_code_and_assignees(boss, team):
    t = create(
        boss,
        [team["hitesh"].id, team["satish"].id],
        priority="high",
        expected_result="50 leads",
        due_date=str(today() + timedelta(days=5)),
    )
    assert t["task_code"] == "TASK-0001"
    assert t["status"] == "not_started"
    assert t["priority"] == "high"
    assert {a["user"]["id"] for a in t["assignees"]} == {team["hitesh"].id, team["satish"].id}
    assert t["progress"] == 0 and t["is_overdue"] is False
    assert create(boss, [team["hitesh"].id])["task_code"] == "TASK-0002"


def test_one_task_row_for_many_assignees(boss, team, db):
    create(boss, [team["hitesh"].id, team["satish"].id])
    assert db.execute(text("SELECT count(*) FROM tasks")).scalar() == 1
    assert db.execute(text("SELECT count(*) FROM task_assignees")).scalar() == 2


def test_cannot_assign_to_admin_or_inactive(boss, team, db):
    # v2.4.1: the Boss may put himself on a task (his own to-do); other rules are in test_task_assign.py
    r = boss.post("/api/tasks", json={"title": "X task", "assignee_ids": [team["admin"].id]})
    assert r.status_code == 201
    team["satish"].is_active = False
    db.commit()
    r = boss.post("/api/tasks", json={"title": "X task", "assignee_ids": [team["satish"].id]})
    assert r.status_code == 400


def test_due_before_start_rejected(boss, team):
    r = boss.post(
        "/api/tasks",
        json={
            "title": "Bad dates",
            "assignee_ids": [team["hitesh"].id],
            "start_date": "2026-11-10",
            "due_date": "2026-11-01",
        },
    )
    assert r.status_code == 422


def test_employee_sees_only_own_tasks(boss, team):
    mine = create(boss, [team["hitesh"].id], title="Hitesh task")
    other = create(boss, [team["satish"].id], title="Satish task")
    h = as_user("hitesh.sharma")
    r = h.get("/api/tasks")
    assert [t["id"] for t in r.json()["items"]] == [mine["id"]]
    assert h.get(f"/api/tasks/{mine['id']}").status_code == 200
    # Other people's tasks look exactly like missing ones.
    assert h.get(f"/api/tasks/{other['id']}").status_code == 404
    assert h.get(f"/api/tasks/{other['id']}/activity").status_code == 404
    assert h.post(f"/api/tasks/{other['id']}/status", json={"status": "in_progress"}).status_code == 404
    # The assignee filter cannot be used to peek at someone else's list.
    r = h.get("/api/tasks", params={"assignee_id": team["satish"].id})
    assert [t["id"] for t in r.json()["items"]] == [mine["id"]]


def test_employee_cannot_edit_or_archive_boss_tasks(boss, team):
    t = create(boss, [team["hitesh"].id])
    h = as_user("hitesh.sharma")
    # Employees may add tasks only for themselves (see test_self_added_tasks.py).
    assert h.post("/api/tasks", json={"title": "Theirs", "assignee_ids": [team["satish"].id]}).status_code == 403
    assert h.patch(f"/api/tasks/{t['id']}", json={"title": "Changed"}).status_code == 403
    assert h.post(f"/api/tasks/{t['id']}/archive").status_code == 403


def test_employee_status_transitions(boss, team):
    t = create(boss, [team["hitesh"].id])
    h = as_user("hitesh.sharma")
    url = f"/api/tasks/{t['id']}/status"
    assert h.post(url, json={"status": "in_progress", "note": "Started"}).json()["status"] == "in_progress"
    assert h.post(url, json={"status": "on_hold"}).json()["status"] == "on_hold"
    assert h.post(url, json={"status": "in_progress"}).status_code == 200
    # Cannot approve own work or cancel.
    assert h.post(url, json={"status": "completed"}).status_code == 403
    assert h.post(url, json={"status": "cancelled"}).status_code == 403
    assert h.post(url, json={"status": "under_review"}).status_code == 403


def test_admin_completes_and_reopens(boss, team):
    t = create(boss, [team["hitesh"].id])
    r = boss.post(f"/api/tasks/{t['id']}/status", json={"status": "completed"})
    assert r.json()["status"] == "completed" and r.json()["completed_at"] and r.json()["progress"] == 100
    r = boss.post(f"/api/tasks/{t['id']}/status", json={"status": "in_progress"})
    assert r.json()["completed_at"] is None
    assert boss.post(f"/api/tasks/{t['id']}/status", json={"status": "under_review"}).status_code == 400


def test_progress_update(boss, team):
    t = create(boss, [team["hitesh"].id])
    h = as_user("hitesh.sharma")
    r = h.post(f"/api/tasks/{t['id']}/progress", json={"progress": 40, "note": "Research done"})
    assert r.status_code == 200 and r.json()["progress"] == 40
    assert h.post(f"/api/tasks/{t['id']}/progress", json={"progress": 140}).status_code == 422


def test_overdue_is_automatic(boss, team):
    late = create(boss, [team["hitesh"].id], due_date=str(today() - timedelta(days=1)))
    create(boss, [team["hitesh"].id], due_date=str(today() + timedelta(days=1)))
    done = create(boss, [team["hitesh"].id], due_date=str(today() - timedelta(days=3)))
    boss.post(f"/api/tasks/{done['id']}/status", json={"status": "completed"})

    r = boss.get("/api/tasks", params={"overdue": "true"})
    assert [t["id"] for t in r.json()["items"]] == [late["id"]]
    assert r.json()["items"][0]["is_overdue"] is True


def test_admin_edit_is_audited_and_notifies(boss, team, db):
    t = create(boss, [team["hitesh"].id], priority="low")
    r = boss.patch(
        f"/api/tasks/{t['id']}",
        json={"priority": "critical", "due_date": str(today()), "assignee_ids": [team["satish"].id]},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["priority"] == "critical"
    assert [a["user"]["id"] for a in body["assignees"]] == [team["satish"].id]

    acts = boss.get(f"/api/tasks/{t['id']}/activity").json()
    actions = [a["action"] for a in acts]
    assert actions[0] == "task.created"
    assert "task.updated" in actions and "task.assignees_changed" in actions
    updated = next(a for a in acts if a["action"] == "task.updated")
    assert updated["details"]["changes"]["priority"] == {"from": "low", "to": "critical"}
    assert updated["actor"]["id"] == team["admin"].id

    # Hitesh lost access once removed.
    h = as_user("hitesh.sharma")
    assert h.get(f"/api/tasks/{t['id']}").status_code == 404
    notes = db.execute(text("SELECT user_id, type FROM notifications ORDER BY id")).all()
    assert (team["hitesh"].id, "task.assigned") in notes
    assert (team["satish"].id, "task.assigned") in notes


def test_reassigning_back_reuses_row(boss, team, db):
    t = create(boss, [team["hitesh"].id])
    boss.patch(f"/api/tasks/{t['id']}", json={"assignee_ids": [team["satish"].id]})
    boss.patch(f"/api/tasks/{t['id']}", json={"assignee_ids": [team["hitesh"].id, team["satish"].id]})
    assert db.execute(text("SELECT count(*) FROM task_assignees")).scalar() == 2
    r = boss.get(f"/api/tasks/{t['id']}")
    assert len(r.json()["assignees"]) == 2


def test_archive_hides_task(boss, team):
    t = create(boss, [team["hitesh"].id])
    assert boss.post(f"/api/tasks/{t['id']}/archive").json()["archived_at"]
    assert boss.get("/api/tasks").json()["total"] == 0
    assert boss.get("/api/tasks", params={"include_archived": "true"}).json()["total"] == 1
    h = as_user("hitesh.sharma")
    assert h.get(f"/api/tasks/{t['id']}").status_code == 404
    assert boss.patch(f"/api/tasks/{t['id']}", json={"title": "New title"}).status_code == 400
    assert boss.post(f"/api/tasks/{t['id']}/restore").json()["archived_at"] is None


def test_filters_search_sort_and_pagination(boss, team):
    for i in range(7):
        create(
            boss,
            [team["hitesh"].id if i % 2 else team["satish"].id],
            title=f"Task number {i}",
            priority=["low", "medium", "high", "critical"][i % 4],
            due_date=str(today() + timedelta(days=i)),
        )
    r = boss.get("/api/tasks", params={"page_size": 3, "page": 3, "sort": "task_number", "order": "asc"})
    assert r.json()["total"] == 7 and [t["task_code"] for t in r.json()["items"]] == ["TASK-0007"]
    r = boss.get("/api/tasks", params={"assignee_id": team["hitesh"].id})
    assert r.json()["total"] == 3
    r = boss.get("/api/tasks", params=[("priority", "critical"), ("priority", "high")])
    assert r.json()["total"] == 3
    r = boss.get("/api/tasks", params={"q": "number 4"})
    assert [t["title"] for t in r.json()["items"]] == ["Task number 4"]
    r = boss.get("/api/tasks", params={"q": "TASK-0002"})
    assert r.json()["total"] == 1
    r = boss.get("/api/tasks", params={"sort": "priority", "order": "desc", "page_size": 2})
    assert [t["priority"] for t in r.json()["items"]] == ["critical", "high"]
    r = boss.get("/api/tasks", params={"due_from": str(today() + timedelta(days=5))})
    assert r.json()["total"] == 2
    assert boss.get("/api/tasks", params={"sort": "password_hash"}).status_code == 422


def test_dashboards_use_real_counts(boss, team):
    a = create(boss, [team["hitesh"].id], due_date=str(today() - timedelta(days=2)))
    b = create(boss, [team["hitesh"].id, team["satish"].id], due_date=str(today()))
    c = create(boss, [team["satish"].id])
    boss.post(f"/api/tasks/{b['id']}/status", json={"status": "in_progress"})
    boss.post(f"/api/tasks/{c['id']}/status", json={"status": "completed"})

    d = boss.get("/api/dashboard/admin").json()
    assert d["total_employees"] == 2
    assert d["counts"]["total"] == 3
    assert d["counts"]["completed"] == 1
    assert d["counts"]["in_progress"] == 1
    assert d["counts"]["pending"] == 1
    assert d["counts"]["overdue"] == 1
    assert d["awaiting_boss_response"] == 0
    satish = next(m for m in d["team"] if m["user"]["id"] == team["satish"].id)
    assert satish["counts"]["total"] == 2 and satish["completion_percent"] == 50

    h = as_user("hitesh.sharma")
    me = h.get("/api/dashboard/me").json()
    assert me["counts"]["total"] == 2
    assert me["counts"]["overdue"] == 1
    assert me["due_today"] == 1
    assert [t["id"] for t in me["overdue"]] == [a["id"]]
    assert h.get("/api/dashboard/admin").status_code == 403
