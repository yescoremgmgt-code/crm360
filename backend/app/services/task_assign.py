"""Employees assigning tasks to other employees. The Boss decides who may assign to whom.

assign_scope on each employee:
  none      default: they can only add tasks for themselves
  selected  only the people and departments listed in task_assign_targets
            (a department includes people who join it later)
  everyone  any active employee
Permissions are one-way, and nobody can assign a task to the Boss.
"""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Department, Task, TaskAssignTarget, User
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import notify

SCOPES = {"none": "Nobody", "selected": "Selected people and departments", "everyone": "Everyone"}


def _is_admin(u: User) -> bool:
    return u.role == UserRole.ADMIN.value


def targets(db: Session, giver_id: int) -> tuple[set[int], set[int]]:
    rows = db.scalars(select(TaskAssignTarget).where(TaskAssignTarget.giver_id == giver_id)).all()
    return {r.user_id for r in rows if r.user_id}, {r.department_id for r in rows if r.department_id}


def can_assign_any(user: User) -> bool:
    return _is_admin(user) or (user.is_active and user.assign_scope in ("selected", "everyone"))


def can_assign(db: Session, giver: User, target: User, *, cache: tuple[set[int], set[int]] | None = None) -> bool:
    """May `giver` put `target` on a task? (Self is always allowed: that's a self-added task.)"""
    if _is_admin(giver):
        return True
    if target.id == giver.id:
        return True
    if target.role != UserRole.EMPLOYEE.value or not target.is_active or target.deleted_at is not None:
        return False
    if giver.assign_scope == "everyone":
        return True
    if giver.assign_scope != "selected":
        return False
    users, depts = cache or targets(db, giver.id)
    return target.id in users or (target.department_id is not None and target.department_id in depts)


def assignable_users(db: Session, giver: User) -> list[User]:
    """Active employees this person may assign to (excluding themselves), for the task form."""
    if not can_assign_any(giver):
        return []
    rows = db.scalars(
        select(User).where(User.role == UserRole.EMPLOYEE.value, User.is_active.is_(True), User.deleted_at.is_(None),
                           User.id != giver.id).order_by(User.full_name)
    ).all()
    cache = targets(db, giver.id) if giver.assign_scope == "selected" and not _is_admin(giver) else None
    return [u for u in rows if can_assign(db, giver, u, cache=cache)]


def is_assigner(user: User, task: Task) -> bool:
    return task.assigner_id is not None and task.assigner_id == user.id


def check_assignees(db: Session, giver: User, people: list[User], *, keep: set[int] | None = None) -> None:
    """Raise if any of `people` is outside the giver's permission. `keep` = already on the task (allowed to stay)."""
    if _is_admin(giver):
        return
    cache = targets(db, giver.id)
    refused = [u.full_name for u in people
               if u.id not in (keep or set()) and not can_assign(db, giver, u, cache=cache)]
    if refused:
        if giver.assign_scope == "none":
            raise ForbiddenError("You can only add tasks for yourself. The Boss decides who can assign tasks to others.")
        raise ForbiddenError(f"You're not allowed to assign tasks to {', '.join(refused)}. Ask the Boss to change your permissions.")


# ----------------------------------------------------------------------------- Boss: view / change permissions

def _describe(db: Session, scope: str, user_ids: set[int], dept_ids: set[int]) -> str:
    if scope != "selected":
        return SCOPES[scope]
    names = [d.name for d in db.scalars(select(Department).where(Department.id.in_(dept_ids or {0})))]
    names = [f"{n} dept" for n in sorted(names)]
    names += sorted(u.full_name for u in db.scalars(select(User).where(User.id.in_(user_ids or {0}))))
    return ", ".join(names) or "Nobody selected"


def permission_out(db: Session, user: User) -> dict:
    users, depts = targets(db, user.id)
    return {
        "user_id": user.id, "full_name": user.full_name, "scope": user.assign_scope,
        "user_ids": sorted(users), "department_ids": sorted(depts),
        "summary": _describe(db, user.assign_scope, users, depts),
    }


def overview(db: Session) -> list[dict]:
    people = db.scalars(
        select(User).where(User.role == UserRole.EMPLOYEE.value, User.deleted_at.is_(None)).order_by(User.full_name)
    ).all()
    rows = db.scalars(select(TaskAssignTarget)).all()
    by_giver: dict[int, tuple[set[int], set[int]]] = {}
    for r in rows:
        u, d = by_giver.setdefault(r.giver_id, (set(), set()))
        (u if r.user_id else d).add(r.user_id or r.department_id)
    out = []
    for p in people:
        u, d = by_giver.get(p.id, (set(), set()))
        out.append({"user_id": p.id, "full_name": p.full_name, "username": p.username, "is_active": p.is_active,
                    "department_id": p.department_id, "scope": p.assign_scope, "user_ids": sorted(u),
                    "department_ids": sorted(d), "summary": _describe(db, p.assign_scope, u, d)})
    return out


def set_permission(db: Session, admin: User, user_id: int, scope: str, user_ids: list[int], department_ids: list[int],
                   *, ip: str | None) -> dict:
    if not _is_admin(admin):
        raise ForbiddenError("Only the Boss can change who may assign tasks.")
    if scope not in SCOPES:
        raise ServiceError("Choose nobody, selected people or everyone.", field="scope")
    person = db.get(User, user_id)
    if person is None or person.deleted_at is not None or person.role != UserRole.EMPLOYEE.value:
        raise NotFoundError("Employee not found.")
    uids, dids = set(user_ids or []), set(department_ids or [])
    if scope != "selected":
        uids, dids = set(), set()
    uids.discard(person.id)
    if uids:
        valid = {u.id for u in db.scalars(select(User).where(User.id.in_(uids), User.role == UserRole.EMPLOYEE.value,
                                                            User.deleted_at.is_(None)))}
        if valid != uids:
            raise ServiceError("One of the selected people is not an employee.", field="user_ids")
    if dids:
        valid = {d.id for d in db.scalars(select(Department).where(Department.id.in_(dids)))}
        if valid != dids:
            raise ServiceError("One of the selected departments doesn't exist.", field="department_ids")
    if scope == "selected" and not uids and not dids:
        raise ServiceError("Select at least one person or department, or choose Nobody.", field="user_ids")

    old_users, old_depts = targets(db, person.id)
    before = _describe(db, person.assign_scope, old_users, old_depts)
    if (person.assign_scope, old_users, old_depts) == (scope, uids, dids):
        return permission_out(db, person)
    old_scope = person.assign_scope
    person.assign_scope = scope
    db.execute(delete(TaskAssignTarget).where(TaskAssignTarget.giver_id == person.id))
    for uid in sorted(uids):
        db.add(TaskAssignTarget(giver_id=person.id, user_id=uid, created_by_id=admin.id))
    for did in sorted(dids):
        db.add(TaskAssignTarget(giver_id=person.id, department_id=did, created_by_id=admin.id))
    db.flush()
    after = _describe(db, scope, uids, dids)
    log_activity(db, actor_id=admin.id, action="user.assign_permission_changed", entity_type="user", entity_id=person.id,
                 details={"employee": person.full_name, "from": before, "to": after,
                          "scope": {"from": old_scope, "to": scope}}, ip_address=ip)
    if scope == "none":
        title, body = "You can no longer assign tasks to others", "Tasks you already assigned stay as they are."
    else:
        title, body = "You can now assign tasks to others", f"Allowed: {after}"
    notify(db, [person.id], type="user.assign_permission", title=title, body=body, actor_id=admin.id)
    return permission_out(db, person)
