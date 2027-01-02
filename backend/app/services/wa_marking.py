"""v2.118.0: WhatsApp Leads phase 2 — manual marking and the Meta reporting (Boss, 2 Jan 2027: "marking now, Meta later").

Marking
- The Boss, Hitesh (ad sets manager) and Satish Sir mark a lead Doctor / Printer / Other (one or many at a time) and can
  change it later. Every change is kept in wa_lead_history (who, when, old, new). Lallan Sir can view only.

Meta (meta_sync_log; each row is one call, kept with Meta's answer)
- Doctor  -> Conversions API for business messaging, event "QualifiedLead" (Boss confirmed):
             POST https://graph.facebook.com/{version}/{META_DATASET_ID}/events
             data[0] = {event_name, event_time, event_id, action_source: "business_messaging", messaging_channel: "whatsapp",
                        user_data: {whatsapp_business_account_id: META_WABA_ID, ctwa_clid}}
             Meta requires the ad click id (ctwa_clid) — a lead without one is logged "not_reportable", never guessed.
             Sent once per lead (unique index on a sent QualifiedLead; a fixed event_id lets Meta drop a repeat too).
             A sent event can't be recalled if the marking changes later.
- Printer -> Custom Audience "Printers – exclude" (created by Hitesh in Ads Manager):
             POST / DELETE https://graph.facebook.com/{version}/{META_PRINTER_AUDIENCE_ID}/users
             payload = {"schema": "PHONE_SHA256", "data": [sha256(digits with country code)]}
             Added when marked Printer; removed again if the marking changes away from Printer.
- Other   -> nothing.
- v2.120 (Boss, 2 Jan 2027): NOTHING goes to Meta by itself — no sending right after marking, no every-minute
  sending, no automatic retries. Marking only prepares the call ("Not sent yet"); it goes when the Boss, Hitesh or
  Satish Sir press "Send to Meta" (all prepared calls, the selected leads, or one lead), and only for marked leads.
  A failed call stays "Failed" until Send is pressed again. Changing a marking before sending cancels the prepared call.
  The token is sent in a header and never stored or logged.
"""
from __future__ import annotations

import hashlib
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import MetaSyncLog, User, WaLead, WaLeadHistory
from app.services import lead_reports as lr
from app.services import wa_leads as wl
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

logger = logging.getLogger("coreteam360.wa_meta")

MARKS = ("doctor", "printer", "other")
MARKER_USERNAMES = {"satish"}  # with the Boss and Hitesh (ad sets manager)
ACTIONS = {"qualified_lead": "Doctor → Meta QualifiedLead", "audience_add": "Printer → added to exclusion audience",
           "audience_remove": "Removed from exclusion audience"}
SYNC_STATUS = {"queued": "Not sent yet", "sent": "Sent", "failed": "Failed", "not_reportable": "Not reportable",
               "cancelled": "Cancelled"}
MAX_TRIES = 8
GRAPH = "https://graph.facebook.com"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def can_mark(u: User) -> bool:
    return bool(u and u.is_active) and (lr.is_boss(u) or lr.is_ad_manager(u)
                                        or (u.username or "").lower() in MARKER_USERNAMES)


def meta_ready() -> dict:
    s = get_settings()
    have = {"token": bool(s.meta_access_token), "waba": bool(s.meta_waba_id), "dataset": bool(s.meta_dataset_id),
            "audience": bool(s.meta_printer_audience_id)}
    return {"doctor": have["token"] and have["waba"] and have["dataset"], "printer": have["token"] and have["audience"],
            "missing": [k for k, v in {"META_ACCESS_TOKEN": have["token"], "META_WABA_ID": have["waba"],
                                       "META_DATASET_ID": have["dataset"],
                                       "META_PRINTER_AUDIENCE_ID": have["audience"]}.items() if not v]}


# ----------------------------------------------------------------------------- marking

def mark(db: Session, user: User, lead_ids: list[int], status: str, note: str | None = None) -> list[int]:
    """Mark one or many leads. Returns the ids of Meta calls queued (sent right after, in the background)."""
    if not can_mark(user):
        raise ForbiddenError("Only the Boss, Hitesh and Satish Sir can mark WhatsApp leads.")
    if status not in MARKS:
        raise ServiceError("Choose Doctor, Printer or Other.", field="status")
    ids = list(dict.fromkeys(int(i) for i in lead_ids or []))[:500]
    if not ids:
        raise ServiceError("Choose the lead(s) to mark.")
    leads = list(db.scalars(select(WaLead).where(WaLead.id.in_(ids)).with_for_update()))
    if len(leads) != len(ids):
        raise NotFoundError("Lead not found.")
    queued: list[int] = []
    now = utcnow()
    note = (note or "").strip()[:300] or None
    for x in leads:
        old = x.status
        if old == status:
            continue
        x.status, x.marked_by_id, x.marked_at = status, user.id, now
        db.add(WaLeadHistory(lead_id=x.id, user_id=user.id, field="status", old_value=old, new_value=status, note=note, at=now))
        queued += _plan_meta(db, user, x, old, status, now)
    db.flush()
    return queued


