"""v2.3: Speak a task — Boss switch and the voice marker in the Activity Logs."""
from tests.test_tasks import as_user, boss, team  # noqa: F401  (fixtures)


def test_voice_task_created_and_logged(boss, team):
    h = as_user("hitesh.sharma")
    assert h.get("/api/settings/voice-tasks").json()["enabled"] is True
    r = h.post("/api/tasks", json={"title": "Landing page design", "assignee_ids": [team["hitesh"].id], "source": "voice"})
    assert r.status_code == 201, r.text
    feed = boss.get("/api/activity", params={"category": "tasks"}).json()["items"]
    created = next(i for i in feed if i["action"] == "task.created")
    assert created["details"]["source"] == "voice"


def test_boss_switch_blocks_voice_only(boss, team):
    h = as_user("hitesh.sharma")
    assert h.put("/api/settings/voice-tasks", json={"enabled": False}).status_code == 403
    assert boss.put("/api/settings/voice-tasks", json={"enabled": False}).json()["enabled"] is False
    body = {"title": "Banner", "assignee_ids": [team["hitesh"].id]}
    assert h.post("/api/tasks", json={**body, "source": "voice"}).status_code == 403
    assert h.post("/api/tasks", json=body).status_code == 201  # typing still works


def test_ai_tidy_falls_back_without_key(boss, team, monkeypatch):
    from app.services import voice_ai

    monkeypatch.setattr(voice_ai, "configured", lambda: False)
    h = as_user("hitesh.sharma")
    r = h.post("/api/voice-tasks/tidy", json={"text": "Rahul ko kal tak banner bhejna hai"})
    assert r.status_code == 200 and r.json()["ok"] is False


def test_ai_tidy_uses_ai_and_checks_numbers(boss, team, monkeypatch):
    import json

    from app.services import voice_ai

    monkeypatch.setattr(voice_ai, "configured", lambda: True)
    reply = {"title": "Send banner design", "description": "Banner for 50 clinics.", "milestones": []}
    monkeypatch.setattr(voice_ai, "_call", lambda text, lang: {"choices": [{"message": {"content": json.dumps(reply)}}]})
    h = as_user("hitesh.sharma")
    ok = h.post("/api/voice-tasks/tidy", json={"text": "50 clinics ke liye banner design bhejna hai"}).json()
    assert ok["ok"] is True and ok["title"] == "Send banner design"
    bad = h.post("/api/voice-tasks/tidy", json={"text": "banner design bhejna hai"}).json()
    assert bad["ok"] is False  # "50" was never said
