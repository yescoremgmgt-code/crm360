"""OAuth endpoints for the Claude connection (served at the site root, not under /api)."""
from __future__ import annotations

import base64
import html
import json
from urllib.parse import parse_qs, quote, urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.api.deps import DbDep, client_ip
from app.core.config import get_settings
from app.models.enums import UserRole
from app.services import claude_link as svc
from app.services.activity import log_activity
from app.services.auth import resolve_session

router = APIRouter(tags=["claude-oauth"])
NO_STORE = {"Cache-Control": "no-store", "Pragma": "no-cache"}


def request_base(request: Request) -> str:
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return svc.base_url(f"{proto.split(',')[0].strip()}://{host.split(',')[0].strip()}")


def _error(e: svc.OAuthError) -> JSONResponse:
    return JSONResponse({"error": e.error, "error_description": e.description}, status_code=e.status, headers=NO_STORE)


# ----------------------------------------------------------------------------- discovery

@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/oauth-authorization-server/mcp")
def as_metadata(request: Request) -> dict:
    base = request_base(request)
    return {
        "issuer": base,
        "authorization_endpoint": f"{base}/oauth/authorize",
        "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register",
        "revocation_endpoint": f"{base}/oauth/revoke",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        "token_endpoint_auth_methods_supported": ["none", "client_secret_post", "client_secret_basic"],
        "scopes_supported": [svc.SCOPE],
    }


@router.get("/.well-known/oauth-protected-resource")
@router.get("/.well-known/oauth-protected-resource/mcp")
def resource_metadata(request: Request) -> dict:
    base = request_base(request)
    return {
        "resource": svc.mcp_url(base),
        "authorization_servers": [base],
        "scopes_supported": [svc.SCOPE],
        "bearer_methods_supported": ["header"],
        "resource_name": "Yes Print CRM 360",
    }


# ----------------------------------------------------------------------------- registration

@router.post("/oauth/register", status_code=201)
async def register(request: Request, db: DbDep):
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError
    except ValueError:
        return _error(svc.OAuthError("invalid_client_metadata", "Body must be JSON"))
    try:
        out = svc.register_client(db, body)
    except svc.OAuthError as e:
        return _error(e)
    db.commit()
    return JSONResponse(out, status_code=201, headers=NO_STORE)


