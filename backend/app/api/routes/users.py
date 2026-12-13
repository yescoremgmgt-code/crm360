"""Employee account management — admin only."""
from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.api.deps import AdminUser, DbDep, client_ip
from app.models import ActivityLog, User
from app.models.enums import UserRole
from app.schemas.user import (
    ActiveToggle,
    ActivityOut,
    EmployeeCreate,
    EmployeeCreated,
    EmployeeUpdate,
    PasswordReset,
    UserOut,
)
from app.services import users as user_service
from app.services.users import UserServiceError

router = APIRouter(prefix="/users", tags=["employee management"])


def _bad_request(err: UserServiceError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail={"code": "invalid", "message": str(err), "field": err.field},
    )


def _get_user_or_404(db, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Employee not found."},
        )
    return user


@router.get("", response_model=list[UserOut])
def list_users(
    _: AdminUser,
    db: DbDep,
    role: UserRole | None = None,
    include_inactive: bool = True,
    q: str | None = Query(default=None, max_length=100),
):
    stmt = select(User).where(User.deleted_at.is_(None))
    if role:
        stmt = stmt.where(User.role == role.value)
    if not include_inactive:
        stmt = stmt.where(User.is_active.is_(True))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(User.full_name.ilike(like), User.username.ilike(like), User.designation.ilike(like))
        )
    stmt = stmt.order_by(User.role, User.id)
    return db.scalars(stmt).all()


@router.get("/by-slug/{slug}", response_model=UserOut)
def get_user_by_slug(slug: str, _: AdminUser, db: DbDep):
    user = db.scalar(select(User).where(User.slug == slug, User.deleted_at.is_(None)))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "not_found", "message": "Employee not found."},
        )
    return user


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, _: AdminUser, db: DbDep):
    return _get_user_or_404(db, user_id)


@router.post("", response_model=EmployeeCreated, status_code=status.HTTP_201_CREATED)
def create_employee(payload: EmployeeCreate, request: Request, admin: AdminUser, db: DbDep):
    try:
        user, temp = user_service.create_user(
            db,
            actor_id=admin.id,
            full_name=payload.full_name,
            username=payload.username,
            role=UserRole.EMPLOYEE,
            email=payload.email,
            phone=payload.phone,
            designation=payload.designation,
            department_id=payload.department_id,
            avatar_color=payload.avatar_color,
            work_roles=payload.work_roles,
            password=payload.temporary_password,
            must_change_password=True,
            ip=client_ip(request),
        )
    except UserServiceError as err:
        raise _bad_request(err) from err
    db.commit()
    db.refresh(user)
    return EmployeeCreated(user=UserOut.model_validate(user), temporary_password=temp)


@router.patch("/{user_id}", response_model=UserOut)
def update_employee(
    user_id: int, payload: EmployeeUpdate, request: Request, admin: AdminUser, db: DbDep
):
    user = _get_user_or_404(db, user_id)
    changes = payload.model_dump(exclude_unset=True)
    for required in ("full_name", "username"):
        if required in changes and changes[required] is None:
            changes.pop(required)
    try:
        user_service.update_user(db, user, changes, actor_id=admin.id, ip=client_ip(request))
    except UserServiceError as err:
        raise _bad_request(err) from err
    db.commit()
    db.refresh(user)
    return user


@router.post("/{user_id}/reset-password", response_model=PasswordReset)
def reset_password(user_id: int, request: Request, admin: AdminUser, db: DbDep):
    user = _get_user_or_404(db, user_id)
    if user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "invalid",
                "message": "Use 'Change password' to change your own password.",
            },
        )
    temp = user_service.reset_password(db, user, actor_id=admin.id, ip=client_ip(request))
    db.commit()
    db.refresh(user)
    return PasswordReset(user=UserOut.model_validate(user), temporary_password=temp)


@router.post("/{user_id}/active", response_model=UserOut)
def set_active(
    user_id: int, payload: ActiveToggle, request: Request, admin: AdminUser, db: DbDep
):
    user = _get_user_or_404(db, user_id)
    try:
        user_service.set_active(
            db, user, payload.is_active, actor_id=admin.id, ip=client_ip(request)
        )
    except UserServiceError as err:
        raise _bad_request(err) from err
    db.commit()
    db.refresh(user)
    return user


@router.get("/{user_id}/activity", response_model=list[ActivityOut])
def user_activity(
    user_id: int,
    _: AdminUser,
    db: DbDep,
    limit: int = Query(default=50, ge=1, le=200),
):
    _get_user_or_404(db, user_id)
    stmt = (
        select(ActivityLog)
        .where(
            or_(
                ActivityLog.actor_id == user_id,
                (ActivityLog.entity_type == "user") & (ActivityLog.entity_id == user_id),
            )
        )
        .order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .limit(limit)
    )
    return db.scalars(stmt).all()


# ----------------------------------------------------------------------------- task assignment permissions (Boss)

class AssignPermissionIn(BaseModel):
    scope: str = Field(pattern="^(none|selected|everyone)$")
    user_ids: list[int] = Field(default_factory=list, max_length=500)
    department_ids: list[int] = Field(default_factory=list, max_length=100)


@router.get("/assign-permissions/overview")
def assign_overview(_: AdminUser, db: DbDep) -> list[dict]:
    from app.services.task_assign import overview

    return overview(db)


@router.get("/{user_id}/assign-permission")
def get_assign_permission(user_id: int, _: AdminUser, db: DbDep) -> dict:
    from app.models import User
    from app.services.errors import NotFoundError
    from app.services.task_assign import permission_out

    u = db.get(User, user_id)
    if u is None or u.deleted_at is not None:
        raise NotFoundError("Employee not found.")
    return permission_out(db, u)


@router.put("/{user_id}/assign-permission")
def put_assign_permission(user_id: int, payload: AssignPermissionIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    from app.services.task_assign import set_permission

    out = set_permission(db, admin, user_id, payload.scope, payload.user_ids, payload.department_ids,
                         ip=client_ip(request))
    db.commit()
    return out
