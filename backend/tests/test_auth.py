import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.models.enums import UserRole
from tests.conftest import PASSWORD, Client, login, make_user


def test_login_sets_httponly_session_cookie(client, admin):
    r = login(client, "boss")
    assert r.status_code == 200
    body = r.json()
    assert body["user"]["username"] == "boss"
    assert "password_hash" not in body["user"]
    set_cookie = " ".join(r.headers.get_list("set-cookie"))
    assert get_settings().session_cookie_name in set_cookie
    assert "HttpOnly" in set_cookie
    assert "samesite=lax" in set_cookie.lower()


def test_wrong_password_and_unknown_user_get_same_message(client, admin):
    a = login(client, "boss", "Wrong-pass-99")
    b = login(client, "nobody", "Wrong-pass-99")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_username_is_case_insensitive(client, admin):
    assert login(client, "  BOSS ").status_code == 200


def test_inactive_user_cannot_log_in(client, db):
    user = make_user(db, "ginika")
    user.is_active = False
    db.commit()
    assert login(client, "ginika").status_code == 401


def test_login_is_rate_limited(client, admin):
    for _ in range(get_settings().login_rate_limit_attempts):
        assert login(client, "boss", "Wrong-pass-99").status_code == 401
    r = login(client, "boss")  # even the correct password is refused now
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_username_limit_applies_across_addresses(client, admin):
    from app.api.routes.auth import login_limiter

    # Simulate attempts from many addresses: only the per-username limit is shared.
    for _ in range(get_settings().login_rate_limit_attempts * 2):
        login_limiter.clear()
        assert login(client, "boss", "Wrong-pass-99").status_code == 401
    login_limiter.clear()
    assert login(client, "boss").status_code == 429


def test_protected_endpoint_requires_login(client):
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/users").status_code == 401


def test_forged_cookie_is_rejected(client, admin):
    client.cookies.set(get_settings().session_cookie_name, "not-a-real-token")
    assert client.get("/api/auth/me").status_code == 401


def test_state_changing_request_requires_csrf_header(admin_client):
    admin_client.auto_csrf = False
    r = admin_client.post("/api/auth/logout")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "csrf_failed"
    admin_client.auto_csrf = True
    r = admin_client.post("/api/auth/logout", headers={"X-CSRF-Token": "bogus"})
    assert r.status_code == 403
    assert admin_client.get("/api/auth/me").status_code == 200  # still logged in


def test_logout_revokes_session_server_side(admin_client):
    old_cookie = admin_client.cookies.get(get_settings().session_cookie_name)
    assert admin_client.post("/api/auth/logout").status_code == 204
    # Re-using the old cookie value must not work.
    admin_client.cookies.set(get_settings().session_cookie_name, old_cookie)
    assert admin_client.get("/api/auth/me").status_code == 401


def test_temporary_password_must_be_changed_first(client, db):
    make_user(db, "satish", must_change=True)
    r = login(client, "satish")
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    assert client.get("/api/auth/me").status_code == 200
    r = client.get("/api/departments")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "password_change_required"

    weak = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert weak.status_code == 400

    ok = client.post(
        "/api/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "Brand-New-Pass-7"},
    )
    assert ok.status_code == 200
    assert ok.json()["must_change_password"] is False
    assert client.get("/api/departments").status_code == 200


def test_password_change_signs_out_other_devices(db, admin):
    with Client(app_ref()) as phone, Client(app_ref()) as laptop:
        login(phone, "boss")
        login(laptop, "boss")
        r = laptop.post(
            "/api/auth/change-password",
            json={"current_password": PASSWORD, "new_password": "Another-Pass-88"},
        )
        assert r.status_code == 200
        assert laptop.get("/api/auth/me").status_code == 200
        assert phone.get("/api/auth/me").status_code == 401


def test_password_is_stored_as_argon2_hash(db, admin):
    stored = db.execute(text("SELECT password_hash FROM users WHERE username='boss'")).scalar()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


def test_session_token_is_stored_hashed(admin_client, db):
    token = admin_client.cookies.get(get_settings().session_cookie_name)
    rows = db.execute(text("SELECT token_hash FROM user_sessions")).scalars().all()
    assert token not in rows and len(rows[0]) == 64


def test_activity_log_is_append_only(admin_client, db):
    assert db.execute(text("SELECT count(*) FROM task_activity_logs")).scalar() >= 1
    with pytest.raises(DBAPIError):
        db.execute(text("UPDATE task_activity_logs SET action = 'tampered'"))
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(text("DELETE FROM task_activity_logs"))
    db.rollback()


def test_login_and_logout_are_audited(admin_client, db):
    admin_client.post("/api/auth/logout")
    actions = db.execute(text("SELECT action FROM task_activity_logs ORDER BY id")).scalars().all()
    assert "auth.login" in actions and "auth.logout" in actions


def app_ref():
    from app.main import app

    return app


def test_unknown_route_returns_json_error(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert "error" in r.json()


def test_admin_role_value():
    assert UserRole.ADMIN == "admin"
