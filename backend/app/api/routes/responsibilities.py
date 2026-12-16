"""v2.68: Roles & responsibilities."""
from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep, client_ip
from app.services import responsibilities as svc

router = APIRouter(tags=["responsibilities"])


class BodyIn(BaseModel):
    body: str = Field(max_length=20_000)


@router.get("/me/responsibilities")
def mine(user: CurrentUser, db: DbDep) -> dict:
    return svc.get_for(db, user, user.id)


@router.post("/me/responsibilities/ack")
def ack(request: Request, user: CurrentUser, db: DbDep) -> dict:
    out = svc.acknowledge(db, user, ip=client_ip(request))
    db.commit()
    return out


@router.get("/responsibilities/people")
def people(user: CurrentUser, db: DbDep) -> list[dict]:
    return svc.people(db, user)


@router.get("/users/{user_id}/responsibilities")
def of_user(user_id: int, user: CurrentUser, db: DbDep) -> dict:
    return svc.get_for(db, user, user_id, history=True)


@router.put("/users/{user_id}/responsibilities")
def set_for(user_id: int, payload: BodyIn, request: Request, user: CurrentUser, db: DbDep) -> dict:
    out = svc.save(db, user, user_id, payload.body, ip=client_ip(request))
    db.commit()
    return out