def _last(db: Session, lead_id: int, action: str, statuses: tuple[str, ...]) -> MetaSyncLog | None:
    return db.scalar(select(MetaSyncLog).where(MetaSyncLog.lead_id == lead_id, MetaSyncLog.action == action,
                                               MetaSyncLog.status.in_(statuses)).order_by(MetaSyncLog.id.desc()).limit(1))


def _in_audience(db: Session, lead_id: int) -> bool:
    """True if the last audience call that went through was an add."""
    last = db.scalar(select(MetaSyncLog).where(MetaSyncLog.lead_id == lead_id,
                                               MetaSyncLog.action.in_(("audience_add", "audience_remove")),
                                               MetaSyncLog.status == "sent").order_by(MetaSyncLog.id.desc()).limit(1))
    return bool(last and last.action == "audience_add")


def _cancel(db: Session, lead_id: int, action: str, why: str) -> None:
    for j in db.scalars(select(MetaSyncLog).where(MetaSyncLog.lead_id == lead_id, MetaSyncLog.action == action,
                                                  MetaSyncLog.status.in_(("queued", "failed")))):
        j.status, j.last_error = "cancelled", why


def _queue(db: Session, user: User, x: WaLead, action: str, now: datetime) -> MetaSyncLog:
    j = MetaSyncLog(lead_id=x.id, action=action, status="queued", requested_by_id=user.id, attempts=0, next_try_at=now,
                    event_time=now if action == "qualified_lead" else None,
                    event_id=f"yesprint-wa-lead-{x.id}-qualified" if action == "qualified_lead" else None)
    ready = meta_ready()
    if not (ready["doctor"] if action == "qualified_lead" else ready["printer"]):
        j.last_error = "The Meta keys aren't on the server yet — it can be sent once they are added."
    db.add(j)
    db.flush()
    return j


def _plan_meta(db: Session, user: User, x: WaLead, old: str, new: str, now: datetime) -> list[int]:
    out: list[int] = []
    # leaving Printer: take the number out of the exclusion audience (or just drop a call not sent yet)
    if old == "printer" and new != "printer":
        _cancel(db, x.id, "audience_add", "Marking changed before it was sent.")
        if _in_audience(db, x.id):
            out.append(_queue(db, user, x, "audience_remove", now).id)
    # leaving Doctor: a QualifiedLead not sent yet is dropped (one already sent can't be recalled)
    if old == "doctor" and new != "doctor":
        _cancel(db, x.id, "qualified_lead", "Marking changed before it was sent.")
    if new == "printer":
        _cancel(db, x.id, "audience_remove", "Marked Printer again.")
        if not _in_audience(db, x.id) and not _last(db, x.id, "audience_add", ("queued", "failed")):
            out.append(_queue(db, user, x, "audience_add", now).id)
    if new == "doctor" and not _last(db, x.id, "qualified_lead", ("sent", "queued", "failed")):
        if not x.ctwa_clid:
            db.add(MetaSyncLog(lead_id=x.id, action="qualified_lead", status="not_reportable", requested_by_id=user.id,
                               last_error="No Meta ad click ID (ctwa_clid) for this lead — Meta needs it for a "
                                          "WhatsApp conversion, so nothing can be sent (direct chat, a WhatsApp Status ad, "
                                          "or MSG91 didn't pass the ad details on)."))
        else:
            out.append(_queue(db, user, x, "qualified_lead", now).id)
    return out


# ----------------------------------------------------------------------------- sending

def _request(method: str, url: str, *, json_body: dict | None = None, form: dict | None = None) -> tuple[int, dict]:
    token = get_settings().meta_access_token
    headers = {"Authorization": f"Bearer {token}", "User-Agent": "YesPrint-CRM360/1.0"}
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode()
        headers["Content-Type"] = "application/json"
    elif form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 (fixed graph.facebook.com URL)
            body = r.read().decode("utf-8", errors="replace")
            code = r.status
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        code = e.code
    try:
        out = json.loads(body) if body else {}
    except ValueError:
        out = {"raw": body[:2000]}
    return code, out if isinstance(out, dict) else {"data": out}


def phone_hash(phone: str) -> str:
    """Meta: digits only, with the country code, no leading zeros — then SHA-256 (lower-case hex)."""
    digits = "".join(ch for ch in phone if ch.isdigit()).lstrip("0")
    return hashlib.sha256(digits.encode()).hexdigest()


