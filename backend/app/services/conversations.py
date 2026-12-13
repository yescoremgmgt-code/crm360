"""Task-specific conversations.

  * Each task has its own thread; messages never mix between tasks.
  * Messages are never hard-deleted. Edits and deletions keep the previous text in
    task_comment_revisions (append-only, enforced by the database).
  * Authors may edit their own messages for 24 hours. Authors may delete their own
    messages; the admin may delete any message. A deleted message shows as
    "message deleted" but its text stays in the audit trail.
"""
from datetime import timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.models import (
    DriveFile,
    Task,
    TaskAssignee,
    TaskAttachment,
    TaskDriveShare,
    TaskComment,
    TaskCommentRead,
    TaskCommentRevision,
    User,
)
from app.models.enums import AttachmentCategory, CommentRevisionAction, UserRole
from app.schemas.conversations import (
    ConversationSummary,
    DriveShareOut,
    MessageOut,
    ParentRef,
    ReadState,
    RecentMessage,
    RevisionOut,
    SearchHit,
)
from app.services import attachments as att_svc
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError
from app.services.notifications import active_admin_ids, notify
from app.services.tasks import active_assignee_ids, assigned_to, user_brief, utcnow

EDIT_WINDOW = timedelta(hours=24)
PAGE = 50


def snippet(text: str | None, n: int = 140) -> str | None:
    if text is None:
        return None
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def audience(db: Session, task: Task) -> set[int]:
    """Everyone allowed to read this task's conversation."""
    people = set(active_admin_ids(db)) | set(active_assignee_ids(task))
    if task.assigner_id:
        people.add(task.assigner_id)  # the employee who assigned it follows the conversation
    return people


def _options():
    return (
        selectinload(TaskComment.author),
        selectinload(TaskComment.parent).selectinload(TaskComment.author),
        selectinload(TaskComment.attachments).selectinload(TaskAttachment.uploaded_by),
        selectinload(TaskComment.drive_shares).selectinload(TaskDriveShare.file),  # v2.21
    )


def share_out(sh: "TaskDriveShare", shared_by: str | None = None) -> DriveShareOut:
    from app.services.drive import INLINE

    ok = sh.file is not None and sh.file.deleted_at is None
    return DriveShareOut(id=sh.id, name=sh.name, content_type=sh.content_type, size_bytes=sh.size_bytes,
                         available=ok, playable=ok and sh.content_type in INLINE, shared_by=shared_by)


def to_out(c: TaskComment) -> MessageOut:
    parent = None
    if c.parent is not None:
        parent = ParentRef(
            id=c.parent.id,
            author_name=c.parent.author.full_name,
            snippet=None if c.parent.deleted_at else snippet(c.parent.body, 100),
        )
    deleted = c.deleted_at is not None
    return MessageOut(
        id=c.id,
        task_id=c.task_id,
        author=user_brief(c.author),
        parent=parent,
        body=None if deleted else c.body,
        created_at=c.created_at,
        edited_at=c.edited_at,
        deleted_at=c.deleted_at,
        attachments=[] if deleted else [att_svc.to_out(a) for a in c.attachments],
        drive_files=[] if deleted else [share_out(sh) for sh in c.drive_shares],
    )


def load_message(db: Session, comment_id: int) -> TaskComment:
    c = db.scalar(select(TaskComment).where(TaskComment.id == comment_id).options(*_options()))
    if c is None:
        raise NotFoundError("Message not found.")
    return c


def thread(db: Session, task: Task, *, before_id: int | None, after_id: int | None, limit: int = PAGE):
    q = select(TaskComment).where(TaskComment.task_id == task.id).options(*_options())
    if after_id is not None:
        rows = list(db.scalars(q.where(TaskComment.id > after_id).order_by(TaskComment.id).limit(500)))
        return rows, False
    if before_id is not None:
        q = q.where(TaskComment.id < before_id)
    rows = list(db.scalars(q.order_by(TaskComment.id.desc()).limit(limit + 1)))
    has_more = len(rows) > limit
    return list(reversed(rows[:limit])), has_more


