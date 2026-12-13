"""Create in-app notification records and push "you have a new notification"
to the recipients' browsers once the database transaction has committed."""
from collections.abc import Iterable

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.models import Notification, User
from app.models.enums import UserRole


def active_admin_ids(db: Session) -> list[int]:
    return list(
        db.scalars(
            select(User.id).where(
                User.role == UserRole.ADMIN.value,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )
    )


def task_link(task_id: int, *, for_admin: bool) -> str:
    return f"/admin/tasks/{task_id}" if for_admin else f"/employee/tasks/{task_id}"


def notify(
    db: Session,
    user_ids: Iterable[int],
    *,
    type: str,
    title: str,
    body: str | None = None,
    task_id: int | None = None,
    actor_id: int | None = None,
    for_admin: bool = False,
    link: str | None = None,
    tag: str | None = None,
    urgent: bool = False,  # v2.30
    push: bool = True,  # v2.30: False = bell only, no phone notification
) -> None:
    recipients = {uid for uid in user_ids if uid != actor_id}  # never notify people about their own actions
    if recipients:
        db.info.setdefault(_PENDING_KEY, set()).update(recipients)
    if link is None and task_id:
        link = task_link(task_id, for_admin=for_admin)
    if recipients and push:
        # Phone push: same words as the bell; one notification per task per kind replaces the previous one.
        from app.services.push import payload_for

        payload = payload_for(
            title=title,
            body=body,
            link=link,
            type=type,
            tag=tag or (f"{type}:{task_id}" if task_id else None),
            urgent=urgent,
        )
        db.info.setdefault(_PUSH_KEY, []).extend((uid, payload) for uid in recipients)
    for uid in recipients:
        db.add(
            Notification(
                user_id=uid,
                type=type,
                title=title[:200],
                body=body,
                task_id=task_id,
                actor_id=actor_id,
                link=link,
            )
        )


# ----------------------------------------------------------------------------- live push after commit

_PENDING_KEY = "ct360_notify_users"
_PUSH_KEY = "ct360_push_messages"


@event.listens_for(Session, "after_commit")
def _push_after_commit(session: Session) -> None:
    users = session.info.pop(_PENDING_KEY, None)
    if users:
        from app.websocket.hub import hub  # local import: avoid a cycle at start-up

        hub.publish({"type": "notification"}, users)
    pushes = session.info.pop(_PUSH_KEY, None)
    if pushes:
        from app.services.push import dispatch

        dispatch(pushes)


@event.listens_for(Session, "after_rollback")
def _clear_after_rollback(session: Session) -> None:
    session.info.pop(_PENDING_KEY, None)
    session.info.pop(_PUSH_KEY, None)
