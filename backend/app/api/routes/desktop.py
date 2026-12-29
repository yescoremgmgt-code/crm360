"""v2.72: Windows desktop alerts — linking PCs (logged-in user) and the alerts feed (PC code in X-Desktop-Token)."""
from fastapi import APIRouter, Header, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import desktop_alerts as svc

router = APIRouter(tags=["desktop"])


class LinkIn(BaseModel):
    name: str = Field(default="My PC", max_length=80)


class CallIn(BaseModel):
    outcome: str = Field(pattern=r"^(connected|not_connected)$")
    remarks: str = Field(min_length=2, max_length=1000)


@router.get("/me/desktop-devices")
def my_devices(user: CurrentUser, db: DbDep) -> list[dict]:
    return svc.devices(db, user)


@router.post("/me/desktop-devices")
def link_device(payload: LinkIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    out = svc.link(db, user, payload.name, ip=client_ip(request))
    db.commit()
    return out


@router.delete("/me/desktop-devices/{device_id}")
def unlink_device(device_id: int, request: Request, user: CurrentUser, db: DbDep) -> dict:
    svc.unlink(db, user, device_id, ip=client_ip(request))
    db.commit()
    return {"ok": True}


@router.get("/desktop/alerts")
def desktop_alerts(db: DbDep, x_desktop_token: str | None = Header(default=None)) -> dict:
    user = svc.auth(db, x_desktop_token)
    out = svc.alerts(db, user)
    db.commit()  # last seen
    return out


@router.post("/desktop/orders/{order_id}/call")
def desktop_call(order_id: int, payload: CallIn, request: Request, db: DbDep,
                 x_desktop_token: str | None = Header(default=None)) -> dict:
    user = svc.auth(db, x_desktop_token)
    svc.log_call(db, user, order_id, payload.outcome, payload.remarks, ip=client_ip(request))
    db.commit()
    return {"ok": True}


# ----------------------------------------------------------------------------- v2.103: the CRM 360 Windows app

@router.get("/desktop/app/version")
def app_version() -> dict:
    """Public: the newest CRM360.exe built on this server (the app checks this to update itself)."""
    v = svc.app_version()
    return {"version": v, "url": "/api/desktop/app/CRM360.exe" if v else None}


@router.get("/desktop/app/CRM360.exe")
def app_download():
    from app.services.errors import NotFoundError

    f = svc.app_dir() / "CRM360.exe"
    if not f.is_file():
        raise NotFoundError("The Windows app hasn't been built on the server yet.")
    return FileResponse(f, media_type="application/vnd.microsoft.portable-executable", filename="CRM360.exe",
                        headers={"Cache-Control": "no-store"})
