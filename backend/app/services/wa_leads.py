"""v2.117.0: WhatsApp Leads, phase 1 (Boss, 2 Jan 2027).

WhatsApp enquiry (MSG91) -> central lead storage -> (phase 2: manual Doctor / Printer / Other marking -> Meta).

How a message comes in
- MSG91's "On Inbound Request Received" webhook POSTs JSON to /api/webhooks/msg91/whatsapp with our secret in a custom
  header (MSG91_WEBHOOK_SECRET in .env). The request is saved raw (wa_webhook_events) and answered 200 at once; the
  work happens after the answer (and again from the every-minute watcher if the server stopped in between).
- MSG91 pauses a webhook after any 4XX except 429, so a real MSG91 request is never answered 4XX: anything we can't read
  is saved as an error for review. Only a request without the right secret gets 401 (it isn't from MSG91).
- Fields used (MSG91 docs): customerNumber, customerName, integratedNumber, contentType, text, caption, filename, url,
  button, interactive, latitude, longitude, messages (may be a JSON array stored as text), uuid, ts.
- Duplicates: the message uuid (else the WhatsApp message id inside "messages") is stored once.
- One lead per customer phone, as digits with the country code (919876543210), whichever of our numbers they wrote to.
- Meta ad details (referral: source_id = ad id, source_url, headline, ctwa_clid, ...) are saved wherever they appear in
  the payload; if they aren't there they stay blank — never guessed.
- Attachments: MSG91 / WhatsApp media links expire, so each one is downloaded into storage/wa_leads/<lead id>/.
"""
from __future__ import annotations

import ipaddress
import json
import logging
import mimetypes
import re
import secrets
import socket
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import LeadAdSet, User, WaLead, WaLeadMessage, WaWebhookEvent
from app.services import lead_reports as lr
from app.services import orders as base
from app.services.errors import ForbiddenError, NotFoundError

logger = logging.getLogger("coreteam360.wa_leads")

STATUSES = {"pending": "Pending", "doctor": "Doctor", "printer": "Printer", "other": "Other / Irrelevant"}
MAX_BODY = 1_000_000  # bytes of one webhook request we keep
MAX_MEDIA = 25 * 1024 * 1024
MEDIA_TRIES = 5
PAGE = 50


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------------------- who can see it

def can_view(u: User) -> bool:
    """The Boss, Hitesh (ad sets manager), Satish Sir and Lallan Sir (management)."""
    return bool(u and u.is_active) and (lr.is_boss(u) or lr.is_ad_manager(u) or base.has_role(u, "management"))


def can_manage(u: User) -> bool:
    """Process a saved request again: the Boss and Hitesh."""
    return bool(u and u.is_active) and (lr.is_boss(u) or lr.is_ad_manager(u))


def _require_view(u: User) -> None:
    if not can_view(u):
        raise ForbiddenError("WhatsApp Leads are for the Boss, Hitesh, Satish Sir and Lallan Sir.")


# ----------------------------------------------------------------------------- small helpers

def normalize_phone(v: Any) -> str | None:
    """Digits with the country code: '+91 98765-43210' / '09876543210' / '9876543210' -> '919876543210'."""
    if v is None:
        return None
    d = re.sub(r"\D", "", str(v))
    if d.startswith("00"):
        d = d[2:]
    if len(d) == 11 and d.startswith("0"):
        d = "91" + d[1:]
    elif len(d) == 10:
        d = "91" + d
    d = d.lstrip("0")
    return d if 8 <= len(d) <= 15 else None


def _maybe_json(v: Any) -> Any:
    """MSG91 sends some values (messages, contacts, interactive, button) as JSON stored in a string."""
    if isinstance(v, str):
        t = v.strip()
        if t[:1] in ("[", "{"):
            try:
                return json.loads(t)
            except ValueError:
                return v
    return v


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or v in ([], {})


def _str(v: Any, n: int | None = None) -> str | None:
    if _blank(v):
        return None
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False)
    s = str(v).strip()
    return s[:n] if n else s


