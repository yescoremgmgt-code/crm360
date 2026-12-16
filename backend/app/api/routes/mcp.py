"""Yes Print CRM 360 MCP server for Claude (Streamable HTTP transport, JSON responses).

Every request needs a Bearer token from the boss-only OAuth flow. No token, an expired
token, an employee's token, or the switch turned off in Settings → 401 / refused.
"""
from __future__ import annotations

import json
import logging
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from app.api.deps import client_ip
from app.api.routes.oauth import request_base
from app.core.database import SessionLocal
from app.services import claude_link, claude_tools

router = APIRouter(tags=["claude-mcp"])
log = logging.getLogger("coreteam360.mcp")

SUPPORTED_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
SERVER_INFO = {"name": "coreteam360", "title": "Yes Print CRM 360", "version": "1.6.0"}
INSTRUCTIONS = (
    "Yes Print CRM 360 is YCE Industries' internal task system. You act as the Boss. "
    "To create a task: call list_team to match the names the boss used (and get today's date), "
    "then create_task. Convert relative dates to YYYY-MM-DD in India time. "
    "If a name is ambiguous or details are unclear (who, what, by when), ask the boss before creating. "
    "After creating, tell the boss the task code and link. "
    "Roles & responsibilities: get_responsibilities shows them; set_responsibilities writes them, but only after "
    "the user has said 'I am Himanshu' in this chat and has OK'd the exact text."
)

# Light abuse protection: at most 60 calls per minute per token.
_calls: dict[str, deque] = defaultdict(deque)


def _rate_ok(key: str) -> bool:
    q, now = _calls[key], time.monotonic()
    while q and now - q[0] > 60:
        q.popleft()
    if len(q) >= 60:
        return False
    q.append(now)
    return True


def _unauthorized(request: Request, invalid: bool) -> Response:
    meta = f"{request_base(request)}/.well-known/oauth-protected-resource/mcp"
    challenge = f'Bearer resource_metadata="{meta}", scope="{claude_link.SCOPE}"'
    if invalid:
        challenge += ', error="invalid_token"'
    return JSONResponse(
        {"error": "unauthorized", "error_description": "Connect with the Yes Print CRM 360 Boss account."},
        status_code=401,
        headers={"WWW-Authenticate": challenge},
    )


def _result(id_, result) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def _err(id_, code: int, message: str) -> dict:
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def _handle(msg: dict, token: str, base: str, ip: str | None) -> dict | None:
    """Handle one JSON-RPC message. Runs in a worker thread with its own DB session."""
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _err(None, -32600, "Invalid request")
    method, id_, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    is_notification = "id" not in msg

    with SessionLocal() as db:
        boss = claude_link.user_for_access_token(db, token)
        if boss is None:
            return {"__unauthorized__": True}
        db.commit()  # last_used_at

        if is_notification:
            return None
        if method == "initialize":
            asked = str(params.get("protocolVersion") or "")
            version = asked if asked in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0]
            return _result(id_, {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
                "instructions": INSTRUCTIONS,
            })
        if method == "ping":
            return _result(id_, {})
        if method == "tools/list":
            return _result(id_, {"tools": claude_tools.TOOLS})
        if method == "tools/call":
            name = str(params.get("name") or "")
            args = params.get("arguments") or {}
            try:
                out = claude_tools.call(db, boss, name, args, base=base, ip=ip)
                db.commit()
                text = json.dumps(out, ensure_ascii=False, default=str, indent=1)
                return _result(id_, {"content": [{"type": "text", "text": text}], "structuredContent": out, "isError": False})
            except claude_tools.ToolError as e:
                db.rollback()
                return _result(id_, {"content": [{"type": "text", "text": str(e)}], "isError": True})
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("MCP tool %s failed", name)
                return _result(id_, {"content": [{"type": "text", "text": "Yes Print CRM 360 had an internal error. Try again."}], "isError": True})
        if method in ("resources/list", "prompts/list"):
            return _result(id_, {"resources": []} if method == "resources/list" else {"prompts": []})
        return _err(id_, -32601, f"Method not found: {method}")


@router.post("/mcp")
async def mcp_post(request: Request):
    auth = request.headers.get("authorization") or ""
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not token:
        return _unauthorized(request, invalid=False)
    if not _rate_ok(token[:16]):
        return JSONResponse(_err(None, -32000, "Too many requests, slow down."), status_code=429)
    try:
        body = json.loads(await request.body())
    except ValueError:
        return JSONResponse(_err(None, -32700, "Parse error"), status_code=400)

    base, ip = request_base(request), client_ip(request)
    messages = body if isinstance(body, list) else [body]
    if not messages:
        return JSONResponse(_err(None, -32600, "Empty batch"), status_code=400)
    out = []
    for m in messages:
        r = await run_in_threadpool(_handle, m, token, base, ip)
        if r and r.get("__unauthorized__"):
            return _unauthorized(request, invalid=True)
        if r is not None:
            out.append(r)
    if not out:
        return Response(status_code=202)  # only notifications
    return JSONResponse(out if isinstance(body, list) else out[0])


@router.get("/mcp")
@router.delete("/mcp")
async def mcp_other():
    # No server-to-client stream and no sessions: plain request/response only.
    return Response(status_code=405, headers={"Allow": "POST"})
