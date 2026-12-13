import io
import threading
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.core.config import get_settings
from tests.conftest import Client, login, make_user

PDF = b"%PDF-1.4\n%test\n%%EOF\n"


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
def setup(team):
    boss = as_user("boss")
    t = boss.post("/api/tasks", json={"title": "Meta Ads Campaign", "assignee_ids": [team["hitesh"].id]}).json()
    return boss, as_user("hitesh.sharma"), t


def test_conversation_flow(setup, team, db):
    boss, emp, t = setup
    url = f"/api/tasks/{t['id']}/comments"
    m1 = boss.post(url, json={"body": "Campaign testing kab tak complete ho jayegi?"})
    assert m1.status_code == 201
    m1 = m1.json()
    assert m1["author"]["id"] == team["admin"].id and m1["author"]["role"] == "admin"

    m2 = emp.post(url, json={"body": "Sir, testing aaj evening tak complete ho jayegi.", "parent_id": m1["id"]}).json()
    assert m2["parent"]["id"] == m1["id"] and m2["parent"]["author_name"]

    th = boss.get(url).json()
    assert [m["id"] for m in th["items"]] == [m1["id"], m2["id"]]  # chronological
    # Boss has not read Hitesh's reply yet; Hitesh read up to his own message.
    reads = {r["user"]["id"]: r["last_read_comment_id"] for r in th["reads"]}
    assert reads[team["hitesh"].id] == m2["id"] and reads[team["admin"].id] == m1["id"]

    convs = boss.get("/api/conversations").json()
    assert convs[0]["task_id"] == t["id"] and convs[0]["unread"] == 1 and convs[0]["awaiting_admin_reply"] is True
    assert boss.get("/api/dashboard/admin").json()["awaiting_boss_response"] == 1

    assert boss.post(f"{url}/read", json={"last_read_comment_id": m2["id"]}).status_code == 204
    assert boss.get("/api/conversations").json()[0]["unread"] == 0

    assert emp.get("/api/dashboard/me").json()["recent_messages"][0]["id"] == m1["id"]
    notes = db.execute(text("SELECT user_id FROM notifications WHERE type='message.new'")).scalars().all()
    assert team["admin"].id in notes and team["hitesh"].id in notes


def test_other_employee_cannot_read_or_post(setup):
    boss, emp, t = setup
    boss.post(f"/api/tasks/{t['id']}/comments", json={"body": "Private"})
    other = as_user("satish")
    assert other.get(f"/api/tasks/{t['id']}/comments").status_code == 404
    assert other.post(f"/api/tasks/{t['id']}/comments", json={"body": "hi"}).status_code == 404
    assert other.get("/api/conversations").json() == []


def test_messages_do_not_mix_between_tasks(setup, team):
    boss, emp, t = setup
    t2 = boss.post("/api/tasks", json={"title": "Second", "assignee_ids": [team["hitesh"].id]}).json()
    m = boss.post(f"/api/tasks/{t['id']}/comments", json={"body": "For task one"}).json()
    assert boss.get(f"/api/tasks/{t2['id']}/comments").json()["items"] == []
    # Cannot reply across tasks.
    r = boss.post(f"/api/tasks/{t2['id']}/comments", json={"body": "x", "parent_id": m["id"]})
    assert r.status_code == 400


def test_edit_delete_keep_audit_trail(setup, team, db):
    boss, emp, t = setup
    m = emp.post(f"/api/tasks/{t['id']}/comments", json={"body": "Report attachd"}).json()
    assert boss.patch(f"/api/comments/{m['id']}", json={"body": "hack"}).status_code == 403
    r = emp.patch(f"/api/comments/{m['id']}", json={"body": "Report attached"})
    assert r.json()["body"] == "Report attached" and r.json()["edited_at"]
    r = emp.delete(f"/api/comments/{m['id']}")
    assert r.json()["body"] is None and r.json()["deleted_at"]
    # Still present in the thread as a deleted placeholder, never silently removed.
    items = boss.get(f"/api/tasks/{t['id']}/comments").json()["items"]
    assert items[0]["id"] == m["id"] and items[0]["body"] is None
    revs = boss.get(f"/api/comments/{m['id']}/revisions").json()
    assert [(x["action"], x["previous_body"]) for x in revs] == [("edit", "Report attachd"), ("delete", "Report attached")]
    assert emp.get(f"/api/comments/{m['id']}/revisions").status_code == 403
    # Revisions are append-only in the database.
    with pytest.raises(Exception):
        db.execute(text("DELETE FROM task_comment_revisions"))
    db.rollback()