def _parse_ts(v: Any) -> datetime | None:
    if _blank(v):
        return None
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and v.strip().isdigit()):
            n = float(v)
            if n > 1e12:  # milliseconds
                n /= 1000
            return datetime.fromtimestamp(n, tz=timezone.utc)
        s = str(v).strip().replace("Z", "+00:00")
        d = datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


REFERRAL_KEYS = ("source_id", "source_url", "source_type", "headline", "body", "ctwa_clid", "media_type", "image_url",
                 "video_url", "thumbnail_url", "welcome_message")


def find_referral(*objs: Any) -> dict | None:
    """Meta's click-to-WhatsApp ad details, wherever MSG91 put them: a 'referral' object (top level, or inside
    'messages'), or the same keys loose. Returns only keys that are present — nothing is made up."""
    found: dict = {}

    def walk(o: Any, depth: int = 0) -> None:
        if depth > 6 or found.get("_done"):
            return
        o = _maybe_json(o)
        if isinstance(o, dict):
            ref = _maybe_json(o.get("referral"))
            if isinstance(ref, dict) and any(k in ref for k in REFERRAL_KEYS):
                for k in REFERRAL_KEYS:
                    if not _blank(ref.get(k)):
                        found.setdefault(k, ref[k])
                found["_done"] = True
                return
            if "ctwa_clid" in o or ("source_id" in o and "source_type" in o):
                for k in REFERRAL_KEYS:
                    if not _blank(o.get(k)):
                        found.setdefault(k, o[k])
            for v in o.values():
                walk(v, depth + 1)
        elif isinstance(o, list):
            for v in o[:20]:
                walk(v, depth + 1)

    for ob in objs:
        walk(ob)
    found.pop("_done", None)
    return found or None


# ----------------------------------------------------------------------------- 1. receive (the public webhook)

def secret_ok(presented: str | None) -> bool:
    want = get_settings().msg91_webhook_secret or ""
    if len(want) < 16:
        return False  # not set up: refuse everything rather than accept anyone
    return bool(presented) and secrets.compare_digest(presented.encode(), want.encode())


def save_raw(db: Session, body: bytes, content_type: str | None, ip: str | None) -> list[int]:
    """Save the request exactly as received. A JSON list is saved as one event per item. Never raises for bad input."""
    truncated = len(body) > MAX_BODY
    text = body[:MAX_BODY].decode("utf-8", errors="replace")
    payload: Any = None
    err = "The request was larger than 1 MB; only the first 1 MB was kept." if truncated else None
    try:
        payload = json.loads(text) if text.strip() else None
    except ValueError:
        try:  # some senders use form encoding
            qs = urllib.parse.parse_qs(text, keep_blank_values=True)
            if qs:
                payload = {k: (v[0] if len(v) == 1 else v) for k, v in qs.items()}
        except Exception:  # noqa: BLE001
            payload = None
    items = payload if isinstance(payload, list) and payload and all(isinstance(x, dict) for x in payload) else [payload]
    ids = []
    for it in items:
        ev = WaWebhookEvent(source="msg91", content_type=(content_type or "")[:120] or None, remote_ip=(ip or "")[:64] or None,
                            status="new", attempts=0)
        if isinstance(it, dict):
            ev.payload = it
            ev.uuid = _str(it.get("uuid"), 120)
            if err:
                ev.status, ev.error = "error", err
        else:
            ev.raw_text = text
            ev.status = "error"
            ev.error = err or ("The body is empty." if not text.strip() else "The body isn't JSON, so it couldn't be read.")
        db.add(ev)
        db.flush()
        ids.append(ev.id)
    return ids


# ----------------------------------------------------------------------------- 2. process (after the answer)

