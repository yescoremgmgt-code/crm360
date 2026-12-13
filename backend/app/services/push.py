"""Phone push notifications: subscriptions + background delivery.

Every in-app notification (new task, new message, review decision, deadline reminder,
announcement…) is also sent to the recipient's subscribed phones, so the phone rings
even when Yes Print CRM 360 is closed. Sending happens on a background thread after the
database commit, so a slow push service never slows down the app.
"""
from __future__ import annotations

import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import PushSubscription, User
from app.services import webpush

log = logging.getLogger("coreteam360.push")
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="push")
MAX_PER_USER = 10  # phones/browsers per person
MAX_FAILURES = 20  # give up on a subscription that keeps failing


def _hash(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()


@lru_cache(maxsize=1)
def _key():
    return webpush.load_or_create_vapid_key(get_settings().vapid_key_file)


def public_key() -> str:
    return webpush.public_key_b64(_key())


def enabled() -> bool:
    s = get_settings()
    return s.push_enabled and s.environment != "test"


# ----------------------------------------------------------------------------- subscriptions

def subscribe(db: Session, user: User, *, endpoint: str, p256dh: str, auth: str, user_agent: str | None) -> None:
    if not endpoint.startswith("https://"):
        raise ValueError("Push endpoint must use https")
    h = _hash(endpoint)
    row = db.scalar(select(PushSubscription).where(PushSubscription.endpoint_hash == h))
    if row is None:
        row = PushSubscription(endpoint=endpoint, endpoint_hash=h, user_id=user.id, p256dh=p256dh, auth=auth)
        db.add(row)
    # The same phone may switch user (shared phone): it now belongs to whoever subscribed last.
    row.user_id, row.p256dh, row.auth, row.failures = user.id, p256dh, auth, 0
    row.user_agent = (user_agent or "")[:512] or None
    db.flush()
    # Keep only the newest MAX_PER_USER subscriptions per person.
    ids = db.scalars(
        select(PushSubscription.id)
        .where(PushSubscription.user_id == user.id)
        .order_by(PushSubscription.created_at.desc(), PushSubscription.id.desc())
        .offset(MAX_PER_USER)
    ).all()
    if ids:
        db.execute(delete(PushSubscription).where(PushSubscription.id.in_(ids)))


def unsubscribe(db: Session, user: User, endpoint: str) -> None:
    db.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint_hash == _hash(endpoint), PushSubscription.user_id == user.id
        )
    )


def remove_all_for_user(db: Session, user_id: int) -> None:
    """Called when someone is deactivated, so their phone stops getting company notifications."""
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user_id))


def count_for_user(db: Session, user_id: int) -> int:
    return len(db.scalars(select(PushSubscription.id).where(PushSubscription.user_id == user_id)).all())


# ----------------------------------------------------------------------------- delivery

def dispatch(messages: list[tuple[int, dict]]) -> None:
    """Queue (user_id, payload) pairs for delivery. Returns immediately."""
    if messages and enabled():
        _pool.submit(_deliver, messages)


def _deliver(messages: list[tuple[int, dict]]) -> None:
    from app.core.database import SessionLocal  # local import: avoid a start-up cycle

    settings = get_settings()
    try:
        key = _key()
    except Exception:  # noqa: BLE001
        log.exception("Push key unavailable")
        return
    with SessionLocal() as db:
        user_ids = {uid for uid, _ in messages}
        subs = db.scalars(
            select(PushSubscription)
            .join(User, User.id == PushSubscription.user_id)
            .where(PushSubscription.user_id.in_(user_ids), User.is_active.is_(True), User.deleted_at.is_(None))
        ).all()
        by_user: dict[int, list[PushSubscription]] = {}
        for s in subs:
            by_user.setdefault(s.user_id, []).append(s)
        for uid, payload in messages:
            for s in by_user.get(uid, []):
                try:
                    r = webpush.send(
                        key, endpoint=s.endpoint, p256dh=s.p256dh, auth=s.auth,
                        data=payload, subject=settings.vapid_subject,
                    )
                except Exception:  # noqa: BLE001 — a broken subscription must not stop the others
                    log.exception("Push to subscription %s failed", s.id)
                    r = webpush.PushResult(status=0, gone=False)
                if r.gone or (r.status == 0 and s.failures + 1 >= MAX_FAILURES):
                    db.delete(s)
                elif 200 <= r.status < 300:
                    s.last_success_at, s.failures = datetime.now(timezone.utc), 0
                else:
                    s.failures += 1
                    log.warning("Push to subscription %s returned %s", s.id, r.status)
        db.commit()


def payload_for(*, title: str, body: str | None, link: str | None, type: str, tag: str | None,
                urgent: bool = False) -> dict:
    return {
        "title": title[:120],
        "body": (body or "")[:240],
        "url": link or "/",
        "type": type,
        "tag": tag or type,
        "urgent": urgent,  # v2.30: high-priority group — stays on screen, stronger vibration
    }
