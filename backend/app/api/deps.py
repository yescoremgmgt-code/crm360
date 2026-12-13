"""Request dependencies: database, current user, role checks and CSRF protection.

Every protected endpoint depends on one of:
  * get_current_user        – any logged-in, active user who has set a real password
  * require_admin           – the boss / admin role only
  * get_current_user_allow_temp_password – used only by /auth/me, /auth/logout and
                                           /auth/change-password
"""
import ipaddress
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import csrf_token_valid
from app.models import User, UserSession
from app.models.enums import UserRole
from app.services.auth import resolve_session

DbDep = Annotated[Session, Depends(get_db)]

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER = "X-CSRF-Token"


def _is_loopback(value: str) -> bool:
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return False


def client_ip(request: Request) -> str | None:
    """Best-effort client IP, used for audit logs and login rate limiting.

    Forwarding headers are only considered when the request came through a proxy on
    this machine (Next.js, Cloudflare Tunnel). Cloudflare's CF-Connecting-IP is used
    if present; otherwise the right-most non-local X-Forwarded-For entry, because
    entries further left can be typed in by the client. Login brute-force protection
    does not depend on this being accurate: there is also a per-username limit.
    """
    peer = request.client.host if request.client else None
    forwarded = request.headers.get("x-forwarded-for")
    if get_settings().trust_proxy_headers:
        # Behind a hosting proxy chain (e.g. Vercel -> Render) the original visitor is
        # the left-most entry. It can be faked by the client, which only affects the
        # per-IP limit; the per-username login limit still applies.
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first[:64]
        return peer
    if not peer or not _is_loopback(peer):
        return peer
    cf = request.headers.get("cf-connecting-ip")
    if cf:
        return cf.strip()[:64]
    if forwarded:
        for part in reversed([p.strip() for p in forwarded.split(",")]):
            if part and not _is_loopback(part):
                return part[:64]
    return peer


def _load_session(request: Request, db: Session) -> UserSession:
    token = request.cookies.get(get_settings().session_cookie_name)
    sess = resolve_session(db, token)
    if sess is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "not_authenticated", "message": "Please log in again."},
        )
    if request.method not in SAFE_METHODS and not csrf_token_valid(
        token, request.headers.get(CSRF_HEADER)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "csrf_failed", "message": "Security check failed. Reload the page."},
        )
    request.state.session = sess
    request.state.user = sess.user
    return sess


def get_current_session(request: Request, db: DbDep) -> UserSession:
    return _load_session(request, db)


def get_current_user_allow_temp_password(
    sess: Annotated[UserSession, Depends(get_current_session)],
) -> User:
    return sess.user


def get_current_user(
    user: Annotated[User, Depends(get_current_user_allow_temp_password)],
) -> User:
    if user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "password_change_required",
                "message": "You must set a new password before continuing.",
            },
        )
    return user


def require_admin(user: Annotated[User, Depends(get_current_user)]) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "forbidden", "message": "You do not have access to this area."},
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_admin)]
