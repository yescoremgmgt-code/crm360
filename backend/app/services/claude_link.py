"""Claude connection: OAuth 2.1 authorization server (PKCE, dynamic client registration, refresh
rotation) for the Yes Print CRM 360 MCP connector.

Boss-only by design:
  * only redirect URIs belonging to Claude are accepted (claude.ai / claude.com callback);
  * the approval page can only be completed by a logged-in ADMIN account;
  * every MCP request re-checks that the token's user is still an active admin
    and that the boss has the connection switched on in Settings.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AppSetting, OAuthClient, OAuthCode, OAuthToken, User
from app.models.enums import UserRole

CLAUDE_REDIRECTS = {
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
}
SCOPE = "tasks"
CODE_TTL = timedelta(minutes=10)
ACCESS_TTL = timedelta(hours=1)
REFRESH_TTL = timedelta(days=30)
MAX_CLIENTS = 25
SETTING_KEY = "claude_connection"


class OAuthError(Exception):
    def __init__(self, error: str, description: str, status: int = 400):
        super().__init__(description)
        self.error, self.description, self.status = error, description, status


def now() -> datetime:
    return datetime.now(timezone.utc)


def _h(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


# ----------------------------------------------------------------------------- addresses

def base_url(request_base: str) -> str:
    """Public address, e.g. https://yescore.dpdns.org (setting wins over the request)."""
    configured = (get_settings().public_base_url or "").strip().rstrip("/")
    return configured or request_base.rstrip("/")


def mcp_url(base: str) -> str:
    return f"{base}/mcp"


def allowed_redirects() -> set[str]:
    extra = {u.strip() for u in get_settings().mcp_extra_redirect_uris.split(",") if u.strip()}
    return CLAUDE_REDIRECTS | extra


# ----------------------------------------------------------------------------- on/off switch

def is_enabled(db: Session) -> bool:
    row = db.get(AppSetting, SETTING_KEY)
    return bool(row and row.value.get("enabled"))


def set_enabled(db: Session, admin: User, enabled: bool) -> None:
    row = db.get(AppSetting, SETTING_KEY)
    if row is None:
        row = AppSetting(key=SETTING_KEY, value={})
        db.add(row)
    row.value = {**(row.value or {}), "enabled": bool(enabled)}
    row.updated_at, row.updated_by_id = now(), admin.id
    if not enabled:
        revoke_all(db)


def revoke_all(db: Session) -> int:
    res = db.execute(
        update(OAuthToken).where(OAuthToken.revoked_at.is_(None)).values(revoked_at=now())
    )
    db.execute(delete(OAuthCode))
    return res.rowcount or 0


def connections(db: Session) -> list[dict]:
    rows = db.scalars(
        select(OAuthToken)
        .where(OAuthToken.revoked_at.is_(None), OAuthToken.refresh_expires_at > now())
        .order_by(OAuthToken.created_at.desc())
    ).all()
    return [
        {
            "id": t.id,
            "app": t.client.client_name,
            "user": t.user.full_name,
            "connected_at": t.created_at,
            "last_used_at": t.last_used_at,
        }
        for t in rows
    ]


# ----------------------------------------------------------------------------- client registration (RFC 7591)

def register_client(db: Session, body: dict) -> dict:
    uris = body.get("redirect_uris")
    if not isinstance(uris, list) or not uris or not all(isinstance(u, str) for u in uris):
        raise OAuthError("invalid_redirect_uri", "redirect_uris is required")
    allowed = allowed_redirects()
    if any(u not in allowed for u in uris):
        raise OAuthError(
            "invalid_redirect_uri",
            "Only Claude (claude.ai) can connect to Yes Print CRM 360.",
        )
    method = body.get("token_endpoint_auth_method") or "none"
    if method not in ("none", "client_secret_post", "client_secret_basic"):
        raise OAuthError("invalid_client_metadata", "Unsupported token_endpoint_auth_method")

    # Keep the table small: unauthenticated registration must not grow it forever.
    count = len(db.scalars(select(OAuthClient.id)).all())
    if count >= MAX_CLIENTS:
        unused = db.scalars(
            select(OAuthClient.id)
            .where(OAuthClient.last_used_at.is_(None))
            .order_by(OAuthClient.created_at)
            .limit(count - MAX_CLIENTS + 1)
        ).all()
        if not unused:
            raise OAuthError("invalid_client_metadata", "Too many registered apps", 429)
        db.execute(delete(OAuthClient).where(OAuthClient.id.in_(unused)))

    client_id = "ct360_" + secrets.token_urlsafe(24)
    secret = secrets.token_urlsafe(32) if method != "none" else None
    name = str(body.get("client_name") or "Claude")[:200]
    db.add(
        OAuthClient(
            client_id=client_id,
            client_secret_hash=_h(secret) if secret else None,
            client_name=name,
            redirect_uris=uris,
        )
    )
    out = {
        "client_id": client_id,
        "client_name": name,
        "redirect_uris": uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": method,
        "client_id_issued_at": int(now().timestamp()),
    }
    if secret:
        out["client_secret"] = secret
        out["client_secret_expires_at"] = 0
    return out


