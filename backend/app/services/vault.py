"""v2.17: Password Vault — saved logins for important accounts.

- Who: the Boss always; anyone else only when the Boss switches "Password Vault" on for them.
- Username, password and notes are encrypted (AES-256-GCM) with a key derived from the server's SECRET_KEY in
  backend/.env. The database and backups hold only scrambled text, while the CRM (and so the Boss) can always
  recover them. Keep a safe copy of backend/.env: without it the saved passwords can't be read.
- Everyone sees their own logins and the ones shared with them. The Boss sees every login and shares any login
  with anyone (view only, or view + edit), and can take sharing back.
- Every show / copy / change is written to the vault activity log (frozen), which the Boss can read.
"""
from __future__ import annotations

import base64
import os
import secrets
import string
from datetime import datetime, timezone

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import User, VaultAccessLog, VaultEntry, VaultShare
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

_KEY: bytes | None = None
PREFIX = "v1:"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_boss(user: User) -> bool:
    return getattr(user.role, "value", user.role) == "admin"


def can_use(user: User) -> bool:
    return is_boss(user) or bool(user.vault_enabled)


# ----------------------------------------------------------------------------- encryption

def _key() -> bytes:
    global _KEY
    if _KEY is None:
        _KEY = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"coreteam360-vault",
                    info=b"password-vault-v1").derive(get_settings().secret_key.encode())
    return _KEY


def encrypt(text: str | None) -> str | None:
    if text in (None, ""):
        return None
    nonce = os.urandom(12)
    ct = AESGCM(_key()).encrypt(nonce, text.encode(), b"ct360-vault")
    return PREFIX + base64.b64encode(nonce + ct).decode()


def decrypt(blob: str | None) -> str | None:
    if not blob:
        return None
    if not blob.startswith(PREFIX):
        raise ServiceError("This saved login can't be read.")
    raw = base64.b64decode(blob[len(PREFIX):])
    try:
        return AESGCM(_key()).decrypt(raw[:12], raw[12:], b"ct360-vault").decode()
    except Exception as e:  # noqa: BLE001 — wrong key (SECRET_KEY changed) or damaged data
        raise ServiceError("This saved login can't be unlocked: the server's SECRET_KEY in backend/.env has "
                           "changed since it was saved. Put back the old .env to read it.") from e


def generate(length: int = 16) -> str:
    """A strong password: letters, digits and a few symbols that are easy to type."""
    length = max(10, min(int(length or 16), 64))
    pool = string.ascii_letters + string.digits + "!@#$%&*?-_"
    while True:
        p = "".join(secrets.choice(pool) for _ in range(length))
        if (any(c.islower() for c in p) and any(c.isupper() for c in p) and any(c.isdigit() for c in p)
                and any(c in "!@#$%&*?-_" for c in p)):
            return p


# ----------------------------------------------------------------------------- access

def _check(user: User) -> None:
    if not can_use(user):
        raise ForbiddenError("The Password Vault isn't switched on for you. Ask the Boss.")


def _share_of(e: VaultEntry, user: User) -> VaultShare | None:
    return next((s for s in e.shares if s.user_id == user.id), None)


def _can_see(user: User, e: VaultEntry) -> bool:
    return is_boss(user) or e.owner_id == user.id or _share_of(e, user) is not None


def _can_edit(user: User, e: VaultEntry) -> bool:
    if is_boss(user) or e.owner_id == user.id:
        return True
    s = _share_of(e, user)
    return bool(s and s.can_edit)


def _get(db: Session, user: User, entry_id: int) -> VaultEntry:
    _check(user)
    e = db.scalar(select(VaultEntry).options(selectinload(VaultEntry.shares)).where(VaultEntry.id == entry_id))
    if e is None or not _can_see(user, e):
        raise NotFoundError("Login not found.")
    return e


def _log(db: Session, user: User, e: VaultEntry, action: str, detail: str | None = None, ip: str | None = None) -> None:
    db.add(VaultAccessLog(entry_id=e.id, entry_title=e.title[:120], user_id=user.id, user_name=user.full_name[:120],
                          action=action, detail=detail, ip_address=ip))


def entry_out(user: User, e: VaultEntry) -> dict:
    """Without the password and notes (those come only from reveal())."""
    share = _share_of(e, user)
    return {
        "id": e.id, "title": e.title, "website": e.website, "username": decrypt(e.username_enc),
        "has_password": bool(e.password_enc), "has_notes": bool(e.notes_enc),
        "owner": {"id": e.owner_id, "full_name": e.owner.full_name if e.owner else None},
        "mine": e.owner_id == user.id, "shared_with_me": share is not None and e.owner_id != user.id,
        "can_edit": _can_edit(user, e), "can_delete": is_boss(user) or e.owner_id == user.id,
        "shares": ([{"user_id": s.user_id, "full_name": s.user.full_name if s.user else None, "can_edit": s.can_edit}
                    for s in e.shares] if is_boss(user) else None),
        "updated_at": e.updated_at,
    }


# ----------------------------------------------------------------------------- list / read

