"""v2.76 (Boss, 18 Dec 2026): the company Google account (Gmail + Drive) for sending plate jobs to printers.

One-time setup by the Boss (Settings -> Email & Drive): paste the OAuth client ID / secret of a free Google Cloud
project, click Connect, log in with the company Gmail and allow. We keep only the refresh token (encrypted).
Scopes: gmail.send (send mail as the company Gmail) and drive.file (only files this app creates).
No paid service is used. Only the standard library is used for HTTP.
"""
from __future__ import annotations

import base64
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

from sqlalchemy.orm import Session

from app.models import AppSetting, User
from app.services import vault
from app.services.errors import ServiceError

SETTING_KEY = "google_account"
SCOPES = "https://www.googleapis.com/auth/gmail.send https://www.googleapis.com/auth/drive.file openid email"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
FOLDER_NAME = "CRM 360 - Plate files"
MAX_MAIL_ATTACH = 24 * 1024 * 1024  # Gmail's limit is 25 MB of attachments; keep a little room
_token_cache: dict = {"token": None, "exp": 0.0}


# ----------------------------------------------------------------------------- settings

def _row(db: Session) -> dict:
    r = db.get(AppSetting, SETTING_KEY)
    return dict(r.value) if r else {}


def _save(db: Session, value: dict, user: User | None) -> None:
    r = db.get(AppSetting, SETTING_KEY)
    if r is None:
        db.add(AppSetting(key=SETTING_KEY, value=value, updated_by_id=user.id if user else None))
    else:
        r.value = value
        r.updated_at = datetime.now(timezone.utc)
        if user:
            r.updated_by_id = user.id
    db.flush()


def status(db: Session) -> dict:
    v = _row(db)
    return {"client_id": v.get("client_id") or "", "has_secret": bool(v.get("client_secret")),
            "connected": bool(v.get("refresh_token")), "email": v.get("email"),
            "connected_at": v.get("connected_at"), "folder_id": v.get("folder_id")}


def save_client(db: Session, user: User, client_id: str, client_secret: str | None) -> dict:
    client_id = (client_id or "").strip()
    if not client_id.endswith(".apps.googleusercontent.com"):
        raise ServiceError("The Client ID ends with .apps.googleusercontent.com - copy it from Google Cloud.", field="client_id")
    v = _row(db)
    if v.get("client_id") != client_id:
        v = {}  # a different Google project: connect again
    v["client_id"] = client_id
    if client_secret and client_secret.strip():
        v["client_secret"] = vault.encrypt(client_secret.strip())
    if not v.get("client_secret"):
        raise ServiceError("Paste the Client secret too.", field="client_secret")
    _save(db, v, user)
    return status(db)


def disconnect(db: Session, user: User) -> dict:
    v = _row(db)
    for k in ("refresh_token", "email", "connected_at", "folder_id", "state"):
        v.pop(k, None)
    _save(db, v, user)
    _token_cache.update(token=None, exp=0.0)
    return status(db)


# ----------------------------------------------------------------------------- OAuth

def _post_form(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed Google URL)
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:300]
        if "invalid_grant" in body:  # v2.95: the company Gmail connection expired or was removed
            raise ServiceError("The company Gmail connection has expired. The Boss must reconnect it: Settings → "
                               "Email & Drive → Disconnect → Connect Google. Then send again.") from e
        raise ServiceError(f"Google refused: {body}") from e


def auth_url(db: Session, user: User, redirect_uri: str) -> str:
    v = _row(db)
    if not v.get("client_id") or not v.get("client_secret"):
        raise ServiceError("Save the Client ID and Client secret first.")
    state = secrets.token_urlsafe(24)
    v["state"] = {"value": state, "at": time.time(), "by": user.id}
    _save(db, v, user)
    q = {"client_id": v["client_id"], "redirect_uri": redirect_uri, "response_type": "code", "scope": SCOPES,
         "access_type": "offline", "prompt": "consent", "include_granted_scopes": "true", "state": state}
    return AUTH_URL + "?" + urllib.parse.urlencode(q)


def finish(db: Session, code: str, state: str, redirect_uri: str) -> str:
    v = _row(db)
    st = v.get("state") or {}
    if not state or st.get("value") != state or time.time() - float(st.get("at", 0)) > 900:
        raise ServiceError("This Google sign-in link expired. Click Connect again.")
    tok = _post_form(TOKEN_URL, {"code": code, "client_id": v["client_id"],
                                 "client_secret": vault.decrypt(v["client_secret"]),
                                 "redirect_uri": redirect_uri, "grant_type": "authorization_code"})
    if not tok.get("refresh_token"):
        raise ServiceError("Google didn't give a lasting permission. Remove the app's access in your Google "
                           "account (Security -> Third-party access) and click Connect again.")
    email = None
    try:  # the e-mail address from the ID token (it came straight from Google over HTTPS)
        part = tok.get("id_token", "").split(".")[1]
        email = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("email")
    except Exception:  # noqa: BLE001
        pass
    v.pop("state", None)
    v.update(refresh_token=vault.encrypt(tok["refresh_token"]), email=email,
             connected_at=datetime.now(timezone.utc).isoformat())
    v.pop("folder_id", None)
    _save(db, v, None)
    _token_cache.update(token=tok.get("access_token"), exp=time.time() + int(tok.get("expires_in", 3000)) - 120)
    return email or ""