def process_events(ids: list[int]) -> None:
    """Background: turn saved requests into leads and messages, then save any attachments. Own DB sessions."""
    from app.core.database import SessionLocal

    msg_ids: list[int] = []
    for eid in ids:
        try:
            with SessionLocal() as db:
                mid = process_one(db, eid)
                db.commit()
                if mid:
                    msg_ids.append(mid)
        except IntegrityError:  # the same message arrived twice at the same moment
            _mark_duplicate(eid)
        except Exception:  # noqa: BLE001
            logger.exception("WhatsApp lead: processing event %s failed", eid)
            _mark_error(eid, "Processing failed on the server — see the server log. The Boss or Hitesh can process it again.")
    for mid in msg_ids:
        save_media(mid)


def _mark_duplicate(eid: int) -> None:
    from app.core.database import SessionLocal

    with SessionLocal() as db:
        db.execute(update(WaWebhookEvent).where(WaWebhookEvent.id == eid)
                   .values(status="duplicate", processed_at=utcnow(), attempts=WaWebhookEvent.attempts + 1))
        db.commit()


def _mark_error(eid: int, msg: str) -> None:
    from app.core.database import SessionLocal

    try:
        with SessionLocal() as db:
            db.execute(update(WaWebhookEvent).where(WaWebhookEvent.id == eid)
                       .values(status="error", error=msg[:2000], attempts=WaWebhookEvent.attempts + 1))
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("WhatsApp lead: could not mark event %s as error", eid)


def process_one(db: Session, eid: int) -> int | None:
    """Returns the new message id when a message with an attachment was stored (to save the file next)."""
    ev = db.scalar(select(WaWebhookEvent).where(WaWebhookEvent.id == eid).with_for_update(skip_locked=True))
    if ev is None or ev.status in ("processed", "duplicate", "ignored"):
        return None
    ev.attempts = (ev.attempts or 0) + 1
    d = ev.payload
    if not isinstance(d, dict):
        ev.status = "error"
        ev.error = ev.error or "The body couldn't be read."
        return None
    if str(d.get("direction") or "").strip().lower() == "outbound":
        ev.status, ev.processed_at, ev.error = "ignored", utcnow(), "Outbound message (sent by us) — not a lead."
        return None

    msgs = _maybe_json(d.get("messages"))
    first = msgs[0] if isinstance(msgs, list) and msgs and isinstance(msgs[0], dict) else (msgs if isinstance(msgs, dict) else {})
    phone = normalize_phone(d.get("customerNumber") or first.get("from"))
    if not phone:
        ev.status, ev.error = "error", "No customer number (customerNumber) in the request."
        return None
    uuid = _str(d.get("uuid"), 120) or _str(first.get("id"), 120)
    if uuid and db.scalar(select(WaLeadMessage.id).where(WaLeadMessage.uuid == uuid)):
        ev.status, ev.processed_at, ev.error = "duplicate", utcnow(), None
        return None

    ctype = _str(d.get("contentType"), 40) or _str(first.get("type"), 40)
    text = d.get("text")
    if isinstance(_maybe_json(text), dict):
        text = _maybe_json(text).get("body")
    if _blank(text) and isinstance(first.get("text"), dict):
        text = first["text"].get("body")
    button = _maybe_json(d.get("button"))
    if _blank(button) and first.get("button"):
        button = first.get("button")
    interactive = _maybe_json(d.get("interactive"))
    if _blank(interactive) and first.get("interactive"):
        interactive = first.get("interactive")
    loc = None
    if not _blank(d.get("latitude")) or not _blank(d.get("longitude")):
        loc = {"latitude": d.get("latitude"), "longitude": d.get("longitude")}
    elif isinstance(first.get("location"), dict):
        loc = first["location"]
    url = _str(d.get("url"))
    referral = find_referral(d, msgs)
    sent_at = _parse_ts(d.get("ts")) or _parse_ts(first.get("timestamp"))
    now = utcnow()
    at = sent_at or now
    number = normalize_phone(d.get("integratedNumber"))
    name = _str(d.get("customerName"), 200)
    body_text = _str(text)

    # one lead per phone — insert if new (safe when two messages arrive together)
    db.execute(pg_insert(WaLead).values(phone=phone, name=name, status="pending", first_message_at=at, last_message_at=at,
                                        message_count=0, first_number=number, last_number=number,
                                        first_text=body_text or _describe(ctype, d), created_at=now, updated_at=now)
               .on_conflict_do_nothing(index_elements=["phone"]))
    lead = db.scalar(select(WaLead).where(WaLead.phone == phone).with_for_update())
    m = WaLeadMessage(lead_id=lead.id, event_id=ev.id, uuid=uuid, integrated_number=number, customer_name=name,
                      content_type=ctype, text=body_text, caption=_str(d.get("caption")),
                      button=None if _blank(button) else button, interactive=None if _blank(interactive) else interactive,
                      location=loc, media_url=url, media_filename=_str(d.get("filename"), 255),
                      media_status="pending" if url else "none", referral=referral, sent_at=sent_at, received_at=now)
    db.add(m)
    lead.message_count = (lead.message_count or 0) + 1
    if at >= lead.last_message_at:
        lead.last_message_at = at
        lead.last_number = number or lead.last_number
    if at < lead.first_message_at:
        lead.first_message_at = at
    if name and not lead.name:
        lead.name = name
    if referral and not lead.referral:  # the ad that brought them (Meta sends it on the first message after a click)
        lead.referral = referral
        lead.ad_id = _str(referral.get("source_id"), 64)
        lead.ad_source_url = _str(referral.get("source_url"))
        lead.ad_headline = _str(referral.get("headline"))
        lead.ctwa_clid = _str(referral.get("ctwa_clid"))
    db.flush()
    ev.status, ev.processed_at, ev.error, ev.lead_id = "processed", now, None, lead.id
    return m.id if url else None