def test_edit_window(setup, db):
    boss, emp, t = setup
    m = emp.post(f"/api/tasks/{t['id']}/comments", json={"body": "old"}).json()
    db.execute(text("UPDATE task_comments SET created_at = now() - interval '2 days' WHERE id=:i"), {"i": m["id"]})
    db.commit()
    assert emp.patch(f"/api/comments/{m['id']}", json={"body": "new"}).status_code == 403


def test_message_with_attachment_and_search(setup):
    boss, emp, t = setup
    up = emp.post(
        f"/api/tasks/{t['id']}/attachments",
        files={"file": ("testing-report.pdf", io.BytesIO(PDF), "application/pdf")},
        data={"category": "message"},
    ).json()
    m = emp.post(f"/api/tasks/{t['id']}/comments", json={"body": "Report attached.", "attachment_ids": [up["id"]]}).json()
    assert [a["original_filename"] for a in m["attachments"]] == ["testing-report.pdf"]
    # The same file cannot be attached twice or by someone else.
    assert boss.post(f"/api/tasks/{t['id']}/comments", json={"body": "x", "attachment_ids": [up["id"]]}).status_code == 400
    boss.post(f"/api/tasks/{t['id']}/comments", json={"body": "Please share the testing report."})
    hits = boss.get(f"/api/tasks/{t['id']}/comments/search", params={"q": "report"}).json()
    assert len(hits) == 2
    assert boss.get(f"/api/tasks/{t['id']}/comments/search", params={"q": "zzz"}).json() == []


def test_pagination(setup):
    boss, emp, t = setup
    url = f"/api/tasks/{t['id']}/comments"
    ids = [boss.post(url, json={"body": f"msg {i}"}).json()["id"] for i in range(7)]
    page = boss.get(url, params={"limit": 3}).json()
    assert [m["id"] for m in page["items"]] == ids[-3:] and page["has_more"] is True
    older = boss.get(url, params={"limit": 3, "before_id": ids[-3]}).json()
    assert [m["id"] for m in older["items"]] == ids[1:4]
    newer = boss.get(url, params={"after_id": ids[4]}).json()
    assert [m["id"] for m in newer["items"]] == ids[5:]


def test_websocket_requires_login_and_origin(setup):
    boss, emp, t = setup
    token = emp.cookies.get(get_settings().session_cookie_name)
    from starlette.websockets import WebSocketDisconnect

    raw = Client(_app())
    with pytest.raises(WebSocketDisconnect):
        with raw.websocket_connect("/api/ws", headers={"origin": "http://testserver"}) as ws:
            ws.receive_json()
    with pytest.raises(WebSocketDisconnect):
        with raw.websocket_connect(
            "/api/ws", headers={"origin": "https://evil.example", "cookie": f"{get_settings().session_cookie_name}={token}"}
        ) as ws:
            ws.receive_json()


def test_websocket_receives_new_messages(setup, team):
    boss, emp, t = setup
    name = get_settings().session_cookie_name
    token = emp.cookies.get(name)
    raw = Client(_app())
    with raw.websocket_connect("/api/ws", headers={"origin": "http://testserver", "cookie": f"{name}={token}"}) as ws:
        assert ws.receive_json()["type"] == "hello"
        got: list = []

        def reader():
            while True:
                ev = ws.receive_json()
                got.append(ev)
                if ev.get("type") == "message.created":
                    return

        th = threading.Thread(target=reader, daemon=True)
        th.start()
        boss.post(f"/api/tasks/{t['id']}/comments", json={"body": "Please share the testing report."})
        th.join(timeout=timedelta(seconds=10).total_seconds())
        created = [e for e in got if e.get("type") == "message.created"]
        assert created, f"no live event received: {got}"
        assert created[0]["task_id"] == t["id"]
        assert created[0]["message"]["body"] == "Please share the testing report."
