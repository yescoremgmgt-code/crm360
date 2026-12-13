from datetime import timedelta

import pytest
from sqlalchemy import text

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
def data(db, admin):
    h = make_user(db, "hitesh.sharma")
    s = make_user(db, "satish")
    boss = as_user("boss")
    d = today()
    done = boss.post("/api/tasks", json={"title": "Done on time", "assignee_ids": [h.id], "expected_result": "200 leads",
                                         "start_date": str(d - timedelta(days=4)), "due_date": str(d + timedelta(days=2))}).json()
    late = boss.post("/api/tasks", json={"title": "Late task", "assignee_ids": [s.id],
                                         "start_date": str(d - timedelta(days=10)), "due_date": str(d - timedelta(days=2))}).json()
    boss.post("/api/tasks", json={"title": "Open urgent", "assignee_ids": [h.id], "priority": "critical"})
    emp = as_user("hitesh.sharma")
    emp.post(f"/api/tasks/{done['id']}/status", json={"status": "in_progress"})
    emp.put(f"/api/tasks/{done['id']}/result", json={"actual_result": "212 leads"})
    emp.post(f"/api/tasks/{done['id']}/submit", json={})
    boss.post(f"/api/tasks/{done['id']}/review", json={"decision": "approved"})
    return {"boss": boss, "h": h, "s": s, "done": done, "late": late, "d": d}


def test_report_numbers_come_from_records(data):
    boss, d = data["boss"], data["d"]
    r = boss.get("/api/reports", params={"start": str(d - timedelta(days=7)), "end": str(d)}).json()
    t = r["totals"]
    assert t["assigned"] == 3 and t["completed"] == 1 and t["on_time"] == 1 and t["on_time_percent"] == 100
    assert t["avg_completion_days"] == 4.0  # start date 4 days ago -> completed today
    assert t["open_now"] == 2 and t["overdue_now"] == 1

    hitesh = next(e for e in r["employees"] if e["user_id"] == data["h"].id)
    assert (hitesh["assigned"], hitesh["completed"], hitesh["open_now"]) == (2, 1, 1)
    satish = next(e for e in r["employees"] if e["user_id"] == data["s"].id)
    assert satish["overdue_now"] == 1 and satish["avg_completion_days"] is None

    status = {s["status"]: s["count"] for s in r["status_breakdown"]}
    assert status["completed"] == 1 and status["not_started"] == 2
    assert [o["task_code"] for o in r["overdue"]] == [data["late"]["task_code"]]
    assert r["overdue"][0]["days_overdue"] == 2
    eva = r["expected_vs_achieved"][0]
    assert eva["expected_result"] == "200 leads" and eva["actual_result"] == "212 leads" and eva["on_time"] is True
    assert sum(b["assigned"] for b in r["trend"]) == 3 and sum(b["completed"] for b in r["trend"]) == 1
    work = {w["user_id"]: w for w in r["workload"]}
    assert work[data["h"].id]["critical"] == 1


def test_report_filters_and_validation(data):
    boss, d = data["boss"], data["d"]
    r = boss.get("/api/reports", params={"start": str(d), "end": str(d), "employee_id": data["s"].id}).json()
    assert r["totals"]["assigned"] == 1 and [e["user_id"] for e in r["employees"]] == [data["s"].id]
    # A period before any task existed shows zero activity (but current snapshots stay).
    old = boss.get("/api/reports", params={"start": str(d - timedelta(days=60)), "end": str(d - timedelta(days=30))}).json()
    assert old["totals"]["assigned"] == 0 and old["totals"]["completed"] == 0
    assert boss.get("/api/reports", params={"start": str(d), "end": str(d - timedelta(days=1))}).status_code == 400
    assert boss.get("/api/reports", params={"start": str(d - timedelta(days=400)), "end": str(d)}).status_code == 400
    long = boss.get("/api/reports", params={"start": str(d - timedelta(days=120)), "end": str(d)}).json()
    assert long["trend_granularity"] == "week"


def test_exports(data):
    boss, d = data["boss"], data["d"]
    p = {"start": str(d - timedelta(days=7)), "end": str(d)}
    x = boss.get("/api/reports/export", params={**p, "format": "xlsx"})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert "attachment" in x.headers["content-disposition"]
    c = boss.get("/api/reports/export", params={**p, "format": "csv", "section": "overdue"})
    text_ = c.content.decode("utf-8-sig")
    assert text_.splitlines()[0].startswith("Task ID") and data["late"]["task_code"] in text_


def test_command_center(data, db):
    boss = data["boss"]
    db.execute(text("UPDATE tasks SET updated_at = now() - interval '5 days' WHERE id = :i"), {"i": data["late"]["id"]})
    db.commit()
    cc = boss.get("/api/dashboard/command-center").json()
    assert [t["id"] for t in cc["overdue"]] == [data["late"]["id"]]
    assert data["late"]["id"] in [t["id"] for t in cc["stale"]]
    assert [t["id"] for t in cc["recently_completed"]] == [data["done"]["id"]]
    w = {x["user"]["id"]: x for x in cc["workloads"]}
    assert w[data["h"].id]["open"] == 1 and w[data["h"].id]["urgent"] == 1
    assert w[data["s"].id]["overdue"] == 1


def test_reports_are_admin_only(data):
    emp = as_user("hitesh.sharma")
    d = data["d"]
    assert emp.get("/api/reports", params={"start": str(d), "end": str(d)}).status_code == 403
    assert emp.get("/api/dashboard/command-center").status_code == 403
    assert emp.get("/api/reports/export", params={"start": str(d), "end": str(d)}).status_code == 403