def _describe(ctype: str | None, d: dict) -> str | None:
    if _blank(ctype) or ctype == "text":
        return None
    label = {"image": "Photo", "document": "Document", "audio": "Voice note / audio", "video": "Video",
             "location": "Location", "contacts": "Contact card", "button": "Button reply",
             "interactive": "Reply", "sticker": "Sticker"}.get(str(ctype), str(ctype))
    cap = _str(d.get("caption"))
    return f"[{label}]" + (f" {cap}" if cap else "")


# ----------------------------------------------------------------------------- 3. attachments

def _media_dir(lead_id: int) -> Path:
    p = get_settings().storage_dir / "wa_leads" / str(lead_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _public_https(url: str) -> bool:
    """Only download from public https addresses (never from this server or the office network)."""
    try:
        u = urllib.parse.urlparse(url)
        if u.scheme != "https" or not u.hostname:
            return False
        for info in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        return True
    except (ValueError, OSError):
        return False


class _NoRedirectToPrivate(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001
        if not _public_https(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def save_media(msg_id: int) -> None:
    """Download one attachment into our storage. Tried up to 5 times (the watcher retries); never raises."""
    from app.core.database import SessionLocal

    try:
        with SessionLocal() as db:
            m = db.scalar(select(WaLeadMessage).where(WaLeadMessage.id == msg_id).with_for_update(skip_locked=True))
            if m is None or m.media_status != "pending" or not m.media_url:
                return
            m.media_attempts = (m.media_attempts or 0) + 1
            url = m.media_url
            try:
                if not _public_https(url):
                    raise ValueError("The link isn't a public https address.")
                opener = urllib.request.build_opener(_NoRedirectToPrivate)
                req = urllib.request.Request(url, headers={"User-Agent": "YesPrint-CRM360/1.0"})
                with opener.open(req, timeout=40) as r:  # noqa: S310 (checked above: public https only)
                    ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower() or None
                    data = r.read(MAX_MEDIA + 1)
                if len(data) > MAX_MEDIA:
                    raise ValueError("The file is larger than 25 MB.")
                if not data:
                    raise ValueError("The link returned an empty file.")
                ext = mimetypes.guess_extension(ctype or "") or Path(urllib.parse.urlparse(url).path).suffix[:8] or ".bin"
                if ext in (".jpe", ".jfif"):
                    ext = ".jpg"
                stored = secrets.token_hex(16) + ext
                (_media_dir(m.lead_id) / stored).write_bytes(data)
                m.media_stored, m.media_type, m.media_size = stored, ctype, len(data)
                m.media_status, m.media_error = "saved", None
            except Exception as e:  # noqa: BLE001
                m.media_error = str(e)[:300] or e.__class__.__name__
                if m.media_attempts >= MEDIA_TRIES:
                    m.media_status = "failed"
            db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("WhatsApp lead: saving media of message %s failed", msg_id)


def media_path(db: Session, user: User, msg_id: int) -> tuple[Path, str, str]:
    _require_view(user)
    m = db.get(WaLeadMessage, msg_id)
    if m is None or m.media_status != "saved" or not m.media_stored:
        raise NotFoundError("File not found.")
    p = _media_dir(m.lead_id) / m.media_stored
    if not p.is_file():
        raise NotFoundError("File not found.")
    name = m.media_filename or f"whatsapp-{m.id}{p.suffix}"
    return p, name, m.media_type or "application/octet-stream"


# ----------------------------------------------------------------------------- 4. watcher (every minute)

def sweep(db: Session) -> int:
    """Requests left 'new' (server stopped before processing) and attachments still to save."""
    old = utcnow() - timedelta(minutes=2)
    ids = list(db.scalars(select(WaWebhookEvent.id).where(WaWebhookEvent.status == "new", WaWebhookEvent.received_at < old,
                                                          WaWebhookEvent.attempts < 5).order_by(WaWebhookEvent.id).limit(50)))
    media = list(db.scalars(select(WaLeadMessage.id).where(WaLeadMessage.media_status == "pending",
                                                           WaLeadMessage.received_at < old)
                            .order_by(WaLeadMessage.id).limit(10)))
    if ids:
        process_events(ids)
    for mid in media:
        save_media(mid)
    return len(ids) + len(media)


# ----------------------------------------------------------------------------- 5. the page

def number_labels(db: Session) -> dict[str, str]:
    """Our WhatsApp numbers, named from the ad sets (WhatsApp number + who holds that phone)."""
    out: dict[str, str] = {}
    for a in db.scalars(select(LeadAdSet).where(LeadAdSet.whatsapp_number.is_not(None))):
        n = normalize_phone(a.whatsapp_number)
        if n and n not in out:
            out[n] = a.whatsapp_holder or a.name
    return out


def _filters(q, *, search: str | None, status: str | None, number: str | None, ad: str | None,
             date_from: str | None, date_to: str | None):
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(get_settings().timezone)
    if status in STATUSES:
        q = q.where(WaLead.status == status)
    if number:
        n = normalize_phone(number)
        if n:
            q = q.where(WaLead.id.in_(select(WaLeadMessage.lead_id).where(WaLeadMessage.integrated_number == n)))
    if ad == "with_ad":
        q = q.where(WaLead.ad_id.is_not(None))
    elif ad == "no_ad":
        q = q.where(WaLead.ad_id.is_(None))
    elif ad:
        q = q.where(WaLead.ad_id == ad[:64])
    if date_from:
        try:
            d = datetime.fromisoformat(date_from).replace(tzinfo=tz)
            q = q.where(WaLead.first_message_at >= d)
        except ValueError:
            pass
    if date_to:
        try:
            d = datetime.fromisoformat(date_to).replace(tzinfo=tz) + timedelta(days=1)
            q = q.where(WaLead.first_message_at < d)
        except ValueError:
            pass
    s = (search or "").strip()
    if s:
        digits = re.sub(r"\D", "", s)
        conds = [WaLead.name.ilike(f"%{s}%")]
        if len(digits) >= 4:
            conds.append(WaLead.phone.like(f"%{digits}%"))
        q = q.where(or_(*conds))
    return q


def _lead_out(x: WaLead, labels: dict[str, str]) -> dict:
    return {
        "id": x.id, "phone": x.phone, "name": x.name, "status": x.status, "status_label": STATUSES.get(x.status, x.status),
        "first_message_at": x.first_message_at, "last_message_at": x.last_message_at, "message_count": x.message_count,
        "first_number": x.first_number, "first_number_label": labels.get(x.first_number or ""),
        "last_number": x.last_number, "first_text": x.first_text,
        "ad_id": x.ad_id, "ad_headline": x.ad_headline, "ad_source_url": x.ad_source_url, "has_click_id": bool(x.ctwa_clid),
    }


def list_leads(db: Session, user: User, *, search: str | None = None, status: str | None = None,
               number: str | None = None, ad: str | None = None, date_from: str | None = None,
               date_to: str | None = None, page: int = 1) -> dict:
    _require_view(user)
    q = _filters(select(WaLead), search=search, status=status, number=number, ad=ad, date_from=date_from, date_to=date_to)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page or 1))
    rows = db.scalars(q.order_by(WaLead.last_message_at.desc(), WaLead.id.desc()).offset((page - 1) * PAGE).limit(PAGE)).all()
    labels = number_labels(db)
    from app.services import wa_marking as wm  # v2.118

    meta = wm.meta_summary(db, [x.id for x in rows])
    markers = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({x.marked_by_id for x in rows if x.marked_by_id})))} if rows else {}
    counts = dict(db.execute(select(WaLead.status, func.count()).group_by(WaLead.status)).all())
    numbers = sorted({n for (n,) in db.execute(select(WaLeadMessage.integrated_number).distinct()) if n})
    ads = db.execute(select(WaLead.ad_id, func.max(WaLead.ad_headline), func.count()).where(WaLead.ad_id.is_not(None))
                     .group_by(WaLead.ad_id).order_by(func.count().desc()).limit(100)).all()
    errors = db.scalar(select(func.count()).select_from(WaWebhookEvent).where(WaWebhookEvent.status == "error")) or 0
    return {
        "items": [_lead_out(x, labels) | {"marked_by": markers.get(x.marked_by_id or 0), "marked_at": x.marked_at,
                                           "meta": meta.get(x.id)} for x in rows],
        "total": total, "page": page, "page_size": PAGE,
        "can_mark": wm.can_mark(user), "meta_ready": wm.meta_ready(), "meta_pending": wm.pending_count(db),
        "counts": {k: counts.get(k, 0) for k in STATUSES}, "statuses": STATUSES,
        "numbers": [{"number": n, "label": labels.get(n)} for n in numbers],
        "ads": [{"ad_id": a, "headline": h, "leads": c} for a, h, c in ads],
        "errors": errors, "can_manage": can_manage(user),
        "webhook_ready": len(get_settings().msg91_webhook_secret or "") >= 16,
    }