def get_client(db: Session, client_id: str | None) -> OAuthClient:
    client = db.scalar(select(OAuthClient).where(OAuthClient.client_id == (client_id or "")))
    if client is None:
        raise OAuthError("invalid_client", "Unknown client", 401)
    return client


# ----------------------------------------------------------------------------- authorize

def validate_authorize(db: Session, params: dict) -> OAuthClient:
    client = get_client(db, params.get("client_id"))
    redirect_uri = params.get("redirect_uri") or ""
    if redirect_uri not in client.redirect_uris or redirect_uri not in allowed_redirects():
        raise OAuthError("invalid_request", "This redirect address is not allowed.")
    if params.get("response_type") != "code":
        raise OAuthError("unsupported_response_type", "Only response_type=code is supported.")
    if params.get("code_challenge_method") != "S256" or not params.get("code_challenge"):
        raise OAuthError("invalid_request", "PKCE with S256 is required.")
    if len(params["code_challenge"]) > 128:
        raise OAuthError("invalid_request", "code_challenge too long")
    return client


def consent_token(session_token: str, params: dict) -> str:
    """Ties the approval form to this login session and these exact parameters."""
    canon = "&".join(f"{k}={params.get(k, '')}" for k in sorted(AUTHORIZE_KEYS))
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"consent|{session_token}|{canon}".encode(), hashlib.sha256).hexdigest()


AUTHORIZE_KEYS = (
    "client_id", "redirect_uri", "response_type", "code_challenge",
    "code_challenge_method", "state", "scope", "resource",
)


def approve(db: Session, user: User, client: OAuthClient, params: dict) -> str:
    """Boss approved: create a one-time code and return the redirect back to Claude."""
    if user.role != UserRole.ADMIN.value or not user.is_active:
        raise OAuthError("access_denied", "Only the Boss account can connect Claude.", 403)
    code = secrets.token_urlsafe(32)
    db.add(
        OAuthCode(
            code_hash=_h(code),
            client_pk=client.id,
            user_id=user.id,
            redirect_uri=params["redirect_uri"],
            code_challenge=params["code_challenge"],
            scope=SCOPE,
            resource=(params.get("resource") or None),
            expires_at=now() + CODE_TTL,
        )
    )
    q = {"code": code}
    if params.get("state"):
        q["state"] = params["state"]
    return f"{params['redirect_uri']}?{urlencode(q)}"


def deny_redirect(params: dict) -> str:
    q = {"error": "access_denied"}
    if params.get("state"):
        q["state"] = params["state"]
    return f"{params['redirect_uri']}?{urlencode(q)}"


# ----------------------------------------------------------------------------- token endpoint

def _check_client_secret(client: OAuthClient, presented: str | None) -> None:
    if client.client_secret_hash is None:
        return
    if not presented or not hmac.compare_digest(_h(presented), client.client_secret_hash):
        raise OAuthError("invalid_client", "Client authentication failed", 401)


def _pkce_ok(verifier: str, challenge: str) -> bool:
    if not verifier or not 43 <= len(verifier) <= 128:
        return False
    digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return hmac.compare_digest(digest, challenge)


