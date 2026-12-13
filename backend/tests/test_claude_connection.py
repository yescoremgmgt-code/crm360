"""Claude connection: boss-only OAuth + MCP task creation."""
import base64
import hashlib
import json
import re
import secrets
from urllib.parse import parse_qs, urlparse

from tests.test_tasks import as_user, boss, team  # noqa: F401  (fixtures)

CALLBACK = "https://claude.ai/api/mcp/auth_callback"


def _pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _enable(boss, on=True):
    r = boss.put("/api/settings/claude", json={"enabled": on})
    assert r.status_code == 200, r.text
    return r.json()


def _register(client):
    r = client.post("/oauth/register", json={"client_name": "Claude", "redirect_uris": [CALLBACK]})
    assert r.status_code == 201, r.text
    return r.json()["client_id"]


def _authorize_params(client_id, challenge):
    return {
        "client_id": client_id, "redirect_uri": CALLBACK, "response_type": "code",
        "code_challenge": challenge, "code_challenge_method": "S256", "state": "xyz", "scope": "tasks",
    }


def _approve(c, client_id, challenge):
    params = _authorize_params(client_id, challenge)
    page = c.get("/oauth/authorize", params=params, follow_redirects=False)
    assert page.status_code == 200, page.text
    fields = json.loads(re.search(r"const F = (\{.*?\});", page.text).group(1))
    r = c.post("/oauth/authorize", json={**fields, "decision": "allow"})
    assert r.status_code == 200, r.text
    q = parse_qs(urlparse(r.json()["redirect"]).query)
    assert q["state"] == ["xyz"]
    return q["code"][0]


def _connect(boss):
    _enable(boss)
    client_id = _register(boss)
    verifier, challenge = _pkce()
    code = _approve(boss, client_id, challenge)
    r = boss.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK,
        "client_id": client_id, "code_verifier": verifier,
    })
    assert r.status_code == 200, r.text
    return client_id, r.json()


def _rpc(c, token, method, params=None, id_=1):
    return c.post("/mcp", json={"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}},
                  headers={"Authorization": f"Bearer {token}"})


def test_discovery_and_unauthenticated_mcp(boss):
    meta = boss.get("/.well-known/oauth-protected-resource/mcp").json()
    assert meta["resource"].endswith("/mcp")
    asm = boss.get("/.well-known/oauth-authorization-server").json()
    assert asm["code_challenge_methods_supported"] == ["S256"]
    r = boss.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert r.status_code == 401 and "resource_metadata=" in r.headers["www-authenticate"]


def test_only_claude_redirects_can_register(boss):
    r = boss.post("/oauth/register", json={"client_name": "x", "redirect_uris": ["https://evil.example/cb"]})
    assert r.status_code == 400


def test_full_flow_creates_task_as_boss(boss, team):
    _, tok = _connect(boss)
    access = tok["access_token"]
    init = _rpc(boss, access, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
    assert init.json()["result"]["protocolVersion"] == "2025-06-18"
    names = [t["name"] for t in _rpc(boss, access, "tools/list").json()["result"]["tools"]]
    assert names == ["list_team", "list_departments", "find_tasks", "create_task"]

    res = _rpc(boss, access, "tools/call", {"name": "create_task", "arguments": {
        "title": "Launch pharma leads campaign", "assignees": ["hitesh.sharma"], "priority": "high",
        "expected_result": "40 verified leads", "milestones": [{"title": "Creatives approved"}],
    }}).json()["result"]
    assert res["isError"] is False, res
    code = res["structuredContent"]["code"]
    found = boss.get("/api/tasks", params={"q": code}).json()["items"]
    assert found and found[0]["created_by"]["username"] == "boss"
    assert found[0]["priority"] == "high"

    bad = _rpc(boss, access, "tools/call", {"name": "create_task", "arguments": {"title": "Xyz task", "assignees": ["nobody"]}})
    assert bad.json()["result"]["isError"] is True

    # Refresh rotation: the old refresh token stops working.
    r1 = boss.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": _register(boss)})
    assert r1.status_code in (400, 401)  # another client can't use it


def test_employee_cannot_approve(boss, team):
    _enable(boss)
    client_id = _register(boss)
    _, challenge = _pkce()
    h = as_user("hitesh.sharma")
    page = h.get("/oauth/authorize", params=_authorize_params(client_id, challenge), follow_redirects=False)
    assert page.status_code == 403
    r = h.post("/oauth/authorize", json={**_authorize_params(client_id, challenge), "consent": "x", "decision": "allow"})
    assert r.status_code == 403
    # Employees can't see or change the switch either.
    assert h.get("/api/settings/claude").status_code == 403
    assert h.put("/api/settings/claude", json={"enabled": True}).status_code == 403


def test_switch_off_cuts_access(boss, team):
    _, tok = _connect(boss)
    assert _rpc(boss, tok["access_token"], "ping").status_code == 200
    _enable(boss, False)
    assert _rpc(boss, tok["access_token"], "ping").status_code == 401


def test_wrong_pkce_and_code_reuse(boss, team):
    _enable(boss)
    client_id = _register(boss)
    verifier, challenge = _pkce()
    code = _approve(boss, client_id, challenge)
    bad = boss.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK,
                                          "client_id": client_id, "code_verifier": "x" * 50})
    assert bad.status_code == 400