def _msg_out(m: WaLeadMessage, labels: dict[str, str]) -> dict:
    return {
        "id": m.id, "uuid": m.uuid, "number": m.integrated_number, "number_label": labels.get(m.integrated_number or ""),
        "customer_name": m.customer_name, "content_type": m.content_type, "text": m.text, "caption": m.caption,
        "button": m.button, "interactive": m.interactive, "location": m.location,
        "media_filename": m.media_filename, "media_status": m.media_status, "media_type": m.media_type,
        "media_size": m.media_size, "media_error": m.media_error if m.media_status != "saved" else None,
        "media_link": f"/api/wa-leads/messages/{m.id}/file" if m.media_status == "saved" else None,
        "referral": m.referral, "sent_at": m.sent_at, "received_at": m.received_at, "event_id": m.event_id,
    }


def lead_detail(db: Session, user: User, lead_id: int) -> dict:
    _require_view(user)
    x = db.get(WaLead, lead_id)
    if x is None:
        raise NotFoundError("Lead not found.")
    labels = number_labels(db)
    msgs = db.scalars(select(WaLeadMessage).where(WaLeadMessage.lead_id == x.id)
                      .order_by(WaLeadMessage.received_at, WaLeadMessage.id)).all()
    out = _lead_out(x, labels)
    out.update({"referral": x.referral, "ctwa_clid": x.ctwa_clid, "messages": [_msg_out(m, labels) for m in msgs]})
    from app.services import wa_marking as wm  # v2.118: marking, history, Meta calls

    out.update(wm.lead_extra(db, x))
    out["can_mark"] = wm.can_mark(user)
    out["can_retry"] = wm.can_send(user)
    return out


