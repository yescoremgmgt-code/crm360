"""v2.32: the Boss's switch to pause order warnings (agreed with the Boss, 30 Nov 2026).

While paused: no stage delay alerts at any stage, no "delayed" or "delivery overdue" marks on the pipeline, and no
overdue colours on the Vendors Board — for old and new orders. Dates and stage times are still recorded.
On Resume the clocks restart from that moment: a stage counts as delayed only for time after the resume, and a due
date counts as overdue only if it passes after the resume. Paused time is left out of on-time, turnaround and
stage-time figures in the order reports.

After resume, a vendor job whose "sent to vendor" date was entered more than 3 days in the past is treated as an old
job and never warns (order_processes.sent_backdated / sales_orders.plate_sent_backdated).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AppSetting, User
from app.services.activity import log_activity
from app.services.errors import ForbiddenError

KEY = "order_warnings"
BACKDATED_DAYS = 3


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().timezone)


@dataclass
class Gate:
    paused: bool = False
    paused_at: datetime | None = None
    paused_by: str | None = None
    since: datetime | None = None  # last resume: clocks count from here
    periods: list[tuple[datetime, datetime | None]] = field(default_factory=list)  # every pause (end None = still paused)

    @property
    def since_date(self) -> date | None:
        return self.since.astimezone(_tz()).date() if self.since else None

    def stage_start(self, entered: datetime) -> datetime:
        """When a stage clock starts: the later of entering the stage and the last resume."""
        return max(entered, self.since) if self.since else entered

    def due_counts(self, due: date | None, today: date) -> bool:
        """Is this due date overdue, as far as warnings go?"""
        if self.paused or due is None or due >= today:
            return False
        return self.since_date is None or due >= self.since_date

    def paused_hours(self, start: datetime, end: datetime) -> float:
        """Hours of [start, end) that fall inside a pause (left out of performance figures)."""
        total = 0.0
        for a, b in self.periods:
            b = b or utcnow()
            lo, hi = max(a, start), min(b, end)
            if hi > lo:
                total += (hi - lo).total_seconds() / 3600
        return total

    def paused_days(self, start: date, end: date) -> int:
        tz = _tz()
        days = set()
        for a, b in self.periods:
            d0, d1 = a.astimezone(tz).date(), (b or utcnow()).astimezone(tz).date()
            d = max(d0, start)
            while d <= min(d1, end):
                days.add(d)
                d = date.fromordinal(d.toordinal() + 1)
        return len(days)


def _parse(v: str | None) -> datetime | None:
    return datetime.fromisoformat(v) if v else None


def gate(db: Session) -> Gate:
    row = db.get(AppSetting, KEY)
    v = (row.value or {}) if row else {}
    periods = [(_parse(a), _parse(b)) for a, b in v.get("periods", []) if a]
    return Gate(paused=bool(v.get("paused")), paused_at=_parse(v.get("paused_at")), paused_by=v.get("paused_by"),
                since=_parse(v.get("since")), periods=periods)


def state(db: Session) -> dict:
    g = gate(db)
    return {"paused": g.paused, "paused_at": g.paused_at, "paused_by": g.paused_by, "resumed_at": g.since}


def _save(db: Session, g: Gate) -> None:
    row = db.get(AppSetting, KEY)
    if row is None:
        row = AppSetting(key=KEY, value={})
        db.add(row)
    row.value = {"paused": g.paused, "paused_at": g.paused_at.isoformat() if g.paused_at else None,
                 "paused_by": g.paused_by, "since": g.since.isoformat() if g.since else None,
                 "periods": [[a.isoformat(), b.isoformat() if b else None] for a, b in g.periods][-200:]}


def set_paused(db: Session, admin: User, paused: bool, *, ip: str | None) -> dict:
    if admin.role != "admin":
        raise ForbiddenError("Only the Boss can pause or resume order warnings.")
    g = gate(db)
    if paused == g.paused:
        return state(db)
    now = utcnow()
    if paused:
        g.paused, g.paused_at, g.paused_by = True, now, admin.full_name
        g.periods.append((now, None))
    else:
        g.paused, g.since = False, now
        if g.periods and g.periods[-1][1] is None:
            g.periods[-1] = (g.periods[-1][0], now)
    _save(db, g)
    log_activity(db, actor_id=admin.id, action="orders.warnings_paused" if paused else "orders.warnings_resumed",
                 entity_type="settings", entity_id=None, details={}, ip_address=ip)
    db.flush()
    return state(db)


def is_backdated(sent_on: date | None, entered_on: date) -> bool:
    return bool(sent_on and (entered_on - sent_on).days > BACKDATED_DAYS)