def read_states(db: Session, task: Task) -> list[ReadState]:
    allowed = audience(db, task)
    rows = db.execute(
        select(TaskCommentRead, User)
        .join(User, User.id == TaskCommentRead.user_id)
        .where(TaskCommentRead.task_id == task.id)
    ).all()
    return [
        ReadState(user=user_brief(u), last_read_comment_id=r.last_read_comment_id, read_at=r.read_at)
        for r, u in rows
        if u.id in allowed
    ]


def _check_can_post(task: Task) -> None:
    if task.archived_at is not None:
        raise ServiceError("This task is archived; its conversation is read-only.")


def post_message(
    db: Session, user: User, task: Task, body: str, parent_id: int | None, attachment_ids: list[int],
    *, ip: str | None, drive_file_ids: list[int] | None = None,
) -> TaskComment:
    _check_can_post(task)
    if parent_id is not None:
        parent = db.get(TaskComment, parent_id)
        if parent is None or parent.task_id != task.id:
            raise ServiceError("You can only reply to a message in the same task.", field="parent_id")

    files: list[TaskAttachment] = []
    if attachment_ids:
        files = list(db.scalars(select(TaskAttachment).where(TaskAttachment.id.in_(attachment_ids))))
        if len(files) != len(set(attachment_ids)) or any(
            f.task_id != task.id
            or f.uploaded_by_id != user.id
            or f.comment_id is not None
            or f.deleted_at is not None
            or f.category != AttachmentCategory.MESSAGE.value
            for f in files
        ):
            raise ServiceError("One of the attached files is not valid for this message.", field="attachment_ids")

    # v2.21: My Drive files shared in this message — only your own files that aren't in the trash
    drive_files: list[DriveFile] = []
    if drive_file_ids:
        from app.services.drive import can_use as drive_on

        if not drive_on(user):
            raise ServiceError("My Drive isn't switched on for you.", field="drive_file_ids")
        ids = list(dict.fromkeys(int(i) for i in drive_file_ids))
        drive_files = list(db.scalars(select(DriveFile).where(DriveFile.id.in_(ids))))
        if len(drive_files) != len(ids) or any(f.owner_id != user.id or f.deleted_at is not None for f in drive_files):
            raise ServiceError("You can only share your own Drive files that aren't in the trash.", field="drive_file_ids")

    c = TaskComment(task_id=task.id, author_id=user.id, parent_id=parent_id, body=body)
    db.add(c)
    db.flush()
    for f in files:
        f.comment_id = c.id
    for f in drive_files:
        db.add(TaskDriveShare(comment_id=c.id, task_id=task.id, drive_file_id=f.id, shared_by_id=user.id,
                              name=f.name, content_type=f.content_type, size_bytes=f.size_bytes))
    task.updated_at = utcnow()

    log_activity(
        db, actor_id=user.id, action="message.sent", entity_type="message", entity_id=c.id,
        task_id=task.id, details={"length": len(body), "files": len(files), "reply_to": parent_id,
                                  "drive_files": [f.id for f in drive_files]},
        ip_address=ip,
    )
    _mark_read(db, user.id, task.id, c.id)

    is_admin = user.role == UserRole.ADMIN.value
    preview = snippet(body, 120)
    if is_admin:
        notify(db, active_assignee_ids(task) + ([task.assigner_id] if task.assigner_id else []), type="message.new",
               title=f"{user.full_name} on {task.task_code}: {preview}", task_id=task.id, actor_id=user.id)
    else:
        notify(db, active_admin_ids(db), type="message.new",
               title=f"{user.full_name} on {task.task_code}: {preview}", task_id=task.id,
               actor_id=user.id, for_admin=True)
        others = [uid for uid in set(active_assignee_ids(task)) | ({task.assigner_id} - {None}) if uid != user.id]
        notify(db, others, type="message.new",
               title=f"{user.full_name} on {task.task_code}: {preview}", task_id=task.id, actor_id=user.id)
    return c


