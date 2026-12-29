from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.api.deps import (
    DbDep,
    client_ip,
    get_current_session,
    get_current_user_allow_temp_password,
)
from app.core.config import get_settings
from app.core.rate_limit import SlidingWindowLimiter
from app.core.security import make_csrf_token, password_problems, verify_password
from app.models import User, UserSession
from app.schemas.auth import LoginIn, LoginOut, PasswordChangeIn
from app.schemas.user import UserOut
from app.services import auth as auth_service
from app.services.activity import log_activity

router = APIRouter(prefix="/auth", tags=["auth"])

_settings = get_settings()
login_limiter = SlidingWindowLimiter(
    _settings.login_rate_limit_attempts, _settings.login_rate_limit_window_seconds
)
# A wider per-IP limit stops one machine from cycling through many usernames.
ip_limiter = SlidingWindowLimiter(
    _settings.login_rate_limit_attempts * 4, _settings.login_rate_limit_window_seconds
)
# Per-username limit regardless of IP, so guessing a password from many addresses
# (or with faked forwarding headers) is still capped.
username_limiter = SlidingWindowLimiter(
    _settings.login_rate_limit_attempts * 2, _settings.login_rate_limit_window_seconds * 3
)


def _set_auth_cookies(response: Response, token: str) -> None:
    s = get_settings()
    max_age = s.remember_days * 86400 if s.stay_signed_in else s.session_lifetime_hours * 3600
    response.set_cookie(
        s.session_cookie_name,
        token,
        max_age=max_age,
        httponly=True,
        secure=s.cookie_secure,
        samesite="lax",
        path="/",
    )
    # Readable by the frontend JS so it can echo it in the X-CSRF-Token header.
    response.set_cookie(
        s.csrf_cookie_name,
        make_csrf_token(token),
        max_age=max_age,
        httponly=False,
        secure=s.cookie_secure,
        samesite="strict",
        path="/",
    )


def _clear_auth_cookies(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(s.session_cookie_name, path="/")
    response.delete_cookie(s.csrf_cookie_name, path="/")


@router.post("/login", response_model=LoginOut)
def login(payload: LoginIn, request: Request, response: Response, db: DbDep):
    ip = client_ip(request) or "unknown"
    username = payload.username.strip().lower()
    user_key = f"{ip}|{username}"

    wait = max(
        login_limiter.retry_after(user_key),
        ip_limiter.retry_after(ip),
        username_limiter.retry_after(username),
    )
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "rate_limited",
                "message": f"Too many login attempts. Try again in {wait // 60 + 1} minute(s).",
            },
            headers={"Retry-After": str(wait)},
        )

    user = auth_service.authenticate(db, username, payload.password)
    if user is None:
        login_limiter.record_failure(user_key)
        ip_limiter.record_failure(ip)
        username_limiter.record_failure(username)
        known = db.query(User.id).filter(User.username == username).scalar()
        log_activity(
            db,
            actor_id=known,
            action="auth.login_failed",
            entity_type="user",
            entity_id=known,
            details={"username": username[:50]},
            ip_address=ip,
        )
        db.commit()
        # Same message whether the username exists, the password is wrong or the
        # account is deactivated, so usernames cannot be discovered.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_credentials", "message": "Invalid username or password."},
        )

    login_limiter.reset(user_key)
    username_limiter.reset(username)
    new = auth_service.create_session(
        db, user, ip=ip, user_agent=request.headers.get("user-agent")
    )
    log_activity(
        db,
        actor_id=user.id,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        ip_address=ip,
    )
    db.commit()
    _set_auth_cookies(response, new.token)
    return LoginOut(user=UserOut.model_validate(user), must_change_password=user.must_change_password)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
