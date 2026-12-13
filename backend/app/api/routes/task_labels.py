"""v2.19: personal task labels and stars."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.api.deps import CurrentUser, DbDep
from app.services import task_labels as svc

router = APIRouter(tags=["task-labels"])


class LabelIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    color: str | None = Field(default=None, max_length=12)


class TaskLabelsIn(BaseModel):
    label_ids: list[int] = Field(default_factory=list, max_length=40)


class StarIn(BaseModel):
    starred: bool


@router.get("/task-labels")
def labels(user: CurrentUser, db: DbDep, everyone: bool = False) -> dict:
    return {"labels": svc.list_labels(db, user, everyone=everyone), "colors": list(svc.COLORS)}


@router.post("/task-labels", status_code=201)
def create_label(payload: LabelIn, user: CurrentUser, db: DbDep) -> dict:
    lb = svc.create_label(db, user, payload.name, payload.color)
    db.commit()
    return svc.label_out(lb)


@router.put("/task-labels/{label_id}")
def update_label(label_id: int, payload: LabelIn, user: CurrentUser, db: DbDep) -> dict:
    lb = svc.update_label(db, user, label_id, payload.name, payload.color)
    db.commit()
    return svc.label_out(lb)


@router.delete("/task-labels/{label_id}", status_code=204)
def delete_label(label_id: int, user: CurrentUser, db: DbDep) -> None:
    svc.delete_label(db, user, label_id)
    db.commit()


@router.put("/tasks/{task_id}/my-labels")
def set_labels(task_id: int, payload: TaskLabelsIn, user: CurrentUser, db: DbDep) -> dict:
    out = svc.set_task_labels(db, user, task_id, payload.label_ids)
    db.commit()
    return {"labels": out}


@router.put("/tasks/{task_id}/star")
def set_star(task_id: int, payload: StarIn, user: CurrentUser, db: DbDep) -> dict:
    out = svc.set_star(db, user, task_id, payload.starred)
    db.commit()
    return {"starred": out}
