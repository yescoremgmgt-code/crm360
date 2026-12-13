import io
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.services.tasks import today
from tests.conftest import Client, login, make_user

PDF = b"%PDF-1.4\n%test\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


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


def make_task(boss, assignees, **extra):
    r = boss.post("/api/tasks", json={"title": "Launch Meta Ads Campaign", "assignee_ids": assignees, **extra})
    assert r.status_code == 201, r.text
    return r.json()


# ----------------------------------------------------------------------------- milestones


def test_create_task_with_milestones_and_progress(boss, team):
    h = team["hitesh"].id
    t = make_task(boss, [h], milestones=[
        {"title": "Research"}, {"title": "Campaign Planning", "assignee_id": h}, {"title": "Testing"},
        {"title": "Final Reporting"},
    ])
    assert t["milestones_total"] == 4 and t["progress"] == 0
    ms = boss.get(f"/api/tasks/{t['id']}/milestones").json()
    assert [m["title"] for m in ms] == ["Research", "Campaign Planning", "Testing", "Final Reporting"]
    assert ms[1]["assignee"]["id"] == h

    emp = as_user("hitesh.sharma")
    r = emp.patch(f"/api/tasks/{t['id']}/milestones/{ms[0]['id']}", json={"status": "completed", "remarks": "Done"})
    assert r.status_code == 200
    done = r.json()[0]
    assert done["status"] == "completed" and done["completed_at"] and done["remarks"] == "Done"
    assert emp.get(f"/api/tasks/{t['id']}").json()["progress"] == 25


def test_milestone_assignee_must_be_on_task(boss, team):
    r = boss.post("/api/tasks", json={
        "title": "Bad milestone", "assignee_ids": [team["hitesh"].id],
        "milestones": [{"title": "X", "assignee_id": team["satish"].id}],
    })
    assert r.status_code == 400


def test_employee_milestone_limits(boss, team):
    t = make_task(boss, [team["hitesh"].id], milestones=[{"title": "Research"}])
    mid = boss.get(f"/api/tasks/{t['id']}/milestones").json()[0]["id"]
    emp = as_user("hitesh.sharma")
    assert emp.post(f"/api/tasks/{t['id']}/milestones", json={"title": "Mine"}).status_code == 403
    assert emp.patch(f"/api/tasks/{t['id']}/milestones/{mid}", json={"title": "Renamed"}).status_code == 403
    assert emp.delete(f"/api/tasks/{t['id']}/milestones/{mid}").status_code == 403
    # Someone not on the task cannot even see it.
    other = as_user("satish")
    assert other.get(f"/api/tasks/{t['id']}/milestones").status_code == 404
    # Progress follows milestones, so manual progress is refused for the employee.
    assert emp.post(f"/api/tasks/{t['id']}/progress", json={"progress": 80}).status_code == 403


def test_admin_milestone_crud_reorder_and_override(boss, team):
    t = make_task(boss, [team["hitesh"].id])
    for title in ("A", "B", "C"):
        assert boss.post(f"/api/tasks/{t['id']}/milestones", json={"title": title}).status_code == 201
    ms = boss.get(f"/api/tasks/{t['id']}/milestones").json()
    ids = [m["id"] for m in ms]
    r = boss.post(f"/api/tasks/{t['id']}/milestones/reorder", json={"ids": list(reversed(ids))})
    assert [m["title"] for m in r.json()] == ["C", "B", "A"]
    assert boss.post(f"/api/tasks/{t['id']}/milestones/reorder", json={"ids": ids[:2]}).status_code == 400
    r = boss.delete(f"/api/tasks/{t['id']}/milestones/{ids[0]}")
    assert [m["title"] for m in r.json()] == ["C", "B"]
    # Manual override by admin, then back to milestones.
    assert boss.post(f"/api/tasks/{t['id']}/progress", json={"progress": 70}).json()["progress"] == 70
    r = boss.post(f"/api/tasks/{t['id']}/progress/auto")
    assert r.json()["progress_mode"] == "auto" and r.json()["progress"] == 0
    acts = [a["action"] for a in boss.get(f"/api/tasks/{t['id']}/activity").json()]
    assert {"milestone.created", "milestone.reordered", "milestone.deleted"} <= set(acts)


def test_completed_task_locks_milestones_for_employee(boss, team):
    t = make_task(boss, [team["hitesh"].id], milestones=[{"title": "Research"}])
    mid = boss.get(f"/api/tasks/{t['id']}/milestones").json()[0]["id"]
    boss.post(f"/api/tasks/{t['id']}/status", json={"status": "completed"})
    emp = as_user("hitesh.sharma")
    assert emp.patch(f"/api/tasks/{t['id']}/milestones/{mid}", json={"status": "completed"}).status_code == 403


# ----------------------------------------------------------------------------- result achieved


