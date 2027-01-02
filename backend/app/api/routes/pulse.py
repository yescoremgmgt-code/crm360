"""v2.119.0: one combined background check instead of three separate ones every minute (phones were getting slow).
Returns the unread notification, chat and group counts in one request; the live connection still delivers changes
instantly, this is the safety net."""
from fastapi import APIRouter

from app.api.deps import CurrentUser, DbDep
from app.api.routes.notifications import _unread
from app.services import chat_groups as groups_svc
from app.services import conversations as conv_svc

router = APIRouter(tags=["pulse"])


@router.get("/me/pulse")
def pulse(user: CurrentUser, db: DbDep) -> dict:
    out = {"notifications": _unread(db, user.id)}
    try:
        out["messages"] = sum(c.unread for c in conv_svc.conversations(db, user))
    except Exception:  # noqa: BLE001 — one count failing must not hide the others
        out["messages"] = None
    try:
        out["groups"] = groups_svc.unread_total(db, user)
    except Exception:  # noqa: BLE001
        out["groups"] = None
    return out
