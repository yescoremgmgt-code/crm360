"""v2.15: rate calculator (file covers) and the Boss's rate card."""
from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import CurrentUser, DbDep
from app.services import rates as svc

router = APIRouter(tags=["rates"])


class CalcIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int | None = Field(default=None, ge=1, le=10_000_000)
    sides: str | None = Field(default=None, pattern="^(single|both)$")
    lamination: str | None = Field(default=None, pattern="^(gloss|matt)$")
    fitting: str | None = Field(default=None, pattern="^(plain|pocket|clip|pocket_clip)$")


@router.get("/rates/meta")
def meta(user: CurrentUser) -> dict:
    return {
        "can_use": svc.can_use(user), "sees_costs": svc.sees_costs(user), "can_edit": svc.base.is_admin(user),
        "sides": svc.SIDES, "laminations": svc.LAMINATIONS, "fittings": svc.FITTINGS,
    }


@router.post("/rates/file-cover")
def file_cover(payload: CalcIn, user: CurrentUser, db: DbDep) -> dict:
    return svc.calculate(db, user, payload.model_dump())


@router.get("/rates/card")
def get_card(user: CurrentUser, db: DbDep) -> dict:
    if not svc.sees_costs(user):
        from app.services.errors import ForbiddenError

        raise ForbiddenError("Only the Boss and management can see the rate card.")
    return svc.card_out(db)


@router.put("/rates/card")
def set_card(values: dict[str, str | float | int | None], user: CurrentUser, db: DbDep) -> dict:
    out = svc.set_card(db, user, values)
    db.commit()
    return out