def test_result_achieved(boss, team, db):
    t = make_task(boss, [team["hitesh"].id], expected_result="200 leads")
    emp = as_user("hitesh.sharma")
    assert emp.get(f"/api/tasks/{t['id']}/result").json()["actual_result"] is None
    r = emp.put(f"/api/tasks/{t['id']}/result", json={
        "actual_result": "212 leads", "quantitative_result": "212 / 200", "challenges_faced": "Ad approval delay",
    })
    assert r.status_code == 200
    body = r.json()
    assert body["actual_result"] == "212 leads" and body["updated_by"]["id"] == team["hitesh"].id
    assert boss.get(f"/api/tasks/{t['id']}/result").json()["quantitative_result"] == "212 / 200"
    other = as_user("satish")
    assert other.put(f"/api/tasks/{t['id']}/result", json={"actual_result": "x"}).status_code == 404
    notes = db.execute(text("SELECT type FROM notifications WHERE user_id = :u"), {"u": team["admin"].id}).scalars().all()
    assert "task.result_updated" in notes


# ----------------------------------------------------------------------------- attachments


def upload(client, task_id, name, data, category="general"):
    return client.post(
        f"/api/tasks/{task_id}/attachments",
        files={"file": (name, io.BytesIO(data), "application/octet-stream")},
        data={"category": category},
    )


def test_upload_download_and_access_control(boss, team):
    t = make_task(boss, [team["hitesh"].id])
    emp = as_user("hitesh.sharma")
    r = upload(emp, t["id"], "Testing Report.pdf", PDF, "result")
    assert r.status_code == 201, r.text
    att = r.json()
    assert att["content_type"] == "application/pdf" and att["category"] == "result"
    assert att["size_bytes"] == len(PDF)

    d = boss.get(att["download_url"])
    assert d.status_code == 200 and d.content == PDF
    assert "attachment" in d.headers["content-disposition"]
    assert d.headers["x-content-type-options"] == "nosniff"

    other = as_user("satish")
    assert other.get(att["download_url"]).status_code == 404
    assert other.get(f"/api/tasks/{t['id']}/attachments").status_code == 404
    assert [a["id"] for a in emp.get(f"/api/tasks/{t['id']}/attachments").json()] == [att["id"]]


def test_rejects_bad_files(boss, team):
    t = make_task(boss, [team["hitesh"].id])
    assert upload(boss, t["id"], "virus.exe", b"MZ\x90\x00").status_code == 400
    assert upload(boss, t["id"], "fake.pdf", b"MZ\x90\x00 not a pdf").status_code == 400
    assert upload(boss, t["id"], "empty.txt", b"").status_code == 400
    assert upload(boss, t["id"], "big.pdf", b"%PDF-" + b"0" * (1024 * 1024 + 10)).status_code == 400
    assert upload(boss, t["id"], "notes.txt", "नमस्ते team".encode()).status_code == 201
    assert upload(boss, t["id"], "pic.png", PNG).status_code == 201
    assert upload(boss, t["id"], "../../evil.pdf", PDF).json()["original_filename"] == "evil.pdf"


def test_delete_is_soft_and_restricted(boss, team, db):
    t = make_task(boss, [team["hitesh"].id])
    boss_file = upload(boss, t["id"], "brief.pdf", PDF).json()
    emp = as_user("hitesh.sharma")
    assert emp.delete(f"/api/attachments/{boss_file['id']}").status_code == 403
    mine = upload(emp, t["id"], "mine.pdf", PDF).json()
    assert emp.delete(f"/api/attachments/{mine['id']}").status_code == 204
    assert emp.get(mine["download_url"]).status_code == 404
    # The record is kept for audit.
    assert db.execute(text("SELECT deleted_at IS NOT NULL FROM task_attachments WHERE id=:i"), {"i": mine["id"]}).scalar()


# ----------------------------------------------------------------------------- calendar & activity


def test_calendar(boss, team):
    d = today()
    make_task(boss, [team["hitesh"].id], title="Due soon", due_date=str(d + timedelta(days=2)))
    make_task(boss, [team["satish"].id], title="Due later", due_date=str(d + timedelta(days=40)))
    r = boss.get("/api/tasks/calendar", params={"start": str(d), "end": str(d + timedelta(days=30))})
    assert [i["title"] for i in r.json()] == ["Due soon"]
    emp = as_user("satish")
    r = emp.get("/api/tasks/calendar", params={"start": str(d), "end": str(d + timedelta(days=60))})
    assert [i["title"] for i in r.json()] == ["Due later"]
    assert boss.get("/api/tasks/calendar", params={"start": str(d), "end": str(d + timedelta(days=90))}).status_code == 400


def test_activity_log_admin_only(boss, team):
    t = make_task(boss, [team["hitesh"].id])
    r = boss.get("/api/activity", params={"category": "tasks"})
    assert r.status_code == 200
    items = r.json()["items"]
    assert items[0]["action"] == "task.created" and items[0]["task"]["task_code"] == t["task_code"]
    assert boss.get("/api/activity", params={"category": "logins"}).json()["total"] >= 1
    assert boss.get("/api/activity", params={"actor_id": team["hitesh"].id, "category": "tasks"}).json()["total"] == 0
    emp = as_user("hitesh.sharma")
    assert emp.get("/api/activity").status_code == 403
