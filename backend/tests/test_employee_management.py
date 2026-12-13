from app.models.enums import UserRole
from tests.conftest import Client, login, make_user


def _app():
    from app.main import app

    return app


def test_employee_cannot_use_admin_endpoints(employee_client, admin):
    assert employee_client.get("/api/users").status_code == 403
    assert employee_client.get(f"/api/users/{admin.id}").status_code == 403
    r = employee_client.post("/api/users", json={"full_name": "X Y", "username": "xy"})
    assert r.status_code == 403
    assert employee_client.post(f"/api/users/{admin.id}/reset-password").status_code == 403
    r = employee_client.post(f"/api/users/{admin.id}/active", json={"is_active": False})
    assert r.status_code == 403


def test_admin_creates_employee_who_must_change_password(admin_client):
    depts = admin_client.get("/api/departments").json()
    r = admin_client.post(
        "/api/users",
        json={
            "full_name": "Aditi 1",
            "username": "Aditi1",
            "designation": "Creative Lead",
            "department_id": depts[0]["id"] if depts else None,
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["slug"] == "aditi-1"
    assert body["user"]["username"] == "aditi1"
    assert body["user"]["role"] == "employee"
    temp = body["temporary_password"]
    assert len(temp) >= 10

    with Client(_app()) as c:
        r = login(c, "aditi1", temp)
        assert r.status_code == 200
        assert r.json()["must_change_password"] is True


def test_employee_role_cannot_be_escalated_via_api(admin_client):
    r = admin_client.post(
        "/api/users", json={"full_name": "Sneaky", "username": "sneaky", "role": "admin"}
    )
    assert r.status_code == 201
    assert r.json()["user"]["role"] == "employee"
    uid = r.json()["user"]["id"]
    r = admin_client.patch(f"/api/users/{uid}", json={"role": "admin"})
    assert r.status_code == 200 and r.json()["role"] == "employee"


def test_duplicate_username_rejected(admin_client, employee):
    r = admin_client.post("/api/users", json={"full_name": "Copy", "username": "hitesh.sharma"})
    assert r.status_code == 400
    assert r.json()["error"]["field"] == "username"


def test_invalid_username_rejected(admin_client):
    r = admin_client.post("/api/users", json={"full_name": "Bad", "username": "has space"})
    assert r.status_code == 422


def test_duplicate_names_get_unique_slugs(admin_client):
    a = admin_client.post("/api/users", json={"full_name": "Aditi", "username": "aditi.a"})
    b = admin_client.post("/api/users", json={"full_name": "Aditi", "username": "aditi.b"})
    assert a.json()["user"]["slug"] == "aditi"
    assert b.json()["user"]["slug"] == "aditi-2"


def test_update_employee_details_is_audited(admin_client, employee):
    r = admin_client.patch(
        f"/api/users/{employee.id}", json={"designation": "Ads Lead", "phone": "9999999999"}
    )
    assert r.status_code == 200
    assert r.json()["designation"] == "Ads Lead"
    log = admin_client.get(f"/api/users/{employee.id}/activity").json()
    updated = [e for e in log if e["action"] == "user.updated"]
    assert updated and updated[0]["details"]["changes"]["designation"]["to"] == "Ads Lead"


def test_reset_password_signs_employee_out(admin_client, employee_client, employee):
    r = admin_client.post(f"/api/users/{employee.id}/reset-password")
    assert r.status_code == 200
    temp = r.json()["temporary_password"]
    assert r.json()["user"]["must_change_password"] is True
    assert employee_client.get("/api/auth/me").status_code == 401
    with Client(_app()) as c:
        assert login(c, "hitesh.sharma", temp).status_code == 200


def test_deactivate_signs_out_and_blocks_login(admin_client, employee_client, employee):
    r = admin_client.post(f"/api/users/{employee.id}/active", json={"is_active": False})
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert employee_client.get("/api/auth/me").status_code == 401
    with Client(_app()) as c:
        assert login(c, "hitesh.sharma").status_code == 401
    r = admin_client.post(f"/api/users/{employee.id}/active", json={"is_active": True})
    assert r.json()["is_active"] is True


def test_admin_cannot_deactivate_self(admin_client, admin):
    r = admin_client.post(f"/api/users/{admin.id}/active", json={"is_active": False})
    assert r.status_code == 400


def test_last_login_is_recorded(admin_client, employee):
    with Client(_app()) as c:
        login(c, "hitesh.sharma")
    r = admin_client.get(f"/api/users/{employee.id}")
    assert r.json()["last_login_at"] is not None


def test_lookup_by_slug(admin_client, db):
    make_user(db, "lallan.kumar")
    r = admin_client.get("/api/users/by-slug/lallan-kumar")
    assert r.status_code == 200 and r.json()["username"] == "lallan.kumar"
    assert admin_client.get("/api/users/by-slug/nobody").status_code == 404


def test_list_filters_by_role(admin_client, employee):
    r = admin_client.get("/api/users", params={"role": "employee"})
    assert [u["username"] for u in r.json()] == ["hitesh.sharma"]
    assert all(u["role"] == UserRole.EMPLOYEE for u in r.json())
