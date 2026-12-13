"""Phone push notifications: turn on/off per phone, and a test notification."""
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.api.deps import CurrentUser, DbDep
from app.services import push as svc
from app.services.errors import ServiceError

router = APIRouter(prefix="/push", tags=["push"])


class Keys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=200, pattern=r"^[A-Za-z0-9_\-=]+$")
    auth: str = Field(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_\-=]+$")


class SubscriptionIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2000, pattern=r"^https://")
    keys: Keys


class EndpointIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=2000)


@router.get("/public-key")
async def public_key(user: CurrentUser) -> dict:
    """The key a phone needs to subscribe. Created automatically the first time."""
    return {"key": await run_in_threadpool(svc.public_key), "enabled": svc.enabled()}


@router.get("/status")
def status(user: CurrentUser, db: DbDep) -> dict:
    return {"devices": svc.count_for_user(db, user.id), "enabled": svc.enabled()}


@router.post("/subscribe", status_code=204)
def subscribe(payload: SubscriptionIn, request: Request, user: CurrentUser, db: DbDep) -> Response:
    try:
        svc.subscribe(
            db, user,
            endpoint=payload.endpoint, p256dh=payload.keys.p256dh, auth=payload.keys.auth,
            user_agent=request.headers.get("user-agent"),
        )
    except ValueError as e:
        raise ServiceError(str(e)) from e
    db.commit()
    return Response(status_code=204)


@router.post("/unsubscribe", status_code=204)
def unsubscribe(payload: EndpointIn, user: CurrentUser, db: DbDep) -> Response:
    svc.unsubscribe(db, user, payload.endpoint)
    db.commit()
    return Response(status_code=204)


@router.post("/test", status_code=204)
def test(user: CurrentUser) -> Response:
    """Sends "Notifications are working" to all of my subscribed phones."""
    svc.dispatch([
        (user.id, svc.payload_for(
            title="Yes Print CRM 360 notifications are on",
            body="You'll get new tasks, messages and approvals here, even when the app is closed.",
            link="/", type="push.test", tag="push.test",
        ))
    ])
    return Response(status_code=204)