def _issue(db: Session, client: OAuthClient, user_id: int, scope: str) -> dict:
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(40)
    db.add(
        OAuthToken(
            client_pk=client.id,
            user_id=user_id,
            access_hash=_h(access),
            refresh_hash=_h(refresh),
            scope=scope,
            access_expires_at=now() + ACCESS_TTL,
            refresh_expires_at=now() + REFRESH_TTL,
        )
    )
    client.last_used_at = now()
    return {
        "access_token": access,
        "token_type": "Bearer",
        "expires_in": int(ACCESS_TTL.total_seconds()),
        "refresh_token": refresh,
        "scope": scope,
    }


def _user_still_boss(db: Session, user_id: int) -> bool:
    u = db.get(User, user_id)
    return bool(u and u.is_active and u.deleted_at is None and u.role == UserRole.ADMIN.value)


def token(db: Session, form: dict, basic: tuple[str, str] | None) -> dict:
    if not is_enabled(db):
        raise OAuthError("access_denied", "The Claude connection is switched off in Yes Print CRM 360 Settings.", 403)
    client_id = form.get("client_id") or (basic[0] if basic else None)
    client = get_client(db, client_id)
    _check_client_secret(client, form.get("client_secret") or (basic[1] if basic else None))

    grant = form.get("grant_type")
    if grant == "authorization_code":
        row = db.scalar(select(OAuthCode).where(OAuthCode.code_hash == _h(form.get("code") or "")))
        if row is None or row.client_pk != client.id:
            raise OAuthError("invalid_grant", "Invalid code")
        if row.used_at is not None:
            # Code replay: revoke anything issued from it (RFC 6749 §4.1.2).
            db.execute(
                update(OAuthToken)
                .where(OAuthToken.client_pk == client.id, OAuthToken.user_id == row.user_id)
                .values(revoked_at=now())
            )
            raise OAuthError("invalid_grant", "Code already used")
        if row.expires_at <= now():
            raise OAuthError("invalid_grant", "Code expired")
        if (form.get("redirect_uri") or row.redirect_uri) != row.redirect_uri:
            raise OAuthError("invalid_grant", "redirect_uri mismatch")
        if not _pkce_ok(form.get("code_verifier") or "", row.code_challenge):
            raise OAuthError("invalid_grant", "PKCE verification failed")
        row.used_at = now()
        if not _user_still_boss(db, row.user_id):
            raise OAuthError("access_denied", "Only the Boss account can connect Claude.", 403)
        return _issue(db, client, row.user_id, row.scope)

    if grant == "refresh_token":
        row = db.scalar(select(OAuthToken).where(OAuthToken.refresh_hash == _h(form.get("refresh_token") or "")))
        if row is None or row.client_pk != client.id or row.revoked_at is not None or row.refresh_expires_at <= now():
            raise OAuthError("invalid_grant", "Invalid refresh token")
        if not _user_still_boss(db, row.user_id):
            row.revoked_at = now()
            raise OAuthError("invalid_grant", "Only the Boss account can use the Claude connection.")
        row.revoked_at = now()  # rotation: the old pair stops working
        return _issue(db, client, row.user_id, row.scope)

    raise OAuthError("unsupported_grant_type", "Unsupported grant_type")


def revoke_token(db: Session, value: str) -> None:
    h = _h(value or "")
    db.execute(
        update(OAuthToken)
        .where((OAuthToken.access_hash == h) | (OAuthToken.refresh_hash == h))
        .values(revoked_at=now())
    )


# ----------------------------------------------------------------------------- bearer check for /mcp

def user_for_access_token(db: Session, value: str | None) -> User | None:
    """The boss behind a valid access token, or None. Checked on every MCP request."""
    if not value or len(value) > 200 or not is_enabled(db):
        return None
    row = db.scalar(select(OAuthToken).where(OAuthToken.access_hash == _h(value)))
    if row is None or row.revoked_at is not None or row.access_expires_at <= now():
        return None
    if not _user_still_boss(db, row.user_id):
        return None
    row.last_used_at = now()
    return row.user


def cleanup(db: Session) -> None:
    """Remove expired codes and long-dead tokens (called by the reminder loop)."""
    db.execute(delete(OAuthCode).where(OAuthCode.expires_at < now() - timedelta(days=1)))
    db.execute(delete(OAuthToken).where(OAuthToken.refresh_expires_at < now() - timedelta(days=7)))