# ----------------------------------------------------------------------------- authorize (browser)

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} · Yes Print CRM 360</title>
<style>
body{{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f1f4f8;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:#0f172a;padding:20px;box-sizing:border-box}}
.card{{background:#fff;border-radius:14px;box-shadow:0 1px 3px rgba(0,0,0,.08);max-width:440px;width:100%;padding:28px}}
img{{width:52px;height:52px;border-radius:12px}} h1{{font-size:20px;margin:16px 0 6px}}
p,li{{color:#475569;font-size:14.5px;line-height:1.55}} ul{{padding-left:20px;margin:8px 0 18px}}
.who{{background:#eef3fb;border-radius:8px;padding:10px 12px;font-size:14px;color:#1b2e52;margin:14px 0}}
.row{{display:flex;gap:10px;margin-top:8px}} button{{flex:1;border:0;border-radius:9px;padding:12px;font-size:15px;
font-weight:600;cursor:pointer}} .ok{{background:#14274a;color:#fff}} .no{{background:#e2e8f0;color:#0f172a}}
.err{{color:#b91c1c}} small{{color:#64748b}}
</style></head><body><main class="card"><img src="/icons/icon-192.png" alt="">{body}</main></body></html>"""


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(PAGE.format(title=html.escape(title), body=body), status_code=status, headers=NO_STORE)


def _message(title: str, text: str, status: int) -> HTMLResponse:
    return _page(title, f"<h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>", status)


@router.get("/oauth/authorize")
def authorize_page(request: Request, db: DbDep):
    params = {k: request.query_params.get(k, "") for k in svc.AUTHORIZE_KEYS}
    try:
        client = svc.validate_authorize(db, params)
    except svc.OAuthError as e:
        return _message("Can't connect", e.description, 400)
    if not svc.is_enabled(db):
        return _message(
            "Claude connection is off",
            "The boss can switch it on in Yes Print CRM 360 → Settings → Claude connection, then try again.",
            403,
        )

    token = request.cookies.get(get_settings().session_cookie_name)
    sess = resolve_session(db, token)
    if sess is None:
        back = "/oauth/authorize?" + urlencode({k: v for k, v in params.items() if v})
        return RedirectResponse(f"/login?next={quote(back, safe='')}", status_code=302)
    user = sess.user
    if user.must_change_password:
        return RedirectResponse("/change-password", status_code=302)
    if user.role != UserRole.ADMIN.value:
        log_activity(
            db, actor_id=user.id, action="claude.connect_denied", entity_type="integration",
            details={"reason": "not_admin"}, ip_address=client_ip(request),
        )
        db.commit()
        return _message(
            "Only the Boss can connect Claude",
            "This connection lets Claude create tasks for the whole team, so only the Boss account can approve it.",
            403,
        )

    consent = svc.consent_token(token, params)
    fields = json.dumps({**params, "consent": consent}).replace("<", "\\u003c")
    name = html.escape(client.client_name)
    body = f"""
<h1>Connect {name} to Yes Print CRM 360?</h1>
<div class="who">Signed in as <b>{html.escape(user.full_name)}</b> (@{html.escape(user.username)}) — Boss account</div>
<p>{name} will be able to, on your behalf:</p>
<ul><li>see team members and departments</li><li>search tasks</li>
<li>create tasks and assign them to the team (recorded as created by you)</li></ul>
<p><small>You can switch this off at any time in Settings → Claude connection.</small></p>
<p class="err" id="err"></p>
<div class="row"><button class="no" id="deny">Cancel</button><button class="ok" id="allow">Allow</button></div>
<script>
const F = {fields};
async function go(decision) {{
  document.getElementById('allow').disabled = document.getElementById('deny').disabled = true;
  try {{
    const r = await fetch('/oauth/authorize', {{method:'POST', credentials:'same-origin',
      headers:{{'Content-Type':'application/json'}}, body: JSON.stringify({{...F, decision}})}});
    const j = await r.json();
    if (j.redirect) {{ window.location.assign(j.redirect); return; }}
    document.getElementById('err').textContent = j.error_description || 'Something went wrong.';
  }} catch (e) {{ document.getElementById('err').textContent = 'Network error. Try again.'; }}
  document.getElementById('allow').disabled = document.getElementById('deny').disabled = false;
}}
document.getElementById('allow').onclick = () => go('allow');
document.getElementById('deny').onclick = () => go('deny');
</script>"""
    return _page("Connect Claude", body)


@router.post("/oauth/authorize")
async def authorize_submit(request: Request, db: DbDep):
    try:
        data = await request.json()
        assert isinstance(data, dict)
    except Exception:  # noqa: BLE001
        return _error(svc.OAuthError("invalid_request", "Bad request"))
    params = {k: str(data.get(k) or "") for k in svc.AUTHORIZE_KEYS}
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") != request_base(request):
        return _error(svc.OAuthError("access_denied", "Request from another site was blocked.", 403))
    try:
        client = svc.validate_authorize(db, params)
        if not svc.is_enabled(db):
            raise svc.OAuthError("access_denied", "The Claude connection is switched off in Settings.", 403)
        token = request.cookies.get(get_settings().session_cookie_name)
        sess = resolve_session(db, token)
        if sess is None:
            raise svc.OAuthError("access_denied", "Your login expired. Reload the page.", 401)
        import hmac as _hmac

        if not _hmac.compare_digest(svc.consent_token(token, params), str(data.get("consent") or "")):
            raise svc.OAuthError("access_denied", "Security check failed. Reload the page.", 403)
        if data.get("decision") != "allow":
            return JSONResponse({"redirect": svc.deny_redirect(params)}, headers=NO_STORE)
        redirect = svc.approve(db, sess.user, client, params)
    except svc.OAuthError as e:
        return _error(e)
    log_activity(
        db, actor_id=sess.user.id, action="claude.connected", entity_type="integration",
        details={"app": client.client_name}, ip_address=client_ip(request),
    )
    db.commit()
    return JSONResponse({"redirect": redirect}, headers=NO_STORE)


# ----------------------------------------------------------------------------- token + revoke

async def _form(request: Request) -> dict:
    raw = (await request.body()).decode("utf-8", "replace")
    if "json" in (request.headers.get("content-type") or ""):
        try:
            d = json.loads(raw)
            return {k: str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except ValueError:
            return {}
    return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}


def _basic(request: Request) -> tuple[str, str] | None:
    h = request.headers.get("authorization") or ""
    if not h.lower().startswith("basic "):
        return None
    try:
        user, _, pw = base64.b64decode(h[6:]).decode().partition(":")
        from urllib.parse import unquote

        return unquote(user), unquote(pw)
    except Exception:  # noqa: BLE001
        return None


@router.post("/oauth/token")
async def token_endpoint(request: Request, db: DbDep):
    form = await _form(request)
    try:
        out = svc.token(db, form, _basic(request))
    except svc.OAuthError as e:
        db.commit()  # keep a replay-revocation, if any
        return _error(e)
    db.commit()
    return JSONResponse(out, headers=NO_STORE)


@router.post("/oauth/revoke")
async def revoke_endpoint(request: Request, db: DbDep):
    form = await _form(request)
    svc.revoke_token(db, form.get("token") or "")
    db.commit()
    return Response(status_code=200, headers=NO_STORE)