def list_events(db: Session, user: User, *, status: str | None = None, page: int = 1) -> dict:
    _require_view(user)
    q = select(WaWebhookEvent)
    if status in ("new", "processed", "duplicate", "ignored", "error"):
        q = q.where(WaWebhookEvent.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page or 1))
    rows = db.scalars(q.order_by(WaWebhookEvent.id.desc()).offset((page - 1) * PAGE).limit(PAGE)).all()
    counts = dict(db.execute(select(WaWebhookEvent.status, func.count()).group_by(WaWebhookEvent.status)).all())
    return {
        "items": [{
            "id": e.id, "received_at": e.received_at, "uuid": e.uuid, "status": e.status, "error": e.error,
            "attempts": e.attempts, "lead_id": e.lead_id, "content_type": e.content_type,
            "customer": _str((e.payload or {}).get("customerNumber")) if isinstance(e.payload, dict) else None,
            "has_referral": bool(find_referral(e.payload)) if isinstance(e.payload, dict) else False,
            "payload": e.payload, "raw_text": (e.raw_text or "")[:20000] or None,
        } for e in rows],
        "total": total, "page": page, "page_size": PAGE, "counts": counts, "can_manage": can_manage(user),
    }


def reprocess(db: Session, user: User, event_id: int) -> dict:
    if not can_manage(user):
        raise ForbiddenError("Only the Boss or Hitesh can process a request again.")
    ev = db.get(WaWebhookEvent, event_id)
    if ev is None:
        raise NotFoundError("Request not found.")
    if ev.status not in ("error", "new"):
        return {"status": ev.status}
    if not isinstance(ev.payload, dict):
        return {"status": ev.status, "error": ev.error}
    ev.status, ev.error = "new", None
    db.flush()
    mid = process_one(db, ev.id)
    db.flush()
    return {"status": ev.status, "error": ev.error, "lead_id": ev.lead_id, "media_message_id": mid}


