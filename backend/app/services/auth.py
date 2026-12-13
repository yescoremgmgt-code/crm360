"""Login, server-side sessions and password changes."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    hash_password,
    hash_session_token,
    needs_rehash,
    new_session_token,
    verify_password,
)
from app.models import User, UserSession
from app.services.activity import log_activity

# Only write last_seen/last_activity at most this often, to avoid a DB write per request.
_TOUCH_INTERVAL = timedelta(seconds=60)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class NewSession:
    token: str
    session: UserSession


def authenticate(db: Session, username: str, password: str) -> User | None:
    """Return the active user if credentials are correct, else None (constant-ish time)."""
    user = db.scalar(
        select(User).where(User.username == username.strip().lower(), User.deleted_at.is_(None))
    )
    ok = verify_password(password, user.password_hash if user else None)
    if not user or not ok or not user.is_active:
        return None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user


def create_session(
    db: Session, user: User, *, ip: str | None, user_agent: str | None
) -> NewSession:
    settings = get_settings()
    now = utcnow()
    token = new_session_token()
    sess = UserSession(
        user_id=user.id,
        token_hash=hash_session_token(token),
        ip_address=ip,
        user_agent=(user_agent or "")[:512] or None,
        created_at=now,
        last_seen_at=now,
        expires_at=now + (timedelta(days=3650) if settings.stay_signed_in
                          else timedelta(hours=settings.session_lifetime_hours)),
    )
    db.add(sess)
    user.last_login_at = now
    user.last_activity_at = now
    return NewSession(token=token, session=sess)


def resolve_session(db: Session, token: str | None) -> UserSession | None:
    """Find a valid session for a raw cookie token; expire it if idle too long."""
    if not token or len(token) > 200:
        return None
    sess = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == hash_session_token(token),
            UserSession.revoked_at.is_(None),
        )
    )
    if sess is None:
        return None

    now = utcnow()
    idle_limit = timedelta(minutes=get_settings().session_idle_timeout_minutes)
    if sess.expires_at <= now:
        return None
    if not get_settings().stay_signed_in and now - sess.last_seen_at > idle_limit:
        sess.revoked_at = now
        sess.revoke_reason = "idle_timeout"
        db.commit()
        return None

    user = sess.user
    if not user.is_active or user.deleted_at is not None:
        return None

    if now - sess.last_seen_at > _TOUCH_INTERVAL:
        sess.last_seen_at = now
        user.last_activity_at = now
        db.commit()
    return sess


def revoke_session(db: Session, sess: UserSession, reason: str) -> None:
    sess.revoked_at = utcnow()
    sess.revoke_reason = reason


def revoke_all_sessions(
    db: Session, user_id: int, reason: str, *, except_session_id: int | None = None
) -> None:
    stmt = (
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoke_reason=reason)
    )
    if except_session_id is not None:
        stmt = stmt.where(UserSession.id != except_session_id)
    db.execute(stmt)


def set_password(
    db: Session,
    user: User,
    new_password: str,
    *,
    actor_id: int,
    temporary: bool,
    ip: str | None,
    keep_session_id: int | None = None,
) -> None:
    """Change a password, revoke other sessions and record it in the audit log."""
    user.password_hash = hash_password(new_password)
    user.must_change_password = temporary
    user.password_changed_at = utcnow()
    revoke_all_sessions(
        db,
        user.id,
        "password_reset" if temporary else "password_changed",
        except_session_id=keep_session_id,
    )
    log_activity(
        db,
        actor_id=actor_id,
        action="user.password_reset" if temporary else "user.password_changed",
        entity_type="user",
        entity_id=user.id,
        ip_address=ip,
    )
