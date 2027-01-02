"""v2.119.0 (Boss, 2 Jan 2027 — "the CRM is getting heavy, some phones find it difficult to open it"): Speed report.

Each person's CRM (browser or installed app) measures how long pages take and sends it here in small batches:
- open : the app was opened / reloaded — from the tap to the page showing with its data
- page : moved to another page inside the CRM — from the tap to the page's data having loaded
with the device (model / Android version where the phone tells it, memory, processor cores, network type, installed
app or not). The Boss sees the slowest pages, people and phones. Kept 60 days."""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import PerfSample, User
from app.services import lead_reports as lr
from app.services.errors import ForbiddenError

KEEP_DAYS = 60
MAX_PER_DAY = 400  # samples per person per day (a broken phone can't flood the table)
MAX_MS = 120_000


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _clean_path(p: str) -> str:
    p = (p or "/").split("?")[0].split("#")[0][:160] or "/"
    return re.sub(r"/\d+(?=/|$)", "/:id", p)


def _s(v, n: int) -> str | None:
    if v is None:
        return None
    s = " ".join(str(v).split())[:n]
    return s or None


def save(db: Session, user: User, samples: list[dict]) -> int:
    today = utcnow() - timedelta(hours=24)
    used = db.scalar(select(func.count()).select_from(PerfSample).where(PerfSample.user_id == user.id,
                                                                       PerfSample.at >= today)) or 0
    n = 0
    for x in samples[: max(0, min(20, MAX_PER_DAY - used))]:
        try:
            ms = int(x.get("ms"))
        except (TypeError, ValueError):
            continue
        kind = x.get("kind")
        if kind not in ("open", "page") or ms < 0:
            continue
        mem = x.get("memory_gb")
        try:
            mem = Decimal(str(mem)).quantize(Decimal("0.01")) if mem is not None and 0 < float(mem) < 100 else None
        except (ValueError, ArithmeticError):
            mem = None
        cpus = x.get("cpus")
        sw = x.get("screen_w")
        req = x.get("requests")
        db.add(PerfSample(
            user_id=user.id, kind=kind, path=_clean_path(str(x.get("path") or "/")), ms=min(ms, MAX_MS),
            timed_out=bool(x.get("timed_out")), requests=int(req) if isinstance(req, int) and 0 <= req < 1000 else None,
            device=_s(x.get("device"), 80), os=_s(x.get("os"), 40), browser=_s(x.get("browser"), 40),
            installed=bool(x.get("installed")) if x.get("installed") is not None else None, memory_gb=mem,
            cpus=int(cpus) if isinstance(cpus, int) and 0 < cpus < 256 else None, net=_s(x.get("net"), 12),
            screen_w=int(sw) if isinstance(sw, int) and 0 < sw < 20000 else None, app_version=_s(x.get("app_version"), 20),
        ))
        n += 1
    return n


def cleanup(db: Session) -> None:
    db.execute(delete(PerfSample).where(PerfSample.at < utcnow() - timedelta(days=KEEP_DAYS)))


def _secs(v) -> float | None:
    return None if v is None else round(float(v) / 1000, 1)


def report(db: Session, user: User, *, days: int = 7, user_id: int | None = None, kind: str | None = None) -> dict:
    if not lr.is_boss(user):
        raise ForbiddenError("The Speed report is for the Boss.")
    days = max(1, min(int(days or 7), KEEP_DAYS))
    since = utcnow() - timedelta(days=days)
    where = [PerfSample.at >= since]
    if user_id:
        where.append(PerfSample.user_id == user_id)
    if kind in ("open", "page"):
        where.append(PerfSample.kind == kind)
    med = func.percentile_cont(0.5).within_group(PerfSample.ms)
    p90 = func.percentile_cont(0.9).within_group(PerfSample.ms)

    overall = db.execute(select(PerfSample.kind, func.count(), med, p90).where(*where).group_by(PerfSample.kind)).all()

    pages = db.execute(select(PerfSample.path, PerfSample.kind, func.count(), med, p90, func.max(PerfSample.ms))
                       .where(*where).group_by(PerfSample.path, PerfSample.kind).having(func.count() >= 1)
                       .order_by(med.desc()).limit(60)).all()

    people_rows = db.execute(select(PerfSample.user_id, func.count(), med, p90,
                                    func.count().filter(PerfSample.timed_out.is_(True)))
                             .where(*where).group_by(PerfSample.user_id).order_by(med.desc())).all()
    # each person's latest device
    latest = {}
    for s in db.scalars(select(PerfSample).where(*where).order_by(PerfSample.at.desc()).limit(3000)):
        latest.setdefault(s.user_id, s)
    names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_([r[0] for r in people_rows if r[0]])))}

    def dev(s: PerfSample | None) -> dict | None:
        if s is None:
            return None
        return {"device": s.device, "os": s.os, "browser": s.browser, "installed": s.installed,
                "memory_gb": float(s.memory_gb) if s.memory_gb is not None else None, "cpus": s.cpus, "net": s.net,
                "screen_w": s.screen_w, "app_version": s.app_version}

    people = [{"user_id": uid, "name": names.get(uid, "—"), "samples": c, "median_s": _secs(m), "p90_s": _secs(p),
               "timeouts": t, "device": dev(latest.get(uid))} for uid, c, m, p, t in people_rows]

    by_memory = db.execute(select(PerfSample.memory_gb, func.count(), med, p90).where(*where)
                           .group_by(PerfSample.memory_gb).order_by(PerfSample.memory_gb.nulls_first())).all()

    slow = db.scalars(select(PerfSample).where(*where).order_by(PerfSample.ms.desc()).limit(40)).all()
    slow_names = {u.id: u.full_name for u in db.scalars(select(User).where(User.id.in_({s.user_id for s in slow if s.user_id})))} if slow else {}
    return {
        "days": days,
        "overall": [{"kind": k, "samples": c, "median_s": _secs(m), "p90_s": _secs(p)} for k, c, m, p in overall],
        "pages": [{"path": p, "kind": k, "samples": c, "median_s": _secs(m), "p90_s": _secs(q), "max_s": _secs(mx)}
                  for p, k, c, m, q, mx in pages],
        "people": people,
        "by_memory": [{"memory_gb": float(g) if g is not None else None, "samples": c,
                       "median_s": _secs(m), "p90_s": _secs(p)} for g, c, m, p in by_memory],
        "slowest": [{"at": s.at, "name": slow_names.get(s.user_id, "—"), "kind": s.kind, "path": s.path,
                     "seconds": _secs(s.ms), "timed_out": s.timed_out, "requests": s.requests, "device": dev(s)} for s in slow],
        "users": [{"id": u.id, "name": u.full_name} for u in db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.full_name))],
    }
