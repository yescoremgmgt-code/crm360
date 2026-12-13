"""v2.59: each user's own side menu — the order of the items and which ones are hidden (saved per login)."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep
from app.models import AppSetting

router = APIRouter(tags=["menu"])
ALWAYS = ("/dashboard", "/notifications")  # always shown, can't be hidden


def _key(uid: int) -> str:
    return f"menu:{uid}"


class MenuIn(BaseModel):
    order: list[str] = Field(default_factory=list, max_length=200)
    hidden: list[str] = Field(default_factory=list, max_length=200)


def _clean(xs: list[str]) -> list[str]:
    out = []
    for x in xs:
        x = (x or "").strip()[:200]
        if x.startswith("/") and x not in out:
            out.append(x)
    return out


@router.get("/me/menu")
def get_menu(user: CurrentUser, db: DbDep) -> dict:
    s = db.get(AppSetting, _key(user.id))
    v = s.value if s else {}
    return {"order": v.get("order", []), "hidden": v.get("hidden", [])}


@router.put("/me/menu")
def put_menu(payload: MenuIn, user: CurrentUser, db: DbDep) -> dict:
    order = _clean(payload.order)
    hidden = [h for h in _clean(payload.hidden) if not h.endswith(ALWAYS)]
    s = db.get(AppSetting, _key(user.id))
    if not order and not hidden:  # reset to the normal menu
        if s:
            db.delete(s)
    elif s:
        s.value = {"order": order, "hidden": hidden}
        s.updated_by_id = user.id
    else:
        db.add(AppSetting(key=_key(user.id), value={"order": order, "hidden": hidden}, updated_by_id=user.id))
    db.commit()
    return {"order": order, "hidden": hidden}
