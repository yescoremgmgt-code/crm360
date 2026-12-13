"""v2.19: personal task labels and stars.

- Each person makes their own labels (name + colour) and puts them on tasks they can see.
  Labels are personal: someone else's labels never change the task and don't show to other staff.
- The Boss can see everyone's labels (in the task list and in the label filter).
- A star pins a task to the top of that person's own list.
"""
from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import Task, TaskLabel, TaskLabelLink, TaskStar, User
from app.models.enums import UserRole
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

COLORS = ("blue", "green", "amber", "red", "purple", "pink", "teal", "slate")
MAX_LABELS = 40


def is_boss(user: User) -> bool:
    return user.role == UserRole.ADMIN.value


def label_out(lb: TaskLabel, owner: User | None = None, count: int | None = None) -> dict:
    out = {"id": lb.id, "name": lb.name, "color": lb.color, "owner_id": lb.owner_id}
    if owner is not None:
        out["owner_name"] = owner.full_name
    if count is not None:
        out["tasks"] = count
    return out


def list_labels(db: Session, user: User, *, everyone: bool = False) -> list[dict]:
    """Your labels (with how many open tasks each has). The Boss can ask for everyone's."""
    counts = dict(db.execute(select(TaskLabelLink.label_id, func.count()).join(Task, Task.id == TaskLabelLink.task_id)
                             .where(Task.archived_at.is_(None)).group_by(TaskLabelLink.label_id)).all())
    q = select(TaskLabel, User).join(User, User.id == TaskLabel.owner_id)
    if not (everyone and is_boss(user)):
        q = q.where(TaskLabel.owner_id == user.id)
    rows = db.execute(q.order_by(User.full_name, func.lower(TaskLabel.name))).all()
    return [label_out(lb, owner, counts.get(lb.id, 0)) for lb, owner in rows]


def _clean(name: str | None, color: str | None) -> tuple[str, str]:
    name = " ".join((name or "").split())
    if not name:
        raise ServiceError("Give the label a name.", field="name")
    if len(name) > 40:
        raise ServiceError("Keep the label name under 40 letters.", field="name")
    color = color if color in COLORS else "blue"
    return name, color


def _own(db: Session, user: User, label_id: int) -> TaskLabel:
    lb = db.get(TaskLabel, label_id)
    if lb is None:
        raise NotFoundError("Label not found.")
    if lb.owner_id != user.id:
        raise ForbiddenError("You can only change your own labels.")
    return lb


def _dupe(db: Session, user: User, name: str, skip: int | None = None) -> None:
    q = select(TaskLabel.id).where(TaskLabel.owner_id == user.id, func.lower(TaskLabel.name) == name.lower())
    found = db.scalar(q)
    if found and found != skip:
        raise ServiceError("You already have a label with this name.", field="name")


def create_label(db: Session, user: User, name: str, color: str | None) -> TaskLabel:
    name, color = _clean(name, color)
    if (db.scalar(select(func.count()).select_from(TaskLabel).where(TaskLabel.owner_id == user.id)) or 0) >= MAX_LABELS:
        raise ServiceError(f"You can have up to {MAX_LABELS} labels. Delete one you don't use.")
    _dupe(db, user, name)
    lb = TaskLabel(owner_id=user.id, name=name, color=color)
    db.add(lb)
    db.flush()
    return lb


def update_label(db: Session, user: User, label_id: int, name: str, color: str | None) -> TaskLabel:
    lb = _own(db, user, label_id)
    name, color = _clean(name, color)
    _dupe(db, user, name, skip=lb.id)
    lb.name, lb.color = name, color
    db.flush()
    return lb


def delete_label(db: Session, user: User, label_id: int) -> None:
    """Deleting a label only removes the label; the tasks stay as they are."""
    lb = _own(db, user, label_id)
    db.delete(lb)
    db.flush()


def _visible_task(db: Session, user: User, task_id: int) -> Task:
    from app.services.tasks import get_task_for_user

    return get_task_for_user(db, user, task_id)  # raises if the person can't see it


def set_task_labels(db: Session, user: User, task_id: int, label_ids: list[int]) -> list[dict]:
    """Replace YOUR labels on a task (other people's labels on it are untouched)."""
    task = _visible_task(db, user, task_id)
    ids = sorted(set(int(i) for i in label_ids))
    mine = {lb.id: lb for lb in db.scalars(select(TaskLabel).where(TaskLabel.owner_id == user.id))}
    bad = [i for i in ids if i not in mine]
    if bad:
        raise ServiceError("You can only use your own labels.")
    db.execute(delete(TaskLabelLink).where(TaskLabelLink.task_id == task.id,
                                           TaskLabelLink.label_id.in_(list(mine.keys()) or [0])))
    for i in ids:
        db.add(TaskLabelLink(label_id=i, task_id=task.id))
    db.flush()
    return [label_out(mine[i]) for i in ids]


def set_star(db: Session, user: User, task_id: int, starred: bool) -> bool:
    task = _visible_task(db, user, task_id)
    have = db.get(TaskStar, (user.id, task.id))
    if starred and have is None:
        db.add(TaskStar(user_id=user.id, task_id=task.id))
    elif not starred and have is not None:
        db.delete(have)
    db.flush()
    return starred


def list_extras(db: Session, user: User, task_ids: list[int]) -> dict:
    """For a page of tasks: my labels, my stars and (Boss only) everyone else's labels."""
    if not task_ids:
        return {"labels": {}, "starred": [], "team_labels": {}}
    rows = db.execute(select(TaskLabelLink.task_id, TaskLabel, User).join(TaskLabel, TaskLabel.id == TaskLabelLink.label_id)
                      .join(User, User.id == TaskLabel.owner_id)
                      .where(TaskLabelLink.task_id.in_(task_ids))
                      .order_by(func.lower(TaskLabel.name))).all()
    mine: dict[int, list[dict]] = {}
    team: dict[int, list[dict]] = {}
    for tid, lb, owner in rows:
        if lb.owner_id == user.id:
            mine.setdefault(tid, []).append(label_out(lb))
        elif is_boss(user):
            team.setdefault(tid, []).append(label_out(lb, owner))
    starred = list(db.scalars(select(TaskStar.task_id).where(TaskStar.user_id == user.id, TaskStar.task_id.in_(task_ids))))
    return {"labels": mine, "starred": starred, "team_labels": team}


def label_condition(db: Session, user: User, label_id: int):
    lb = db.get(TaskLabel, label_id)
    if lb is None or (lb.owner_id != user.id and not is_boss(user)):
        raise NotFoundError("Label not found.")
    return Task.id.in_(select(TaskLabelLink.task_id).where(TaskLabelLink.label_id == label_id))


def starred_condition(user: User):
    return Task.id.in_(select(TaskStar.task_id).where(TaskStar.user_id == user.id))