def _access_token(db: Session) -> str:
    if _token_cache["token"] and time.time() < _token_cache["exp"]:
        return _token_cache["token"]
    v = _row(db)
    if not v.get("refresh_token"):
        raise ServiceError("The company Google account isn't connected. The Boss connects it in "
                           "Settings -> Email & Drive.")
    tok = _post_form(TOKEN_URL, {"client_id": v["client_id"], "client_secret": vault.decrypt(v["client_secret"]),
                                 "refresh_token": vault.decrypt(v["refresh_token"]), "grant_type": "refresh_token"})
    _token_cache.update(token=tok["access_token"], exp=time.time() + int(tok.get("expires_in", 3000)) - 120)
    return tok["access_token"]


def _api(db: Session, method: str, url: str, *, body: bytes | None = None, ctype: str | None = None,
         headers: dict | None = None, timeout: int = 120) -> tuple[dict, dict]:
    h = {"Authorization": f"Bearer {_access_token(db)}"}
    if ctype:
        h["Content-Type"] = ctype
    h.update(headers or {})
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (Google API URLs)
            raw = r.read()
            return (json.loads(raw) if raw else {}), dict(r.headers)
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors="replace")[:400]
        if e.code == 401:
            _token_cache.update(token=None, exp=0.0)
        raise ServiceError(f"Google said: {msg}") from e
    except urllib.error.URLError as e:
        raise ServiceError(f"Couldn't reach Google: {e.reason}") from e


# ----------------------------------------------------------------------------- Drive

def _folder(db: Session) -> str:
    v = _row(db)
    if v.get("folder_id"):
        return v["folder_id"]
    meta = json.dumps({"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"}).encode()
    out, _ = _api(db, "POST", "https://www.googleapis.com/drive/v3/files?fields=id", body=meta,
                  ctype="application/json; charset=UTF-8")
    v["folder_id"] = out["id"]
    _save(db, v, None)
    return out["id"]


def drive_upload(db: Session, path: Path, name: str, mime: str = "application/octet-stream") -> str:
    """Upload a (big) file to the company Drive folder, share it 'anyone with the link', return the link."""
    size = path.stat().st_size
    meta = json.dumps({"name": name, "parents": [_folder(db)]}).encode()
    _, hdr = _api(db, "POST", "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&fields=id",
                  body=meta, ctype="application/json; charset=UTF-8",
                  headers={"X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)})
    session = hdr.get("Location") or hdr.get("location")
    if not session:
        raise ServiceError("Google Drive didn't start the upload.")
    chunk = 8 * 1024 * 1024
    out: dict = {}
    with path.open("rb") as fh:
        start = 0
        while start < size:
            data = fh.read(chunk)
            end = start + len(data) - 1
            req = urllib.request.Request(session, data=data, method="PUT",
                                         headers={"Content-Length": str(len(data)),
                                                  "Content-Range": f"bytes {start}-{end}/{size}"})
            try:
                with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310
                    raw = r.read()
                    out = json.loads(raw) if raw else {}
            except urllib.error.HTTPError as e:
                if e.code != 308:  # 308 = "resume incomplete": send the next piece
                    raise ServiceError(f"Google Drive upload failed: {e.read().decode(errors='replace')[:300]}") from e
            start = end + 1
    file_id = out.get("id")
    if not file_id:
        raise ServiceError("Google Drive didn't confirm the upload.")
    _api(db, "POST", f"https://www.googleapis.com/drive/v3/files/{file_id}/permissions",
         body=json.dumps({"role": "reader", "type": "anyone"}).encode(), ctype="application/json")
    return f"https://drive.google.com/file/d/{file_id}/view?usp=sharing"


# ----------------------------------------------------------------------------- Gmail

def send_mail(db: Session, *, to: str, subject: str, html: str, text: str,
              attachments: list[tuple[str, Path, str]], cc: list[str] | None = None) -> str:
    """Send from the company Gmail. attachments: (filename, path, mime). Returns Gmail's message id."""
    v = _row(db)
    msg = EmailMessage()
    msg["To"] = to
    if cc:
        msg["Cc"] = ", ".join(cc)
    if v.get("email"):
        msg["From"] = v["email"]
    msg["Subject"] = subject
    msg.set_content(text)
    msg.add_alternative(html, subtype="html")
    for name, path, mime in attachments:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(path.read_bytes(), maintype=maintype or "application",
                           subtype=subtype or "octet-stream", filename=name)
    raw = msg.as_bytes()
    out, _ = _api(db, "POST", "https://gmail.googleapis.com/upload/gmail/v1/users/me/messages/send?uploadType=media",
                  body=raw, ctype="message/rfc822", timeout=300)
    return out.get("id", "")
