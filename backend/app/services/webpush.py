"""Minimal Web Push sender (RFC 8030 / 8291 / 8292) — no third-party push service, no account.

Phones' browsers (Chrome on Android, the installed Yes Print CRM 360 app, Safari 16.4+ on iPhone home-screen
apps) give us a "subscription": an endpoint URL at their push service plus two public keys. We
encrypt each message for that browser (aes128gcm) and sign the request with our own VAPID key.
"""
from __future__ import annotations

import base64
import json
import os
import struct
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def b64u_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ----------------------------------------------------------------------------- VAPID key (our identity)

_key_lock = threading.Lock()


def load_or_create_vapid_key(path: Path) -> ec.EllipticCurvePrivateKey:
    """The server's push identity. Created once; if it changes, phones re-subscribe automatically."""
    with _key_lock:
        if path.exists():
            key = serialization.load_pem_private_key(path.read_bytes(), password=None)
            assert isinstance(key, ec.EllipticCurvePrivateKey)
            return key
        path.parent.mkdir(parents=True, exist_ok=True)
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(pem)
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(path)
        return key


def public_key_b64(key: ec.EllipticCurvePrivateKey) -> str:
    """The applicationServerKey the browser needs (uncompressed P-256 point, base64url)."""
    raw = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return b64u(raw)


def vapid_authorization(key: ec.EllipticCurvePrivateKey, endpoint: str, subject: str) -> str:
    parts = urlsplit(endpoint)
    header = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = {"aud": f"{parts.scheme}://{parts.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": subject}
    body = b64u(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{header}.{body}".encode()
    der = key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    jwt = f"{header}.{body}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={jwt}, k={public_key_b64(key)}"


# ----------------------------------------------------------------------------- payload encryption (RFC 8291)

def _hkdf(salt: bytes, ikm: bytes, info: bytes, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(ikm)


def encrypt(payload: bytes, p256dh_b64: str, auth_b64: str, *, record_size: int = 4096) -> bytes:
    """Encrypt one push message for one browser (Content-Encoding: aes128gcm)."""
    ua_public = b64u_decode(p256dh_b64)
    auth_secret = b64u_decode(auth_b64)
    if len(ua_public) != 65 or len(auth_secret) < 16:
        raise ValueError("Invalid push subscription keys")
    if len(payload) > record_size - 17 - 16:
        raise ValueError("Push payload too large")

    as_private = ec.generate_private_key(ec.SECP256R1())
    as_public = as_private.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    shared = as_private.exchange(ec.ECDH(), ua_key)

    ikm = _hkdf(auth_secret, shared, b"WebPush: info\x00" + ua_public + as_public, 32)
    salt = os.urandom(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)

    ciphertext = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)  # \x02 = last (only) record
    header = salt + struct.pack("!I", record_size) + bytes([len(as_public)]) + as_public
    return header + ciphertext


# ----------------------------------------------------------------------------- sending

@dataclass(frozen=True)
class PushResult:
    status: int
    gone: bool  # the subscription no longer exists: delete it


def send(
    key: ec.EllipticCurvePrivateKey,
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    data: dict,
    subject: str,
    ttl: int = 24 * 3600,
    urgency: str = "high",
    timeout: float = 10.0,
) -> PushResult:
    if not endpoint.startswith("https://"):
        return PushResult(status=0, gone=True)
    body = encrypt(json.dumps(data, ensure_ascii=False).encode(), p256dh, auth)
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": vapid_authorization(key, endpoint, subject),
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(ttl),
            "Urgency": urgency,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (https only, checked above)
            return PushResult(status=resp.status, gone=False)
    except urllib.error.HTTPError as e:
        return PushResult(status=e.code, gone=e.code in (404, 410))
    except (urllib.error.URLError, TimeoutError, OSError):
        return PushResult(status=0, gone=False)