def send_one(db: Session, j: MetaSyncLog) -> None:
    s = get_settings()
    ready = meta_ready()
    x = db.get(WaLead, j.lead_id)
    if x is None:
        j.status, j.last_error = "cancelled", "Lead deleted."
        return
    if j.action == "qualified_lead" and not ready["doctor"]:
        j.last_error = "Waiting for the Meta keys on the server: " + ", ".join(k for k in ready["missing"] if k != "META_PRINTER_AUDIENCE_ID")
        return
    if j.action in ("audience_add", "audience_remove") and not ready["printer"]:
        j.last_error = "Waiting for the Meta keys on the server: " + ", ".join(k for k in ready["missing"] if k in ("META_ACCESS_TOKEN", "META_PRINTER_AUDIENCE_ID"))
        return
    j.attempts = (j.attempts or 0) + 1
    ver = (s.meta_graph_version or "v25.0").strip("/")
    try:
        if j.action == "qualified_lead":
            if not x.ctwa_clid:
                j.status, j.last_error = "not_reportable", "No Meta ad click ID (ctwa_clid) for this lead."
                return
            when = j.event_time or utcnow()
            body = {"data": [{
                "event_name": "QualifiedLead", "event_time": int(when.timestamp()), "event_id": j.event_id,
                "action_source": "business_messaging", "messaging_channel": "whatsapp",
                "user_data": {"whatsapp_business_account_id": s.meta_waba_id, "ctwa_clid": x.ctwa_clid},
            }]}
            code, out = _request("POST", f"{GRAPH}/{ver}/{s.meta_dataset_id}/events", json_body=body)
            ok = 200 <= code < 300 and int(out.get("events_received") or 0) >= 1
        else:
            payload = json.dumps({"schema": "PHONE_SHA256", "data": [phone_hash(x.phone)]})
            code, out = _request("POST" if j.action == "audience_add" else "DELETE",
                                 f"{GRAPH}/{ver}/{s.meta_printer_audience_id}/users", form={"payload": payload})
            ok = 200 <= code < 300 and "error" not in out
        j.response = out
        err = out.get("error") if isinstance(out.get("error"), dict) else None
        j.fbtrace_id = (out.get("fbtrace_id") or (err or {}).get("fbtrace_id") or "")[:80] or None
        if ok:
            j.status, j.sent_at, j.last_error, j.next_try_at = "sent", utcnow(), None, None
        else:
            msg = (err or {}).get("error_user_msg") or (err or {}).get("message") or f"Meta answered HTTP {code}."
            _failed(j, f"HTTP {code}: {msg}")
    except Exception as e:  # noqa: BLE001 — network trouble: try again later
        _failed(j, f"Couldn't reach Meta: {e.__class__.__name__}: {str(e)[:200]}")


def _failed(j: MetaSyncLog, msg: str) -> None:
    j.status, j.last_error = "failed", msg[:2000]
    j.next_try_at = utcnow() + timedelta(minutes=min(240, 2 ** max(0, (j.attempts or 1) - 1) * 2))


def can_send(u: User) -> bool:
    """v2.120: who may press "Send to Meta" — the same people who mark (the Boss, Hitesh, Satish Sir)."""
    return can_mark(u)


SEND_LIMIT = 60  # per press (each call takes about a second; the rest go with the next press)


def send_now(db: Session, user: User, lead_ids: list[int] | None = None) -> dict:
    """v2.120 (Boss, 2 Jan 2027): nothing goes to Meta by itself — only when "Send to Meta" is pressed, and only the
    marked leads' calls that haven't gone yet (not sent, or failed). lead_ids limits it to those leads."""
    if not can_send(user):
        raise ForbiddenError("Only the Boss, Hitesh and Satish Sir can send to Meta.")
    ready = meta_ready()
    allowed = (["qualified_lead"] if ready["doctor"] else []) + (["audience_add", "audience_remove"] if ready["printer"] else [])
    if not allowed:
        raise ServiceError("The Meta keys aren't on the server yet (" + ", ".join(ready["missing"]) + "). "
                           "Ask Hitesh to add them, then press Send again.")
    q = select(MetaSyncLog).where(MetaSyncLog.status.in_(("queued", "failed")), MetaSyncLog.action.in_(allowed))
    if lead_ids:
        q = q.where(MetaSyncLog.lead_id.in_([int(i) for i in lead_ids][:500]))
    jobs = list(db.scalars(q.order_by(MetaSyncLog.id).limit(SEND_LIMIT).with_for_update(skip_locked=True)))
    for j in jobs:
        send_one(db, j)
        db.flush()
    sent = sum(1 for j in jobs if j.status == "sent")
    failed = sum(1 for j in jobs if j.status == "failed")
    not_rep = sum(1 for j in jobs if j.status == "not_reportable")
    left_q = select(func.count()).select_from(MetaSyncLog).where(MetaSyncLog.status.in_(("queued", "failed")))
    if lead_ids:
        left_q = left_q.where(MetaSyncLog.lead_id.in_([int(i) for i in lead_ids][:500]))
    left = (db.scalar(left_q) or 0) - failed
    waiting_keys = db.scalar(select(func.count()).select_from(MetaSyncLog).where(
        MetaSyncLog.status.in_(("queued", "failed")), MetaSyncLog.action.not_in(allowed))) or 0
    return {"tried": len(jobs), "sent": sent, "failed": failed, "not_reportable": not_rep,
            "left": max(0, left - waiting_keys), "waiting_keys": waiting_keys}