def edit_message(db: Session, user: User, task: Task, c: TaskComment, body: str, *, ip: str | None) -> TaskComment:
    _check_can_post(task)
    if c.author_id != user.id:
        raise ForbiddenError("You can only edit your own messages.")
    if c.deleted_at is not None:
        raise ServiceError("A deleted message cannot be edited.")
    if utcnow() - c.created_at > EDIT_WINDOW:
        raise ForbiddenError("Messages can only be edited within 24 hours of sending.")
    if body == c.body:
        return c
    db.add(TaskCommentRevision(
        comment_id=c.id, action=CommentRevisionAction.EDIT.value, previous_body=c.body, changed_by_id=user.id,
    ))
    c.body = body
    c.edited_at = utcnow()
    log_activity(
        db, actor_id=user.id, action="message.edited", entity_type="message", entity_id=c.id,
        task_id=task.id, ip_address=ip,
    )
    return c


def delete_message(db: Session, user: User, task: Task, c: TaskComment, *, ip: str | None) -> TaskComment:
    admin = user.role == UserRole.ADMIN.value
    if not admin and c.author_id != user.id:
        raise ForbiddenError("You can only delete your own messages.")
    if c.deleted_at is not None:
        return c
    db.add(TaskCommentRevision(
        comment_id=c.id, action=CommentRevisionAction.DELETE.value, previous_body=c.body, changed_by_id=user.id,
    ))
    c.deleted_at = utcnow()
    c.deleted_by_id = user.id
    log_activity(
        db, actor_id=user.id, action="message.deleted", entity_type="message", entity_id=c.id,
        task_id=task.id, details={"author_id": c.author_id}, ip_address=ip,
    )
    return c


def revisions(db: Session, c: TaskComment) -> list[RevisionOut]:
    rows = db.scalars(
        select(TaskCommentRevision)
        .where(TaskCommentRevision.comment_id == c.id)
        .options(selectinload(TaskCommentRevision.changed_by))
        .order_by(TaskCommentRevision.changed_at)
    ).all()
    return [
        RevisionOut(action=r.action, previous_body=r.previous_body, changed_by=user_brief(r.changed_by), changed_at=r.changed_at)
        for r in rows
    ]


def _mark_read(db: Session, user_id: int, task_id: int, comment_id: int) -> bool:
    row = db.get(TaskCommentRead, (task_id, user_id))
    if row is None:
        db.add(TaskCommentRead(task_id=task_id, user_id=user_id, last_read_comment_id=comment_id, read_at=utcnow()))
        return True
    if row.last_read_comment_id is None or comment_id > row.last_read_comment_id:
        row.last_read_comment_id = comment_id
        row.read_at = utcnow()
        return True
    return False


def mark_read(db: Session, user: User, task: Task, comment_id: int) -> bool:
    latest = db.scalar(select(func.max(TaskComment.id)).where(TaskComment.task_id == task.id))
    if latest is None:
        return False
    return _mark_read(db, user.id, task.id, min(comment_id, latest))


def search(db: Session, task: Task, q: str) -> list[SearchHit]:
    q = q.strip()
    if len(q) < 2:
        return []
    like = f"%{q}%"
    rows = db.scalars(
        select(TaskComment)
        .where(
            TaskComment.task_id == task.id,
            TaskComment.deleted_at.is_(None),
            or_(TaskComment.body.ilike(like), TaskComment.search_vector.op("@@")(func.plainto_tsquery("simple", q))),
        )
        .options(selectinload(TaskComment.author))
        .order_by(TaskComment.id.desc())
        .limit(50)
    ).all()
    return [SearchHit(id=c.id, author=user_brief(c.author), snippet=snippet(c.body, 200) or "", created_at=c.created_at) for c in rows]


# ----------------------------------------------------------------------------- lists & KPIs


