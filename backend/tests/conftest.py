"""Test setup.

Tests run against a real, *separate* PostgreSQL database that is wiped on every run.
Set TEST_DATABASE_URL before running pytest, e.g. (PowerShell):

    $env:TEST_DATABASE_URL = "postgresql+psycopg://coreteam:YOURPASS@localhost:5432/coreteam360_test"
    pytest
"""
import os
from pathlib import Path

import pytest

TEST_URL = os.environ.get("TEST_DATABASE_URL")
if not TEST_URL:
    pytest.exit(
        "TEST_DATABASE_URL is not set. Point it at an EMPTY test database "
        "(never your real one) — see tests/conftest.py.",
        returncode=2,
    )

# Must be set before the app (and its engine) is imported.
os.environ["DATABASE_URL"] = TEST_URL
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("SECRET_KEY", "test-secret-key-" + "x" * 40)
import tempfile  # noqa: E402

os.environ["STORAGE_DIR"] = tempfile.mkdtemp(prefix="ct360-test-storage-")
os.environ["MAX_UPLOAD_MB"] = "1"

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

from app.api.routes.auth import ip_limiter, login_limiter, username_limiter  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.services.users import create_user  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]
PASSWORD = "Correct-Horse-42"


@pytest.fixture(scope="session", autouse=True)
def migrated_database():
    engine = create_engine(TEST_URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", TEST_URL.replace("%", "%%"))
    command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables(migrated_database):
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with migrated_database.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        conn.execute(text("ALTER SEQUENCE task_number_seq RESTART WITH 1"))
    login_limiter.clear()
    ip_limiter.clear()
    username_limiter.clear()


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


def make_user(db, username: str, role: UserRole = UserRole.EMPLOYEE, *, must_change=False):
    user, _ = create_user(
        db,
        actor_id=None,
        full_name=username.replace(".", " ").title(),
        username=username,
        role=role,
        password=PASSWORD,
        must_change_password=must_change,
    )
    db.commit()
    return user


@pytest.fixture
def admin(db):
    return make_user(db, "boss", UserRole.ADMIN)


@pytest.fixture
def employee(db):
    return make_user(db, "hitesh.sharma")


class Client(TestClient):
    """TestClient that sends the CSRF header automatically, like the real frontend."""

    auto_csrf = True

    def request(self, method, url, **kwargs):
        csrf = self.cookies.get(get_settings().csrf_cookie_name)
        if csrf and self.auto_csrf:
            headers = dict(kwargs.pop("headers", None) or {})
            headers.setdefault("X-CSRF-Token", csrf)
            kwargs["headers"] = headers
        return super().request(method, url, **kwargs)


@pytest.fixture
def client():
    with Client(app) as c:
        yield c


def login(client: Client, username: str, password: str = PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


@pytest.fixture
def admin_client(admin):
    with Client(app) as c:
        assert login(c, "boss").status_code == 200
        yield c


@pytest.fixture
def employee_client(employee):
    with Client(app) as c:
        assert login(c, "hitesh.sharma").status_code == 200
        yield c


# v2.9: older order tests don't create payment proofs. Payment checkpoints are switched off for them;
# tests marked @pytest.mark.payment_gates (tests/test_payments.py) run with the real checkpoints.
@pytest.fixture(autouse=True)
def _payment_gates(request, monkeypatch):
    if request.node.get_closest_marker("payment_gates"):
        yield
        return
    from app.services import order_payments as pay

    for name in ("require_attached_for_submit", "require_verified_advance", "require_attached_second",
                 "require_verified_second", "require_verified_final"):
        monkeypatch.setattr(pay, name, lambda *a, **k: None)
    yield


def pytest_configure(config):
    config.addinivalue_line("markers", "payment_gates: run with the real payment checkpoints")
