"""v2.119.0: Speed report — pages' load times sent by each person's CRM, and the Boss's report."""
from fastapi import APIRouter
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep
from app.services import perf as svc

router = APIRouter(tags=["perf"])


class SamplesIn(BaseModel):
    samples: list[dict] = Field(default_factory=list, max_length=20)


@router.post("/perf")
def add_samples(payload: SamplesIn, user: CurrentUser, db: DbDep) -> dict:
    n = svc.save(db, user, payload.samples)
    db.commit()
    return {"saved": n}


@router.get("/perf/report")
def perf_report(user: CurrentUser, db: DbDep, days: int = 7, user_id: int | None = None, kind: str | None = None) -> dict:
    return jsonable_encoder(svc.report(db, user, days=days, user_id=user_id, kind=kind))