def _latest_per_task():
    """Subquery: newest non-deleted message id per task."""
    return (
        select(TaskComment.task_id, func.max(TaskComment.id).label("last_id"), func.count(TaskComment.id).label("n"))
        .where(TaskComment.deleted_at.is_(None))
        .group_by(TaskComment.task_id)
        .subquery()
    )


def conversations(db: Session, user: User, *, assignee_id: int | None = None, awaiting_only: bool = False) -> list[ConversationSummary]:
    latest = _latest_per_task()
    last = aliased(TaskComment)
    author = aliased(User)
    conds = [Task.archived_at.is_(None)]
    is_admin = user.role == UserRole.ADMIN.value
    if not is_admin:
        conds.append(or_(assigned_to(user.id), Task.assigner_id == user.id))
    elif assignee_id:
        conds.append(assigned_to(assignee_id))
    if awaiting_only:
        conds.append(author.role == UserRole.EMPLOYEE.value)

    rows = db.execute(
        select(Task, last, author, latest.c.n)
        .join(latest, latest.c.task_id == Task.id)
        .join(last, last.id == latest.c.last_id)
        .join(author, author.id == last.author_id)
        .where(*conds)
        .options(selectinload(Task.assignees).selectinload(TaskAssignee.user))
        .order_by(last.id.desc())
        .limit(200)
    ).all()
    if not rows:
        return []
    task_ids = [t.id for t, *_ in rows]
    unread_rows = db.execute(
        select(TaskComment.task_id, func.count(TaskComment.id))
        .outerjoin(
            TaskCommentRead,
            and_(TaskCommentRead.task_id == TaskComment.task_id, TaskCommentRead.user_id == user.id),
        )
        .where(
            TaskComment.task_id.in_(task_ids),
            TaskComment.deleted_at.is_(None),
            TaskComment.author_id != user.id,
            TaskComment.id > func.coalesce(TaskCommentRead.last_read_comment_id, 0),
        )
        .group_by(TaskComment.task_id)
    ).all()
    unread = dict(unread_rows)
    return [
        ConversationSummary(
            task_id=t.id,
            task_code=t.task_code,
            title=t.title,
            status=t.status,
            last_message_id=m.id,
            last_message_at=m.created_at,
            last_author=user_brief(a),
            last_snippet=snippet(m.body, 120),
            message_count=n,
            unread=unread.get(t.id, 0),
            awaiting_admin_reply=a.role == UserRole.EMPLOYEE.value,
            assignees=[x.user.full_name for x in t.assignees if x.removed_at is None],
        )
        for t, m, a, n in rows
    ]


def awaiting_admin_reply_count(db: Session) -> int:
    """Open tasks whose latest message was written by an employee (no reply from the boss since)."""
    latest = _latest_per_task()
    last = aliased(TaskComment)
    author = aliased(User)
    return db.scalar(
        select(func.count(Task.id))
        .join(latest, latest.c.task_id == Task.id)
        .join(last, last.id == latest.c.last_id)
        .join(author, author.id == last.author_id)
        .where(
            Task.archived_at.is_(None),
            Task.status.not_in(("completed", "cancelled")),
            author.role == UserRole.EMPLOYEE.value,
        )
    ) or 0


def recent_messages_for(db: Session, user: User, limit: int = 6) -> list[RecentMessage]:
    rows = db.execute(
        select(TaskComment, Task)
        .join(Task, Task.id == TaskComment.task_id)
        .where(
            assigned_to(user.id),
            Task.archived_at.is_(None),
            TaskComment.deleted_at.is_(None),
            TaskComment.author_id != user.id,
        )
        .options(selectinload(TaskComment.author))
        .order_by(TaskComment.id.desc())
        .limit(limit)
    ).all()
    return [
        RecentMessage(
            id=c.id, task_id=t.id, task_code=t.task_code, title=t.title,
            author=user_brief(c.author), snippet=snippet(c.body, 120), created_at=c.created_at,
        )
        for c, t in rows
    ]