def listing(db: Session, user: User, *, q: str | None, owner_id: int | None, scope: str) -> dict:
    """scope: "mine" (own + shared with me) or, for the Boss, "all" (everyone's, optionally one person's)."""
    _check(user)
    stmt = select(VaultEntry).options(selectinload(VaultEntry.shares).selectinload(VaultShare.user),
                                      selectinload(VaultEntry.owner))
    if scope == "all" and is_boss(user):
        if owner_id:
            stmt = stmt.where(VaultEntry.owner_id == owner_id)
    else:
        shared = select(VaultShare.entry_id).where(VaultShare.user_id == user.id)
        stmt = stmt.where(or_(VaultEntry.owner_id == user.id, VaultEntry.id.in_(shared)))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(VaultEntry.title.ilike(like), VaultEntry.website.ilike(like)))
    rows = db.scalars(stmt.order_by(func.lower(VaultEntry.title))).all()
    return {"items": [entry_out(user, e) for e in rows], "is_boss": is_boss(user)}


def reveal(db: Session, user: User, entry_id: int, *, action: str, ip: str | None) -> dict:
    """The password and notes. action: "view" (Show) or "copy"."""
    e = _get(db, user, entry_id)
    _log(db, user, e, "copy" if action == "copy" else "view", ip=ip)
    return {"id": e.id, "username": decrypt(e.username_enc), "password": decrypt(e.password_enc),
            "notes": decrypt(e.notes_enc)}


# ----------------------------------------------------------------------------- change

def _clean(values: dict) -> dict:
    title = " ".join((values.get("title") or "").split())
    if len(title) < 2:
        raise ServiceError("Give the login a name, e.g. \"GST portal\".", field="title")
    site = (values.get("website") or "").strip() or None
    return {"title": title[:120], "website": site[:300] if site else None}


def create(db: Session, user: User, values: dict, *, ip: str | None) -> VaultEntry:
    _check(user)
    v = _clean(values)
    owner_id = user.id
    if values.get("owner_id") and values["owner_id"] != user.id:
        if not is_boss(user):
            raise ForbiddenError("You can only save logins in your own vault.")
        if db.get(User, values["owner_id"]) is None:
            raise NotFoundError("Person not found.")
        owner_id = values["owner_id"]
    e = VaultEntry(owner_id=owner_id, title=v["title"], website=v["website"],
                   username_enc=encrypt(values.get("username")), password_enc=encrypt(values.get("password")),
                   notes_enc=encrypt(values.get("notes")))
    db.add(e)
    db.flush()
    db.refresh(e)
    _log(db, user, e, "create", ip=ip)
    return e


def update(db: Session, user: User, entry_id: int, values: dict, *, ip: str | None) -> VaultEntry:
    e = _get(db, user, entry_id)
    if not _can_edit(user, e):
        raise ForbiddenError("You can use this shared login but not change it.")
    v = _clean(values)
    changed = []
    if v["title"] != e.title:
        changed.append("name")
    if v["website"] != e.website:
        changed.append("website")
    e.title, e.website = v["title"], v["website"]
    for k in ("username", "password", "notes"):
        if k in values and values[k] is not None and values[k] != (decrypt(getattr(e, f"{k}_enc")) or ""):
            setattr(e, f"{k}_enc", encrypt(values[k]))
            changed.append(k)
    e.updated_at = utcnow()
    db.flush()
    if changed:
        _log(db, user, e, "edit", ", ".join(changed), ip=ip)
    return e


def delete(db: Session, user: User, entry_id: int, *, ip: str | None) -> None:
    e = _get(db, user, entry_id)
    if not (is_boss(user) or e.owner_id == user.id):
        raise ForbiddenError("Only the owner or the Boss can delete this login.")
    _log(db, user, e, "delete", ip=ip)
    db.delete(e)
    db.flush()


def share(db: Session, user: User, entry_id: int, person_id: int, can_edit: bool, *, ip: str | None) -> VaultEntry:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can share logins.")
    e = _get(db, user, entry_id)
    p = db.get(User, person_id)
    if p is None or not p.is_active:
        raise NotFoundError("Person not found.")
    if p.id == e.owner_id:
        raise ServiceError("This is already their own login.")
    s = _share_of(e, p)
    if s is None:
        e.shares.append(VaultShare(user_id=p.id, can_edit=bool(can_edit), shared_by_id=user.id))
    else:
        s.can_edit = bool(can_edit)
    db.flush()
    _log(db, user, e, "share", f"with {p.full_name}" + (" (can edit)" if can_edit else " (view only)"), ip=ip)
    if not p.vault_enabled and not is_boss(p):
        p.vault_enabled = True  # sharing a login with someone gives them the vault to see it
    from app.services.notifications import notify

    notify(db, [p.id], type="vault.shared", title=f"Login shared with you: {e.title}",
           body="Open Password Vault to use it.", actor_id=user.id, link="/employee/vault")
    return e


def unshare(db: Session, user: User, entry_id: int, person_id: int, *, ip: str | None) -> VaultEntry:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can change sharing.")
    e = _get(db, user, entry_id)
    s = next((x for x in e.shares if x.user_id == person_id), None)
    if s is not None:
        name = s.user.full_name if s.user else str(person_id)
        e.shares.remove(s)
        db.flush()
        _log(db, user, e, "unshare", f"from {name}", ip=ip)
    return e


def access_log(db: Session, user: User, *, limit: int = 200, entry_id: int | None = None) -> list[dict]:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can see the vault activity log.")
    stmt = select(VaultAccessLog).order_by(VaultAccessLog.created_at.desc()).limit(max(1, min(limit, 1000)))
    if entry_id:
        stmt = stmt.where(VaultAccessLog.entry_id == entry_id)
    return [{"id": r.id, "entry_id": r.entry_id, "entry_title": r.entry_title, "user_name": r.user_name,
             "action": r.action, "detail": r.detail, "created_at": r.created_at} for r in db.scalars(stmt)]
