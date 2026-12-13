"""Phone push notifications."""
import base64
import os

from tests.test_tasks import as_user, boss, create, team  # noqa: F401  (fixtures)


def _sub(n=1):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    pub = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()  # noqa: E731
    return {
        "endpoint": f"https://fcm.googleapis.com/fcm/send/test-{n}-{os.urandom(4).hex()}",
        "keys": {"p256dh": b(pub), "auth": b(os.urandom(16))},
    }


def test_subscribe_status_and_unsubscribe(boss, team):
    h = as_user("hitesh.sharma")
    assert h.get("/api/push/public-key").status_code == 200
    s = _sub()
    assert h.post("/api/push/subscribe", json=s).status_code == 204
    assert h.post("/api/push/subscribe", json=s).status_code == 204  # same phone twice = one row
    assert h.get("/api/push/status").json()["devices"] == 1
    assert h.post("/api/push/unsubscribe", json={"endpoint": s["endpoint"]}).status_code == 204
    assert h.get("/api/push/status").json()["devices"] == 0


def test_rejects_non_https_and_bad_keys(boss, team):
    h = as_user("hitesh.sharma")
    bad = _sub()
    bad["endpoint"] = "http://evil.example/push/123456789"
    assert h.post("/api/push/subscribe", json=bad).status_code == 422
    bad = _sub()
    bad["keys"]["p256dh"] = "short"
    assert h.post("/api/push/subscribe", json=bad).status_code == 422


def test_new_task_and_message_queue_a_push(boss, team, monkeypatch):
    import app.services.push as push

    sent = []
    monkeypatch.setattr(push, "dispatch", lambda msgs: sent.extend(msgs))
    t = create(boss, [team["hitesh"].id])
    assert any(uid == team["hitesh"].id and p["type"] == "task.assigned" for uid, p in sent)
    assert all(p["url"].startswith("/employee/tasks/") for uid, p in sent if uid == team["hitesh"].id)

    sent.clear()
    r = boss.post(f"/api/tasks/{t['id']}/comments", json={"body": "Please start today"})
    assert r.status_code in (200, 201), r.text
    assert [(uid, p["type"]) for uid, p in sent] == [(team["hitesh"].id, "message.new")]


def test_deactivation_removes_phones(boss, team):
    h = as_user("hitesh.sharma")
    h.post("/api/push/subscribe", json=_sub())
    from app.core.database import SessionLocal
    from app.services.push import count_for_user

    r = boss.post(f"/api/users/{team['hitesh'].id}/active", json={"is_active": False})
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        assert count_for_user(db, team["hitesh"].id) == 0
