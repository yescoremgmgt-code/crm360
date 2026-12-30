"""Employee account management (admin only)."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import generate_temporary_password, hash_password, password_problems
from app.models import Department, User
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.auth import revoke_all_sessions, set_password
from app.utils.slug import slugify

AVATAR_COLORS = ["#1E3A8A", "#0F766E", "#7C3AED", "#B45309", "#BE185D", "#0369A1", "#4D7C0F"]


class UserServiceError(ValueError):
    """A business-rule violation with a message that is safe to show to the user."""

    def __init__(self, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.field = field


def unique_slug(db: Session, full_name: str, *, exclude_id: int | None = None) -> str:
    base = slugify(full_name) or "user"
    candidate, n = base, 2
    while True:
        q = select(User.id).where(User.slug == candidate)
        if exclude_id:
            q = q.where(User.id != exclude_id)
        if db.scalar(q) is None:
            return candidate
        candidate, n = f"{base}-{n}", n + 1


def _check_unique(db: Session, *, username: str | None, email: str | None, exclude_id: int | None):
    if username:
        q = select(User.id).where(User.username == username)
        if exclude_id:
            q = q.where(User.id != exclude_id)
        if db.scalar(q):
            raise UserServiceError("This username is already taken", field="username")
    if email:
        q = select(User.id).where(func.lower(User.email) == email.lower())
        if exclude_id:
            q = q.where(User.id != exclude_id)
        if db.scalar(q):
            raise UserServiceError("This email is already used by another account", field="email")


def _check_department(db: Session, department_id: int | None) -> None:
    if department_id is not None and db.get(Department, department_id) is None:
        raise UserServiceError("Department not found", field="department_id")


def create_user(
    db: Session,
    *,
    actor_id: int | None,
    full_name: str,
    username: str,
    role: UserRole = UserRole.EMPLOYEE,
    email: str | None = None,
    phone: str | None = None,
    designation: str | None = None,
    department_id: int | None = None,
    avatar_color: str | None = None,
    work_roles: list[str] | None = None,
    password: str | None = None,
    must_change_password: bool = True,
    ip: str | None = None,
) -> tuple[User, str]:
    """Create an account. Returns (user, plain_password) — the password is shown once only."""
    _check_unique(db, username=username, email=email, exclude_id=None)
    _check_department(db, department_id)
    roles = _check_roles(work_roles)

    if password:
        problems = password_problems(password, username=username)
        if problems:
            raise UserServiceError("Password " + "; ".join(problems), field="temporary_password")
    plain = password or generate_temporary_password()

    count = db.scalar(select(func.count(User.id))) or 0
    user = User(
        full_name=full_name,
        username=username,
        slug=unique_slug(db, full_name),
        role=role.value,
        email=email,
        phone=phone,
        designation=designation,
        department_id=department_id,
        avatar_color=avatar_color or AVATAR_COLORS[count % len(AVATAR_COLORS)],
        password_hash=hash_password(plain),
        must_change_password=must_change_password,
        is_active=True,
        work_roles=roles,
    )
    db.add(user)
    db.flush()
    log_activity(
        db,
        actor_id=actor_id or user.id,
        action="user.created",
        entity_type="user",
        entity_id=user.id,
        details={"username": username, "role": role.value, "work_roles": roles},
        ip_address=ip,
    )
    return user, plain


def _check_roles(roles: list[str] | None) -> list[str]:
    from app.services.orders import WORK_ROLES

    roles = list(dict.fromkeys(r for r in (roles or []) if r))
    unknown = [r for r in roles if r not in WORK_ROLES]
    if unknown:
        raise UserServiceError(f"Unknown work role(s): {', '.join(unknown)}", field="work_roles")
    return roles


def update_user(db: Session, user: User, changes: dict, *, actor_id: int, ip: str | None) -> User:
    _check_unique(
        db,
        username=changes.get("username"),
        email=changes.get("email"),
        exclude_id=user.id,
    )
    if "department_id" in changes:
        _check_department(db, changes["department_id"])
    if "work_roles" in changes:
        changes["work_roles"] = _check_roles(changes["work_roles"])

    diff: dict[str, dict] = {}
    for field, value in changes.items():
        old = getattr(user, field)
        if old != value:
            diff[field] = {"from": old, "to": value}
            setattr(user, field, value)

    if diff:
        log_activity(
            db,
            actor_id=actor_id,
            action="user.updated",
            entity_type="user",
            entity_id=user.id,
            details={"changes": diff},
            ip_address=ip,
        )
    if "work_roles" in diff:
        _tell_about_new_roles(db, user, diff["work_roles"]["from"] or [], diff["work_roles"]["to"] or [], actor_id)
    return user


def _tell_about_new_roles(db: Session, user: User, old: list[str], new: list[str], actor_id: int) -> None:
    """Let the person know a new section appeared in their menu (it shows after the app refreshes)."""
    from app.services.notifications import notify

    if "lead_reporter" in new and "lead_reporter" not in old:
        notify(db, [user.id], type="lead_report.assigned", title="You now fill the daily lead report",
               body="Open Lead Report in the menu. Each day's leads and ad spend are due the next morning.",
               actor_id=actor_id, link="/employee/lead-reports")
    if "video_editor" in new and "video_editor" not in old:
        notify(db, [user.id], type="video.role", title="You are now a Video Editor",
               body="Open Video Jobs in the menu to see your editing jobs and upload your files.",
               actor_id=actor_id, link="/employee/video-jobs")
    if "graphic_designer" in new and "graphic_designer" not in old:  # v2.46
        notify(db, [user.id], type="graphic.role", title="You are now a Digital Designer",
               body="Open Graphic Jobs in the menu to see your design jobs and upload your designs.",
               actor_id=actor_id, link="/employee/graphic-jobs")
    if "analytics" in new and "analytics" not in old:  # v2.83
        notify(db, [user.id], type="user.roles", title="You can now see Analytics",
               body="Open Analytics in the menu for orders, collections, salespeople and designers.",
               actor_id=actor_id, link="/employee/analytics")
    if "lead_quality" in new and "lead_quality" not in old:  # v2.106
        notify(db, [user.id], type="user.roles", title="You now fill the daily lead quality report",
               body="Open Lead quality in the menu: rate the leads of each ad set every day.",
               actor_id=actor_id, link="/employee/lead-quality")
    if "ad_sets_manager" in new and "ad_sets_manager" not in old:  # v2.106
        notify(db, [user.id], type="user.roles", title="You can now create and edit ad sets",
               body="Open Ad sets in the menu.", actor_id=actor_id, link="/employee/lead-reports/ad-sets")
    added = [r for r in new if r not in old and r not in ("lead_reporter", "video_editor", "graphic_designer", "analytics",
                                                          "lead_quality", "ad_sets_manager")]
    if added:
        from app.services.orders import WORK_ROLES

        notify(db, [user.id], type="user.roles", title="Your work roles were updated",
               body="New: " + ", ".join(WORK_ROLES.get(r, r) for r in added), actor_id=actor_id, link="/employee/orders")


def reset_password(db: Session, user: User, *, actor_id: int, ip: str | None) -> str:
    temp = generate_temporary_password()
    set_password(db, user, temp, actor_id=actor_id, temporary=True, ip=ip)
    return temp


def set_active(db: Session, user: User, active: bool, *, actor_id: int, ip: str | None) -> User:
    if actor_id == user.id and not active:
        raise UserServiceError("You cannot deactivate your own account")
    if user.is_active == active:
        return user
    user.is_active = active
    if not active:
        revoke_all_sessions(db, user.id, "deactivated")
        from app.services.push import remove_all_for_user

        remove_all_for_user(db, user.id)  # their phone stops getting company notifications
    log_activity(
        db,
        actor_id=actor_id,
        action="user.activated" if active else "user.deactivated",
        entity_type="user",
        entity_id=user.id,
        ip_address=ip,
    )
    return user
