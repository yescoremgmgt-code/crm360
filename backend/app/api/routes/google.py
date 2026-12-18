"""v2.76: connect the company Google account (Gmail + Drive) - Boss only."""
from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from app.api.deps import AdminUser, DbDep
from app.core.config import get_settings
from app.services import google_api as svc
from app.services.errors import ServiceError

router = APIRouter(prefix="/google", tags=["google"])


def _base(request: Request) -> str:
    s = get_settings()
    if s.public_base_url:
        return s.public_base_url.rstrip("/")
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or "localhost"
    scheme = "http" if host.startswith(("localhost", "127.")) else "https"
    return f"{scheme}://{host}"


def redirect_uri(request: Request) -> str:
    return _base(request) + "/api/google/callback"


class ClientIn(BaseModel):
    client_id: str = Field(max_length=200)
    client_secret: str | None = Field(default=None, max_length=200)


class TestIn(BaseModel):
    to: str = Field(min_length=5, max_length=200)


@router.get("/status")
def status(request: Request, admin: AdminUser, db: DbDep) -> dict:
    return {**svc.status(db), "redirect_uri": redirect_uri(request)}


@router.put("/client")
def save_client(payload: ClientIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    out = svc.save_client(db, admin, payload.client_id, payload.client_secret)
    db.commit()
    return {**out, "redirect_uri": redirect_uri(request)}


@router.post("/connect")
def connect(request: Request, admin: AdminUser, db: DbDep) -> dict:
    url = svc.auth_url(db, admin, redirect_uri(request))
    db.commit()
    return {"url": url}


@router.get("/callback")
def callback(request: Request, db: DbDep, code: str | None = None, state: str | None = None, error: str | None = None):
    """Google sends the browser back here after the Boss allowed access."""
    back = _base(request) + "/admin/settings"
    if error or not code:
        return RedirectResponse(f"{back}?google=error#email-drive", status_code=303)
    try:
        svc.finish(db, code, state or "", redirect_uri(request))
        db.commit()
    except ServiceError:
        db.rollback()
        return RedirectResponse(f"{back}?google=error#email-drive", status_code=303)
    return RedirectResponse(f"{back}?google=connected#email-drive", status_code=303)


@router.post("/disconnect")
def disconnect(admin: AdminUser, db: DbDep) -> dict:
    out = svc.disconnect(db, admin)
    db.commit()
    return out


@router.post("/test")
def test(payload: TestIn, admin: AdminUser, db: DbDep) -> dict:
    """Send a short test e-mail from the company Gmail."""
    svc.send_mail(db, to=payload.to.strip(), subject="CRM 360 test e-mail",
                  html="<p>This is a test from Yes Print CRM 360. E-mail sending works.</p>",
                  text="This is a test from Yes Print CRM 360. E-mail sending works.", attachments=[])
    return {"ok": True}