def logout(
    request: Request,
    db: DbDep,
    sess: Annotated[UserSession, Depends(get_current_session)],
):
    auth_service.revoke_session(db, sess, "logout")
    log_activity(
        db,
        actor_id=sess.user_id,
        action="auth.logout",
        entity_type="user",
        entity_id=sess.user_id,
        ip_address=client_ip(request),
    )
    db.commit()
    from app.websocket.hub import hub

    hub.drop_session(sess.id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_auth_cookies(response)
    return response


@router.get("/me", response_model=UserOut)
def me(user: Annotated[User, Depends(get_current_user_allow_temp_password)], request: Request, response: Response):
    # v2.17.3: renew the login cookie each time the CRM is opened, so a device stays signed in
    s = get_settings()
    token = request.cookies.get(s.session_cookie_name)
    if s.stay_signed_in and token:
        _set_auth_cookies(response, token)
    return user


@router.post("/change-password", response_model=UserOut)
def change_password(
    payload: PasswordChangeIn,
    request: Request,
    db: DbDep,
    sess: Annotated[UserSession, Depends(get_current_session)],
):
    user = sess.user
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "wrong_password",
                "message": "Current password is incorrect.",
                "field": "current_password",
            },
        )
    problems = password_problems(payload.new_password, username=user.username)
    if payload.new_password == payload.current_password:
        problems.append("must be different from the current password")
    if problems:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "weak_password",
                "message": "New password " + "; ".join(problems) + ".",
                "field": "new_password",
            },
        )
    auth_service.set_password(
        db,
        user,
        payload.new_password,
        actor_id=user.id,
        temporary=False,
        ip=client_ip(request),
        keep_session_id=sess.id,
    )
    db.commit()
    return user



# ----------------------------------------------------------------------------- v2.104: one-click login for the Windows app

@router.post("/app-pass")
def app_pass(request: Request, db: DbDep, user: Annotated[User, Depends(get_current_user_allow_temp_password)]) -> dict:
    """A logged-in browser makes a one-time pass (2 minutes, single use) for the CRM 360 Windows app."""
    import hashlib
    import secrets
    from datetime import timedelta

    from sqlalchemy import text

    from app.services.auth import utcnow

    token = secrets.token_urlsafe(32)
    now = utcnow()
    db.execute(text("DELETE FROM app_login_passes WHERE expires_at < :old"), {"old": now - timedelta(days=1)})
    db.execute(text("INSERT INTO app_login_passes (user_id, token_hash, created_at, expires_at) "
                    "VALUES (:u, :h, :n, :e)"),
               {"u": user.id, "h": hashlib.sha256(token.encode()).hexdigest(), "n": now, "e": now + timedelta(minutes=2)})
    log_activity(db, actor_id=user.id, action="auth.app_pass", entity_type="user", entity_id=user.id,
                 ip_address=client_ip(request))
    db.commit()
    return {"url": f"crm360://login?t={token}"}


@router.get("/app-login")
def app_login(t: str, request: Request, db: DbDep):
    """Opened by the Windows app (crm360://login?t=…): uses the pass once and logs the app window in."""
    import hashlib

    from fastapi.responses import RedirectResponse
    from sqlalchemy import text

    from app.services.auth import utcnow

    if not t or len(t) > 200:
        return RedirectResponse("/login?app=expired", status_code=303)
    row = db.execute(text("UPDATE app_login_passes SET used_at = :n WHERE token_hash = :h AND used_at IS NULL "
                          "AND expires_at > :n RETURNING user_id"),
                     {"n": utcnow(), "h": hashlib.sha256(t.encode()).hexdigest()}).first()
    user = db.get(User, row[0]) if row else None
    if user is None or not user.is_active or getattr(user, "deleted_at", None) is not None:
        db.commit()
        return RedirectResponse("/login?app=expired", status_code=303)
    ip = client_ip(request) or "unknown"
    new = auth_service.create_session(db, user, ip=ip, user_agent=request.headers.get("user-agent"))
    log_activity(db, actor_id=user.id, action="auth.login", entity_type="user", entity_id=user.id,
                 details={"via": "Windows app one-click"}, ip_address=ip)
    db.commit()
    resp = RedirectResponse("/", status_code=303)
    _set_auth_cookies(resp, new.token)
    return resp