def pending_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(MetaSyncLog).where(MetaSyncLog.status.in_(("queued", "failed")))) or 0


def retry(db: Session, user: User, job_id: int) -> dict:
    """Send one call again now (the "Send again" link)."""
    if not can_send(user):
        raise ForbiddenError("Only the Boss, Hitesh and Satish Sir can send to Meta.")
    j = db.get(MetaSyncLog, job_id)
    if j is None:
        raise NotFoundError("Not found.")
    if j.status not in ("failed", "queued"):
        raise ServiceError("Only a call that hasn't gone yet can be sent.")
    return send_now(db, user, [j.lead_id])


# ----------------------------------------------------------------------------- for the page

def _name(db: Session, uid: int | None, cache: dict) -> str | None:
    if uid is None:
        return None
    if uid not in cache:
        u = db.get(User, uid)
        cache[uid] = u.full_name if u else None
    return cache[uid]


def job_out(db: Session, j: MetaSyncLog, cache: dict, lead: WaLead | None = None) -> dict:
    return {"id": j.id, "lead_id": j.lead_id, "action": j.action, "action_label": ACTIONS.get(j.action, j.action),
            "status": j.status, "status_label": SYNC_STATUS.get(j.status, j.status), "attempts": j.attempts,
            "last_error": j.last_error, "response": j.response, "fbtrace_id": j.fbtrace_id, "event_id": j.event_id,
            "created_at": j.created_at, "sent_at": j.sent_at, "next_try_at": j.next_try_at,
            "requested_by": _name(db, j.requested_by_id, cache),
            "lead_name": lead.name if lead else None, "lead_phone": lead.phone if lead else None}


def lead_extra(db: Session, x: WaLead) -> dict:
    cache: dict = {}
    hist = db.scalars(select(WaLeadHistory).where(WaLeadHistory.lead_id == x.id).order_by(WaLeadHistory.at, WaLeadHistory.id)).all()
    jobs = db.scalars(select(MetaSyncLog).where(MetaSyncLog.lead_id == x.id).order_by(MetaSyncLog.id)).all()
    return {
        "marked_by": _name(db, x.marked_by_id, cache), "marked_at": x.marked_at,
        "history": [{"at": h.at, "by": _name(db, h.user_id, cache), "old": h.old_value, "new": h.new_value,
                     "old_label": wl.STATUSES.get(h.old_value or "", h.old_value), "new_label": wl.STATUSES.get(h.new_value or "", h.new_value),
                     "note": h.note} for h in hist],
        "meta_calls": [job_out(db, j, cache) for j in jobs],
    }


def meta_summary(db: Session, lead_ids: list[int]) -> dict[int, dict]:
    """Latest Meta call per lead, for the list."""
    if not lead_ids:
        return {}
    out: dict[int, dict] = {}
    for j in db.scalars(select(MetaSyncLog).where(MetaSyncLog.lead_id.in_(lead_ids)).order_by(MetaSyncLog.id)):
        if j.status == "cancelled":
            continue
        out[j.lead_id] = {"action": j.action, "status": j.status, "status_label": SYNC_STATUS.get(j.status, j.status)}
    return out


def list_jobs(db: Session, user: User, *, status: str | None = None, page: int = 1) -> dict:
    wl._require_view(user)
    q = select(MetaSyncLog)
    if status in SYNC_STATUS:
        q = q.where(MetaSyncLog.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    page = max(1, int(page or 1))
    rows = db.scalars(q.order_by(MetaSyncLog.id.desc()).offset((page - 1) * wl.PAGE).limit(wl.PAGE)).all()
    leads = {x.id: x for x in db.scalars(select(WaLead).where(WaLead.id.in_({j.lead_id for j in rows})))} if rows else {}
    counts = dict(db.execute(select(MetaSyncLog.status, func.count()).group_by(MetaSyncLog.status)).all())
    cache: dict = {}
    return {"items": [job_out(db, j, cache, leads.get(j.lead_id)) for j in rows], "total": total, "page": page,
            "page_size": wl.PAGE, "counts": counts, "statuses": SYNC_STATUS, "ready": meta_ready(),
            "can_retry": can_send(user), "pending": pending_count(db)}
