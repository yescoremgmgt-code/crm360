"""v2.2: employees assigning tasks to other employees, Boss-controlled permissions, two-step approval."""
import pytest

from tests.test_tasks import as_user, boss, create, team  # noqa: F401  (fixtures)


def _perm(boss, user, scope, users=(), depts=()):
    r = boss.put(f"/api/users/{user.id}/assign-permission",
                 json={"scope": scope, "user_ids": list(users), "department_ids": list(depts)})
    assert r.status_code == 200, r.text
    return r.json()


def test_default_is_own_tasks_only(boss, team):
    s = as_user("satish")
    assert s.get("/api/tasks/assignable").json() == []
    r = s.post("/api/tasks", json={"title": "Follow up", "assignee_ids": [team["hitesh"].id]})
    assert r.status_code == 403
    # Only the Boss can change permissions.
    assert s.put(f"/api/users/{team['satish'].id}/assign-permission", json={"scope": "everyone"}).status_code == 403


def test_selected_people_only_and_one_way(boss, team, db):
    from tests.conftest import make_user

    rahul = make_user(db, "rahul")
    _perm(boss, team["satish"], "selected", users=[team["hitesh"].id])
    s = as_user("satish")
    assert [u["id"] for u in s.get("/api/tasks/assignable").json()] == [team["hitesh"].id]
    assert s.post("/api/tasks", json={"title": "No", "assignee_ids": [rahul.id]}).status_code == 403
    r = s.post("/api/tasks", json={"title": "Call 15 old clients", "assignee_ids": [team["hitesh"].id], "priority": "high"})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["assigner"]["id"] == team["satish"].id
    # One-way: Hitesh can't assign back to Satish.
    h = as_user("hitesh.sharma")
    assert h.post("/api/tasks", json={"title": "Back", "assignee_ids": [team["satish"].id]}).status_code == 403
    # Nobody can assign to the Boss.
    _perm(boss, team["satish"], "everyone")
    assert s.post("/api/tasks", json={"title": "Boss", "assignee_ids": [team["admin"].id]}).status_code == 400

    # The Boss was notified, the assignee too.
    titles = [n["title"] for n in boss.get("/api/notifications").json()["items"]]
    assert any("Satish assigned" in x for x in titles)
    # Satish sees it under "Assigned by me" and can change priority and due date.
    mine = s.get("/api/tasks", params={"assigned_by_me": "true"}).json()["items"]
    assert [x["id"] for x in mine] == [t["id"]]
    assert s.patch(f"/api/tasks/{t['id']}", json={"priority": "critical", "due_date": "2026-12-01"}).status_code == 200
    assert boss.get("/api/tasks", params={"added_by": "assigned"}).json()["total"] == 1


def test_two_step_approval(boss, team):
    _perm(boss, team["satish"], "everyone")
    s, h = as_user("satish"), as_user("hitesh.sharma")
    t = s.post("/api/tasks", json={"title": "Brochure for Dr Mehta", "assignee_ids": [team["hitesh"].id]}).json()
    tid = t["id"]
    h.post(f"/api/tasks/{tid}/status", json={"status": "in_progress"})
    assert h.post(f"/api/tasks/{tid}/submit", json={"note": "Done"}).status_code == 200

    # Step 1 waits for Satish.
    assert [p["task_id"] for p in s.get("/api/approvals/pending").json()] == [tid]
    assert h.post(f"/api/tasks/{tid}/review", json={"decision": "approved"}).status_code == 403
    r = s.post(f"/api/tasks/{tid}/review", json={"decision": "approved", "note": "Looks good"})
    assert r.status_code == 200 and r.json()["status"] == "under_review"  # not completed yet
    assert s.get("/api/approvals/pending").json() == []
    assert s.post(f"/api/tasks/{tid}/review", json={"decision": "approved"}).status_code == 403

    # Step 2: the Boss gives the final approval.
    pending = boss.get("/api/approvals/pending").json()
    assert pending[0]["review_stage"] == "boss" and pending[0]["assigner_approved_at"]
    r = boss.post(f"/api/tasks/{tid}/review", json={"decision": "approved"})
    assert r.json()["status"] == "completed"


def test_assigner_can_send_back(boss, team):
    _perm(boss, team["satish"], "everyone")
    s, h = as_user("satish"), as_user("hitesh.sharma")
    tid = s.post("/api/tasks", json={"title": "Pamphlet", "assignee_ids": [team["hitesh"].id]}).json()["id"]
    h.post(f"/api/tasks/{tid}/status", json={"status": "in_progress"})
    h.post(f"/api/tasks/{tid}/submit", json={})
    r = s.post(f"/api/tasks/{tid}/review", json={"decision": "revision_requested", "note": "Wrong phone number"})
    assert r.json()["status"] == "revision_required"


def test_database_blocks_completion_without_assigner(boss, team, db):
    from sqlalchemy import text
    from sqlalchemy.exc import IntegrityError

    _perm(boss, team["satish"], "everyone")
    s, h = as_user("satish"), as_user("hitesh.sharma")
    tid = s.post("/api/tasks", json={"title": "X", "assignee_ids": [team["hitesh"].id]}).json()["id"]
    h.post(f"/api/tasks/{tid}/status", json={"status": "in_progress"})
    h.post(f"/api/tasks/{tid}/submit", json={})
    with pytest.raises(IntegrityError):
        db.execute(text("UPDATE task_approvals SET decision='approved', reviewer_id=:b, reviewed_at=now() "
                        "WHERE task_id=:t"), {"b": team["admin"].id, "t": tid})
        db.commit()
    db.rollback()


def test_removed_permission_keeps_existing_tasks(boss, team):
    _perm(boss, team["satish"], "everyone")
    s = as_user("satish")
    tid = s.post("/api/tasks", json={"title": "Keep", "assignee_ids": [team["hitesh"].id]}).json()["id"]
    _perm(boss, team["satish"], "none")
    assert s.get(f"/api/tasks/{tid}").status_code == 200
    assert s.post("/api/tasks", json={"title": "New", "assignee_ids": [team["hitesh"].id]}).status_code == 403
    feed = boss.get("/api/activity", params={"category": "accounts"}).json()
    assert sum(1 for i in feed["items"] if i["action"] == "user.assign_permission_changed") == 2


def test_boss_can_add_own_task_employees_cannot_assign_boss(boss, team):
    me = team["admin"].id
    r = boss.post("/api/tasks", json={"title": "Plan New Year offers", "assignee_ids": [me]})
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    # Shows on the Boss's own list, and he completes it himself.
    assert boss.get("/api/tasks", params={"assignee_id": me}).json()["total"] == 1
    assert boss.post(f"/api/tasks/{tid}/status", json={"status": "completed"}).status_code == 200
    # Boss working alongside an employee.
    assert boss.post("/api/tasks", json={"title": "Client meeting prep", "assignee_ids": [me, team["hitesh"].id]}).status_code == 201
    # Employees still can't put the Boss on a task, even with "everyone" permission.
    _perm(boss, team["satish"], "everyone")
    assert as_user("satish").post("/api/tasks", json={"title": "For boss", "assignee_ids": [me]}).status_code == 400
    # A Boss-only task is invisible to employees.
    assert as_user("hitesh.sharma").get(f"/api/tasks/{tid}").status_code == 404
