"""WebSocket endpoint for live updates: /api/ws

Authentication uses the same HttpOnly session cookie as the rest of the API.
Because browsers send cookies with WebSocket requests from any site, the Origin
header is checked to block cross-site WebSocket hijacking.
"""
import asyncio
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.services.auth import resolve_session
from app.websocket.hub import Connection, hub

router = APIRouter()

REVALIDATE_SECONDS = 60
IDLE_TIMEOUT_SECONDS = 90  # the browser sends a ping every 25 seconds


def origin_allowed(origin: str | None, host: str | None, forwarded_host: str | None = None) -> bool:
    """The page opening the socket must be this site. Behind Cloudflare Tunnel the Host
    header may be rewritten to localhost:8000, so X-Forwarded-Host is also accepted
    (only proxies on this machine can reach the backend port)."""
    if not origin:
        return False
    netloc = urlsplit(origin).netloc.lower()
    for h in (host, forwarded_host):
        if h and netloc == h.split(",")[0].strip().lower():
            return True
    return origin.rstrip("/").lower() in get_settings().ws_origin_list


def _check_session(token: str | None):
    with SessionLocal() as db:
        sess = resolve_session(db, token)
        if sess is None or sess.user.must_change_password:
            return None
        return sess.id, sess.user_id


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    headers = websocket.headers
    if not origin_allowed(headers.get("origin"), headers.get("host"), headers.get("x-forwarded-host")):
        await websocket.close(code=4403)
        return
    token = websocket.cookies.get(get_settings().session_cookie_name)
    found = await run_in_threadpool(_check_session, token)
    if found is None:
        await websocket.close(code=4401)
        return
    session_id, user_id = found

    await websocket.accept()
    conn = Connection(ws=websocket, user_id=user_id, session_id=session_id)
    await hub.add(conn)
    loop = asyncio.get_running_loop()
    last_check = loop.time()
    try:
        await websocket.send_json({"type": "hello", "user_id": user_id})
        while True:
            try:
                text = await asyncio.wait_for(websocket.receive_text(), timeout=IDLE_TIMEOUT_SECONDS)
            except asyncio.TimeoutError:
                break
            if text == "ping":
                async with conn.lock:
                    await websocket.send_text("pong")
            # Re-check the session now and then so logouts, password resets and
            # deactivations also end live connections.
            if loop.time() - last_check > REVALIDATE_SECONDS:
                last_check = loop.time()
                if await run_in_threadpool(_check_session, token) is None:
                    await websocket.close(code=4401)
                    break
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hub.remove(conn)
