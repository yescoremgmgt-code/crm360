"""Employees adding tasks for themselves."""

from tests.test_tasks import as_user, boss, create, team  # noqa: F401  (fixtures)


def _add(client, owner_id, **extra):
    body = {"title": "Follow up with dental clinic leads", "assignee_ids": [owner_id], **extra}
    return client.post("/api/tasks", json=body)


def test_employee_adds_own_task_and_boss_is_notified(boss, team):
    h = as_user("hitesh.sharma")
    r = _add(h, team["hitesh"].id, priority="high", milestones=[{"title": "Call 10 clinics"}])
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["created_by"]["id"] == team["hitesh"].id
    assert t["created_by"]["role"] == "employee"
    assert [a["user"]["id"] for a in t["assignees"]] == [team["hitesh"].id]

    notes = boss.get("/api/notifications").json()
    items = notes["items"] if isinstance(notes, dict) else notes
    assert any(n["type"] == "task.self_added" for n in items)

    mine = boss.get("/api/tasks", params={"added_by": "employee"}).json()["items"]
    assert [x["id"] for x in mine] == [t["id"]]
    assert boss.get("/api/tasks", params={"added_by": "admin"}).json()["items"] == []


def test_employee_cannot_add_tasks_for_others(team, boss):
    h = as_user("hitesh.sharma")
    assert _add(h, team["satish"].id).status_code == 403
    both = {"title": "Joint", "assignee_ids": [team["hitesh"].id, team["satish"].id]}
    assert h.post("/api/tasks", json=both).status_code == 403
    ms = [{"title": "Satish part", "assignee_id": team["satish"].id}]
    # A milestone can only go to someone on the task (v2.2: refused as a bad request).
    assert _add(h, team["hitesh"].id, milestones=ms).status_code in (400, 403)


def test_owner_edits_until_submitted_and_cannot_complete(boss, team):
    h = as_user("hitesh.sharma")
    t = _add(h, team["hitesh"].id).json()
    url = f"/api/tasks/{t['id']}"
    assert h.patch(url, json={"title": "Follow up with 20 clinics"}).status_code == 200
    assert h.patch(url, json={"assignee_ids": [team["satish"].id]}).status_code == 403

    # Owner manages milestones of their own task.
    r = h.post(f"{url}/milestones", json={"title": "Send rate card"})
    assert r.status_code in (200, 201), r.text

    assert h.post(f"{url}/status", json={"status": "completed"}).status_code == 403
    assert h.post(f"{url}/status", json={"status": "in_progress"}).status_code == 200
    assert h.post(f"{url}/submit", json={"note": "Done"}).status_code in (200, 201)
    assert h.patch(url, json={"title": "Sneaky change"}).status_code == 403


def test_employee_cannot_edit_someone_elses_self_added_task(boss, team):
    s = as_user("satish")
    t = _add(s, team["satish"].id).json()
    h = as_user("hitesh.sharma")
    assert h.patch(f"/api/tasks/{t['id']}", json={"title": "x" * 5}).status_code in (403, 404)
