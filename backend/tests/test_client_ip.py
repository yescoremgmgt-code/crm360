from types import SimpleNamespace

from app.api import deps
from app.api.deps import client_ip


def req(peer, **headers):
    return SimpleNamespace(
        client=SimpleNamespace(host=peer),
        headers={k.replace("_", "-"): v for k, v in headers.items()},
    )


def test_direct_connection_ignores_forwarding_headers():
    assert client_ip(req("192.168.1.20", x_forwarded_for="1.2.3.4")) == "192.168.1.20"


def test_proxy_uses_rightmost_real_address_not_spoofed_one():
    r = req("127.0.0.1", x_forwarded_for="6.6.6.6, 203.0.113.9, 127.0.0.1")
    assert client_ip(r) == "203.0.113.9"


def test_cloudflare_header_preferred_behind_local_proxy():
    r = req("127.0.0.1", cf_connecting_ip="198.51.100.7", x_forwarded_for="6.6.6.6")
    assert client_ip(r) == "198.51.100.7"


def test_local_only():
    assert client_ip(req("127.0.0.1")) == "127.0.0.1"


def test_hosting_proxy_mode_uses_leftmost(monkeypatch):
    class S:
        trust_proxy_headers = True

    monkeypatch.setattr(deps, "get_settings", lambda: S())
    assert client_ip(req("10.0.0.5", x_forwarded_for="203.0.113.9, 76.76.21.1")) == "203.0.113.9"