def to_xlsx(db: Session, user: User, **filters: Any) -> bytes:
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from zoneinfo import ZoneInfo

    _require_view(user)
    tz = ZoneInfo(get_settings().timezone)
    q = _filters(select(WaLead), **filters).order_by(WaLead.first_message_at.desc()).limit(20000)
    labels = number_labels(db)
    wb = Workbook()
    ws = wb.active
    ws.title = "WhatsApp Leads"
    head = ["Lead ID", "Name", "Phone", "Status", "First message on", "Last message on", "Messages", "Received on number",
            "Number name", "Ad ID", "Ad headline", "Ad link", "Ad click ID present", "First message", "Marked by", "Marked on"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="12203B")
    for x in db.scalars(q):
        ws.append([x.id, x.name or "", x.phone, STATUSES.get(x.status, x.status),
                   x.first_message_at.astimezone(tz).strftime("%d %b %Y %H:%M"),
                   x.last_message_at.astimezone(tz).strftime("%d %b %Y %H:%M"), x.message_count, x.first_number or "",
                   labels.get(x.first_number or "", ""), x.ad_id or "", x.ad_headline or "", x.ad_source_url or "",
                   "Yes" if x.ctwa_clid else "No", (x.first_text or "")[:2000],
                   (db.get(User, x.marked_by_id).full_name if x.marked_by_id and db.get(User, x.marked_by_id) else ""),
                   x.marked_at.astimezone(tz).strftime("%d %b %Y %H:%M") if x.marked_at else ""])
    widths = [8, 24, 15, 14, 18, 18, 9, 15, 18, 20, 30, 30, 10, 60, 18, 18]
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(vertical="top", wrap_text=True)
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

