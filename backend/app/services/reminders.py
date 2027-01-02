"""Automatic deadline reminders, checked every 15 minutes while the backend runs.

  * Due tomorrow / due today -> the assignees get one reminder per day.
  * Overdue                  -> assignees and the boss are told once
                                (tasks.overdue_notified_at). Extending the due
                                date resets this, so a new deadline is watched again.
"""
import asyncio
import logging
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Notification, Task, TaskAssignee
from app.services.activity import log_activity
from app.services.notifications import active_admin_ids, notify
from app.services.tasks import DONE_STATUSES, active_assignee_ids, today, utcnow

logger = logging.getLogger("coreteam360.reminders")
CHECK_EVERY_SECONDS = 15 * 60


def _start_of_today_utc(on: date) -> datetime:
    return datetime.combine(on, time.min, tzinfo=ZoneInfo(get_settings().timezone))


def run_due_checks(db: Session, on: date | None = None) -> dict:
    on = on or today()
    open_tasks = and_(Task.archived_at.is_(None), Task.status.not_in(DONE_STATUSES), Task.due_date.is_not(None))
    counts = {"due_soon": 0, "overdue": 0}

    # Due today / tomorrow (one reminder per person per task per day).
    since = _start_of_today_utc(on)
    soon = db.scalars(
        select(Task)
        .where(open_tasks, Task.due_date.in_((on, on + timedelta(days=1))))
        .options(selectinload(Task.assignees))
    ).all()
    for t in soon:
        when = "today" if t.due_date == on else "tomorrow"
        for uid in active_assignee_ids(t):
            already = db.scalar(
                select(
                    exists().where(
                        Notification.user_id == uid,
                        Notification.task_id == t.id,
                        Notification.type == "task.due_soon",
                        Notification.created_at >= since,
                    )
                )
            )
            if already:
                continue
            notify(db, [uid], type="task.due_soon", title=f"{t.task_code} is due {when}: {t.title}", task_id=t.id)
            counts["due_soon"] += 1

    # Became overdue.
    late = db.scalars(
        select(Task)
        .where(open_tasks, Task.due_date < on, Task.overdue_notified_at.is_(None))
        .options(selectinload(Task.assignees).selectinload(TaskAssignee.user))
    ).all()
    admins = active_admin_ids(db)
    for t in late:
        names = ", ".join(a.user.full_name for a in t.assignees if a.removed_at is None) or "nobody"
        notify(db, active_assignee_ids(t), type="task.overdue",
               title=f"{t.task_code} is overdue (was due {t.due_date:%d %b}): {t.title}", task_id=t.id)
        notify(db, admins, type="task.overdue",
               title=f"Overdue: {t.task_code} — {names}", body=t.title, task_id=t.id, for_admin=True)
        t.overdue_notified_at = utcnow()
        log_activity(db, actor_id=None, action="task.overdue", entity_type="task", entity_id=t.id,
                     task_id=t.id, details={"due_date": t.due_date.isoformat()})
        counts["overdue"] += 1

    db.commit()
    return counts


def cleanup_sessions(db: Session) -> int:
    """Delete login sessions that ended more than 30 days ago (keeps the table small)."""
    from sqlalchemy import delete, or_

    from app.models import UserSession

    cutoff = utcnow() - timedelta(days=30)
    res = db.execute(
        delete(UserSession).where(or_(UserSession.expires_at < cutoff, UserSession.revoked_at < cutoff))
    )
    db.commit()
    return res.rowcount or 0


def _run_once() -> None:
    with SessionLocal() as db:
        cleanup_sessions(db)
        from app.services import claude_link

        claude_link.cleanup(db)
        db.commit()
        result = run_due_checks(db)
        if result["due_soon"] or result["overdue"]:
            logger.info("Deadline reminders sent: %s", result)


async def reminder_loop() -> None:
    await asyncio.sleep(20)  # let the app finish starting
    while True:
        try:
            await asyncio.to_thread(_run_once)
        except Exception:
            logger.exception("Deadline reminder check failed")
        await asyncio.sleep(CHECK_EVERY_SECONDS)


# ----------------------------------------------------------------------------- sales orders: 30-minute call watch

ORDER_WATCH_SECONDS = 60


def _watch_orders_once() -> None:
    from app.services.order_design import watch_calls
    from app.services.order_reports import watch_delays

    with SessionLocal() as db:
        result = watch_calls(db)
        db.commit()
        delayed = watch_delays(db)
        db.commit()
        from app.services.lead_reports import watch as watch_leads

        lead = watch_leads(db)
        db.commit()
        from app.services.lead_adsets import watch as watch_quality

        watch_quality(db)  # v2.106
        db.commit()
        from app.services.order_parts import split_waiting_at_plate

        if split_waiting_at_plate(db):  # v2.108.1: one plate card per product
            db.commit()
        from app.services.designer_assign import route_payment_waiting
        from app.services.dm_services import sweep as sweep_dm

        if route_payment_waiting(db):  # v2.58: the advance proof is enough to start design
            db.commit()
        from app.services.order_inactive import watch as watch_inactive

        if sweep_dm(db):  # v2.54: Digital Marketing orders paid through the bank statement
            db.commit()

        if watch_inactive(db):  # v2.51
            db.commit()
        from app.services.bank_reconcile import watch as watch_bank

        if watch_bank(db):
            db.commit()
        from app.services.designer_assign import dispatch_waiting
        from app.services.order_design import _SYSTEM

        given = dispatch_waiting(db, _SYSTEM)  # v2.72: the Order Pool, one order per designer per 15 minutes
        db.commit()
        from app.services.perf import cleanup as perf_cleanup
        from app.services.wa_leads import sweep as sweep_wa
        from app.services.wa_marking import send_queued as send_meta

        for name, job in (("WhatsApp leads sweep", lambda: sweep_wa(db)),  # v2.117: requests / attachments still to do
                          ("Meta sending", send_meta),  # v2.118: Doctor / Printer calls to Meta (waits without keys)
                          ("Speed report cleanup", lambda: (perf_cleanup(db), db.commit()))):  # v2.119: > 60 days
            try:
                job()
            except Exception:  # noqa: BLE001
                db.rollback()
                logger.exception("%s failed", name)
        from app.services.desktop_alerts import watch_app_off

        if watch_app_off(db):  # v2.103: a present designer's Windows app is off
            db.commit()
        if given:
            logger.info("Order Pool: %s order(s) given to designers", given)
        from app.services.task_series import run_due as run_series

        made = run_series(db)  # v2.68: recurring tasks, each day from 07:00
        db.commit()
        if made:
            logger.info("Recurring tasks created: %s", made)
        if lead["reminded"] or lead["missed"]:
            logger.info("Lead report watch: %s", lead)
        if delayed:
            logger.info("Order stage delay alerts: %s", delayed)
        if result["reminded"] or result["missed"]:
            logger.info("Order call watch: %s", result)


async def order_watch_loop() -> None:
    """Checks every minute so the 10-minutes-left reminder and the missed-call alert are on time."""
    await asyncio.sleep(25)
    while True:
        try:
            await asyncio.to_thread(_watch_orders_once)
        except Exception:
            logger.exception("Order call watch failed")
        await asyncio.sleep(ORDER_WATCH_SECONDS)
