from app.api.routes.ws import origin_allowed
from tests.conftest import Client, login, make_user


def _app():
    from app.main import app

    return app


def as_user(username):
    c = Client(_app())
    c.__enter__()
    assert login(c, username).status_code == 200
    return c


def test_sessions_list_and_revoke(admin):
    phone = as_user("boss")
    laptop = as_user("boss")
    sessions = laptop.get("/api/auth/sessions").json()
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    current = next(s for s in sessions if s["current"])
    assert laptop.post(f"/api/auth/sessions/{current['id']}/revoke").status_code == 400
    assert laptop.post("/api/auth/sessions/revoke-others").status_code == 204
    assert phone.get("/api/auth/me").status_code == 401
    assert laptop.get("/api/auth/me").status_code == 200


def test_cannot_revoke_someone_elses_session(admin, db):
    make_user(db, "satish")
    emp = as_user("satish")
    boss = as_user("boss")
    sid = boss.get("/api/auth/sessions").json()[0]["id"]
    assert emp.post(f"/api/auth/sessions/{sid}/revoke").status_code == 404


def test_departments_admin(admin, db):
    boss = as_user("boss")
    r = boss.post("/api/settings/departments", json={"name": "Yes To Pharma Leads"})
    assert r.status_code == 201 and r.json()["code"]
    assert boss.post("/api/settings/departments", json={"name": "yes to pharma leads"}).status_code == 400
    did = r.json()["id"]
    assert boss.patch(f"/api/settings/departments/{did}", json={"name": "Pharma Leads"}).json()["name"] == "Pharma Leads"
    make_user(db, "satish")
    emp = as_user("satish")
    assert emp.post("/api/settings/departments", json={"name": "Hack"}).status_code == 403
    assert emp.get("/api/settings/departments").status_code == 403


def test_system_status_admin_only(admin, db):
    boss = as_user("boss")
    st = boss.get("/api/system/status").json()
    assert st["version"] == "1.0.0" and st["database_bytes"] > 0 and st["counts"]["users"] == 1
    make_user(db, "satish")
    assert as_user("satish").get("/api/system/status").status_code == 403
    assert as_user("satish").post("/api/system/backup").status_code == 403


def test_websocket_origin_rules():
    assert origin_allowed("https://yescore.dpdns.org", "yescore.dpdns.org")
    # Cloudflare Tunnel may rewrite Host; the forwarded host still identifies the site.
    assert origin_allowed("https://yescore.dpdns.org", "localhost:8000", "yescore.dpdns.org")
    assert not origin_allowed("https://evil.example", "localhost:8000", "yescore.dpdns.org")
    assert not origin_allowed(None, "yescore.dpdns.org")
    assert origin_allowed("http://localhost:3000", "localhost:8000")
