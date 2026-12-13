"""v2.30: group chats made by the Boss (agreed with the Boss, 29 Nov 2026).

- Only the Boss creates, edits and closes groups, and adds / removes members. Nobody can leave by themselves.
- Only members (and the Boss) can see a group and its messages.
- The Boss sets each group's priority; it applies to EVERY member:
    high   — phone notification for each message, stays on screen, stronger vibration; group pinned on top
    normal — phone notification for each message
    low    — no phone notification and no bell; only the unread count in Groups
    muted  — nothing, except when someone @mentions you
- confidential: phone and bell notifications never show the message text; every file download is recorded.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import ChatGroup, ChatGroupFile, ChatGroupMember, ChatGroupMessage, DriveFile, User
from app.models.enums import UserRole
from app.services.activity import log_activity
from app.services.errors import ForbiddenError, NotFoundError, ServiceError

PRIORITIES = {"high": "High", "normal": "Normal", "low": "Low", "muted": "Muted"}
COLORS = ("navy", "red", "amber", "green", "teal", "purple", "pink", "slate")
MAX_BODY = 4000
INLINE = {"image/png", "image/jpeg", "image/webp", "image/gif", "application/pdf", "video/mp4", "audio/mpeg"}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_boss(user: User) -> bool:
    return user.role == UserRole.ADMIN.value


def files_dir(group_id: int) -> Path:
    return Path(get_settings().storage_dir) / "groups" / str(int(group_id))


def _require_boss(user: User) -> None:
    if not is_boss(user):
        raise ForbiddenError("Only the Boss can manage groups.")


def _group(db: Session, group_id: int) -> ChatGroup:
    g = db.get(ChatGroup, group_id)
    if g is None:
        raise NotFoundError("Group not found.")
    return g


def _active_members(db: Session, group_id: int) -> list[ChatGroupMember]:
    return list(db.scalars(select(ChatGroupMember).options(selectinload(ChatGroupMember.user))
                           .where(ChatGroupMember.group_id == group_id, ChatGroupMember.removed_at.is_(None))))


def _membership(db: Session, user: User, g: ChatGroup) -> ChatGroupMember | None:
    m = db.get(ChatGroupMember, (g.id, user.id))
    return m if m is not None and m.removed_at is None else None


def _require_access(db: Session, user: User, group_id: int) -> tuple[ChatGroup, ChatGroupMember | None]:
    """Members and the Boss. Anyone else gets 'not found' (they shouldn't learn the group exists)."""
    g = _group(db, group_id)
    m = _membership(db, user, g)
    if m is None and not is_boss(user):
        raise NotFoundError("Group not found.")
    return g, m


# ----------------------------------------------------------------------------- groups (the Boss)

def _clean(values: dict) -> dict:
    name = " ".join(str(values.get("name") or "").split())[:80]
    if len(name) < 2:
        raise ServiceError("Give the group a name.", field="name")
    pr = values.get("priority") or "normal"
    if pr not in PRIORITIES:
        raise ServiceError("Choose a priority.", field="priority")
    color = values.get("color") if values.get("color") in COLORS else "navy"
    desc = (values.get("description") or "").strip()[:300] or None
    return {"name": name, "priority": pr, "color": color, "description": desc,
            "confidential": bool(values.get("confidential"))}


def _set_members(db: Session, boss: User, g: ChatGroup, user_ids: list[int]) -> tuple[list[str], list[str], list[int]]:
    want = {int(i) for i in user_ids} | {boss.id}
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_(want), User.is_active.is_(True)))}
    if len(people) != len(want):
        raise ServiceError("Choose active team members.", field="member_ids")
    rows = {m.user_id: m for m in db.scalars(select(ChatGroupMember).where(ChatGroupMember.group_id == g.id))}
    added, removed, added_ids = [], [], []
    for uid in want:
        m = rows.get(uid)
        if m is None:
            db.add(ChatGroupMember(group_id=g.id, user_id=uid, added_by_id=boss.id))
            added.append(people[uid].full_name)
            added_ids.append(uid)
        elif m.removed_at is not None:
            m.removed_at, m.added_by_id, m.added_at = None, boss.id, utcnow()
            added.append(people[uid].full_name)
            added_ids.append(uid)
    for uid, m in rows.items():
        if uid not in want and m.removed_at is None:
            m.removed_at = utcnow()
            removed.append(m.user.full_name if m.user else str(uid))
    return added, removed, added_ids


def create_group(db: Session, user: User, values: dict, member_ids: list[int], *, ip: str | None) -> ChatGroup:
    _require_boss(user)
    g = ChatGroup(created_by_id=user.id, **_clean(values))
    db.add(g)
    db.flush()
    added, _, _ids = _set_members(db, user, g, member_ids)
    _system(db, g, user, f"{user.full_name} created the group")
    log_activity(db, actor_id=user.id, action="group.created", entity_type="chat_group", entity_id=g.id,
                 details={"name": g.name, "members": added, "priority": g.priority}, ip_address=ip)
    db.flush()
    _notify(db, g, [m.user_id for m in _active_members(db, g.id) if m.user_id != user.id],
            f"You were added to the group {g.name}", user, force=True)
    return g


def update_group(db: Session, user: User, group_id: int, values: dict, member_ids: list[int] | None, *,
                 ip: str | None) -> ChatGroup:
    _require_boss(user)
    g = _group(db, group_id)
    if g.closed_at is not None:
        raise ServiceError("This group is closed.")
    before = {"name": g.name, "priority": g.priority, "confidential": g.confidential}
    for k, v in _clean({**{"name": g.name, "priority": g.priority, "color": g.color, "description": g.description,
                           "confidential": g.confidential}, **values}).items():
        setattr(g, k, v)
    added: list[str] = []
    removed: list[str] = []
    added_ids: list[int] = []
    if member_ids is not None:
        added, removed, added_ids = _set_members(db, user, g, member_ids)
    db.flush()
    notes = []
    if before["name"] != g.name:
        notes.append(f"renamed the group to {g.name}")
    if before["priority"] != g.priority:
        notes.append(f"set the priority to {PRIORITIES[g.priority]}")
    if before["confidential"] != g.confidential:
        notes.append("made the group confidential" if g.confidential else "turned confidential off")
    if added:
        notes.append(f"added {', '.join(added)}")
    if removed:
        notes.append(f"removed {', '.join(removed)}")
    if notes:
        _system(db, g, user, f"{user.full_name} " + "; ".join(notes))
    log_activity(db, actor_id=user.id, action="group.updated", entity_type="chat_group", entity_id=g.id,
                 details={"changes": notes}, ip_address=ip)
    if added_ids:
        _notify(db, g, added_ids, f"You were added to the group {g.name}", user, force=True)
    db.flush()
    return g


def close_group(db: Session, user: User, group_id: int, *, ip: str | None) -> ChatGroup:
    _require_boss(user)
    g = _group(db, group_id)
    if g.closed_at is None:
        g.closed_at = utcnow()
        _system(db, g, user, f"{user.full_name} closed the group")
        log_activity(db, actor_id=user.id, action="group.closed", entity_type="chat_group", entity_id=g.id,
                     details={"name": g.name}, ip_address=ip)
    db.flush()
    return g


# ----------------------------------------------------------------------------- reading

def group_out(db: Session, g: ChatGroup, m: ChatGroupMember | None, user: User) -> dict:
    last = db.scalars(select(ChatGroupMessage).where(ChatGroupMessage.group_id == g.id)
                      .order_by(ChatGroupMessage.id.desc()).limit(1)).first()
    read_to = m.last_read_id if m else 0
    unread = db.scalar(select(func.count(ChatGroupMessage.id)).where(
        ChatGroupMessage.group_id == g.id, ChatGroupMessage.id > read_to, ChatGroupMessage.author_id != user.id,
        ChatGroupMessage.deleted_at.is_(None))) or 0 if m else 0
    members = _active_members(db, g.id)
    preview = None
    if last is not None:
        who = last.author.full_name.split(" ")[0] if last.author else ""
        preview = "Message deleted" if last.deleted_at else (f"{who}: " if who else "") + last.body[:80]
    return {"id": g.id, "name": g.name, "description": g.description, "color": g.color, "priority": g.priority,
            "priority_label": PRIORITIES[g.priority], "confidential": g.confidential,
            "closed": g.closed_at is not None, "member": m is not None, "unread": unread,
            "members": [{"id": x.user_id, "name": x.user.full_name if x.user else "?"} for x in members],
            "last_message": preview, "last_at": last.created_at.isoformat() if last else g.created_at.isoformat(),
            "can_manage": is_boss(user)}


def list_groups(db: Session, user: User) -> list[dict]:
    if is_boss(user):
        groups = db.scalars(select(ChatGroup)).all()
    else:
        ids = select(ChatGroupMember.group_id).where(ChatGroupMember.user_id == user.id,
                                                     ChatGroupMember.removed_at.is_(None))
        groups = db.scalars(select(ChatGroup).where(ChatGroup.id.in_(ids))).all()
    out = [group_out(db, g, _membership(db, user, g), user) for g in groups]
    # open groups first, high priority pinned on top, then most recent activity
    out.sort(key=lambda x: (x["closed"], 0 if x["priority"] == "high" else 1, -datetime.fromisoformat(x["last_at"]).timestamp()))
    return out


def unread_total(db: Session, user: User) -> int:
    rows = db.execute(select(ChatGroupMember.group_id, ChatGroupMember.last_read_id).where(
        ChatGroupMember.user_id == user.id, ChatGroupMember.removed_at.is_(None))).all()
    n = 0
    for gid, last in rows:
        n += db.scalar(select(func.count(ChatGroupMessage.id)).where(
            ChatGroupMessage.group_id == gid, ChatGroupMessage.id > last, ChatGroupMessage.author_id != user.id,
            ChatGroupMessage.deleted_at.is_(None))) or 0
    return n


def message_out(msg: ChatGroupMessage, group_id: int) -> dict:
    deleted = msg.deleted_at is not None
    return {"id": msg.id, "group_id": group_id, "parent_id": msg.parent_id,
            "author": {"id": msg.author.id, "full_name": msg.author.full_name} if msg.author else None,
            "system": msg.author_id is None,
            "body": "" if deleted else msg.body, "created_at": msg.created_at.isoformat(),
            "edited_at": msg.edited_at.isoformat() if msg.edited_at else None,
            "deleted": deleted,
            "files": [] if deleted else [
                {"id": f.id, "name": f.original_filename, "content_type": f.content_type, "size_bytes": f.size_bytes,
                 "inline": f.content_type in INLINE, "from_drive": f.drive_file_id is not None,
                 "url": f"/api/groups/{group_id}/files/{f.id}"} for f in msg.files]}


def thread(db: Session, user: User, group_id: int, *, before_id: int | None = None, after_id: int | None = None,
           q: str | None = None, limit: int = 60) -> dict:
    g, m = _require_access(db, user, group_id)
    stmt = (select(ChatGroupMessage).options(selectinload(ChatGroupMessage.author), selectinload(ChatGroupMessage.files))
            .where(ChatGroupMessage.group_id == g.id))
    if before_id:
        stmt = stmt.where(ChatGroupMessage.id < before_id)
    if after_id:
        stmt = stmt.where(ChatGroupMessage.id > after_id)
    if q and q.strip():
        stmt = stmt.where(func.lower(ChatGroupMessage.body).like(f"%{q.strip().lower()[:100]}%"),
                          ChatGroupMessage.deleted_at.is_(None))
    rows = list(db.scalars(stmt.order_by(ChatGroupMessage.id.desc()).limit(max(1, min(limit, 200)))))
    rows.reverse()
    members = _active_members(db, g.id)
    return {"group": group_out(db, g, m, user), "messages": [message_out(x, g.id) for x in rows],
            "reads": [{"user_id": x.user_id, "name": x.user.full_name if x.user else "?", "last_read_id": x.last_read_id}
                      for x in members],
            "has_more": len(rows) >= limit and not after_id}


def mark_read(db: Session, user: User, group_id: int, last_id: int) -> int | None:
    g, m = _require_access(db, user, group_id)
    if m is None or last_id <= m.last_read_id:
        return None
    top = db.scalar(select(func.max(ChatGroupMessage.id)).where(ChatGroupMessage.group_id == g.id)) or 0
    m.last_read_id, m.last_read_at = min(last_id, top), utcnow()
    db.flush()
    return m.last_read_id


# ----------------------------------------------------------------------------- writing

def _system(db: Session, g: ChatGroup, actor: User, text: str) -> None:
    db.add(ChatGroupMessage(group_id=g.id, author_id=None, body=text[:MAX_BODY]))


def _mentioned(body: str, members: list[ChatGroupMember]) -> set[int]:
    low = body.lower()
    out = set()
    for x in members:
        if not x.user:
            continue
        names = {x.user.full_name.lower(), x.user.full_name.split(" ")[0].lower(), (x.user.username or "").lower()}
        if any(n and re.search(rf"@{re.escape(n)}\b", low) for n in names):
            out.add(x.user_id)
    return out


def _notify(db: Session, g: ChatGroup, user_ids: list[int], text: str, actor: User, *, force: bool = False,
            mentioned: set[int] | None = None) -> None:
    from app.services.notifications import notify

    if not user_ids:
        return
    link_admin, link_staff = f"/admin/groups/{g.id}", f"/employee/groups/{g.id}"
    title = f"{'🔴 ' if g.priority == 'high' else ''}{g.name}"
    body = f"New message in {g.name}" if g.confidential and not force else text[:200]
    mentioned = mentioned or set()
    boss_ids = set(db.scalars(select(User.id).where(User.role == UserRole.ADMIN.value)))
    for uid in set(user_ids) - {actor.id}:
        level = g.priority
        if not force and level == "muted" and uid not in mentioned:
            continue
        if not force and level == "low" and uid not in mentioned:
            continue  # unread count only
        notify(db, [uid], type="group.message", title=title, body=body, actor_id=actor.id,
               link=link_admin if uid in boss_ids else link_staff, tag=f"group:{g.id}",
               urgent=(level == "high" or uid in mentioned) and not force)


async def post(db: Session, user: User, group_id: int, body: str, *, parent_id: int | None = None, uploads=None,
               drive_file_ids: list[int] | None = None, ip: str | None = None) -> ChatGroupMessage:
    from app.services.attachments import store_validated_upload

    g, m = _require_access(db, user, group_id)
    if m is None:
        raise ForbiddenError("Only members can write in this group.")
    if g.closed_at is not None:
        raise ServiceError("This group is closed.")
    body = (body or "").strip()[:MAX_BODY]
    uploads = [u for u in (uploads or []) if getattr(u, "filename", None)]
    drive = []
    if drive_file_ids:
        from app.services.drive import can_use as drive_on

        if not drive_on(user):
            raise ServiceError("My Drive isn't switched on for you.")
        ids = list(dict.fromkeys(int(i) for i in drive_file_ids))[:10]
        drive = list(db.scalars(select(DriveFile).where(DriveFile.id.in_(ids))))
        if len(drive) != len(ids) or any(f.owner_id != user.id or f.deleted_at is not None for f in drive):
            raise ServiceError("You can only share your own Drive files that aren't in the trash.")
    if not body and not uploads and not drive:
        raise ServiceError("Write a message or attach a file.")
    if len(uploads) > 10:
        raise ServiceError("Up to 10 files per message.")
    if parent_id:
        p = db.get(ChatGroupMessage, parent_id)
        if p is None or p.group_id != g.id:
            raise ServiceError("The message you replied to isn't in this group.")
    msg = ChatGroupMessage(group_id=g.id, author_id=user.id, parent_id=parent_id,
                           body=body or ("📎 File" if uploads else "📁 Shared from My Drive"))
    db.add(msg)
    db.flush()
    folder = files_dir(g.id)
    for u in uploads:
        original, stored, size, _sha, ctype = await store_validated_upload(u, folder)
        db.add(ChatGroupFile(message_id=msg.id, group_id=g.id, original_filename=original, stored_filename=stored,
                             content_type=ctype, size_bytes=size))
    for f in drive:
        db.add(ChatGroupFile(message_id=msg.id, group_id=g.id, original_filename=f.name, stored_filename=None,
                             content_type=f.content_type, size_bytes=f.size_bytes, drive_file_id=f.id))
    m.last_read_id, m.last_read_at = msg.id, utcnow()
    db.flush()
    members = _active_members(db, g.id)
    mentioned = _mentioned(body, members)
    text = f"{user.full_name}: {msg.body}"
    _notify(db, g, [x.user_id for x in members], text, user, mentioned=mentioned)
    db.refresh(msg)
    return msg


def edit(db: Session, user: User, group_id: int, message_id: int, body: str) -> ChatGroupMessage:
    g, m = _require_access(db, user, group_id)
    msg = db.get(ChatGroupMessage, message_id)
    if msg is None or msg.group_id != g.id or msg.deleted_at is not None:
        raise NotFoundError("Message not found.")
    if msg.author_id != user.id:
        raise ForbiddenError("You can only edit your own messages.")
    body = (body or "").strip()[:MAX_BODY]
    if not body:
        raise ServiceError("The message can't be empty.")
    msg.body, msg.edited_at = body, utcnow()
    db.flush()
    return msg


def delete(db: Session, user: User, group_id: int, message_id: int, *, ip: str | None) -> ChatGroupMessage:
    g, m = _require_access(db, user, group_id)
    msg = db.get(ChatGroupMessage, message_id)
    if msg is None or msg.group_id != g.id or msg.deleted_at is not None:
        raise NotFoundError("Message not found.")
    if msg.author_id != user.id and not is_boss(user):
        raise ForbiddenError("You can only delete your own messages.")
    msg.deleted_at = utcnow()
    log_activity(db, actor_id=user.id, action="group.message_deleted", entity_type="chat_group", entity_id=g.id,
                 details={"message_id": msg.id, "author_id": msg.author_id}, ip_address=ip)
    db.flush()
    return msg


def file_path(db: Session, user: User, group_id: int, file_id: int, *, download: bool, ip: str | None) -> tuple[Path, ChatGroupFile]:
    from app.services import drive as dv

    g, m = _require_access(db, user, group_id)
    f = db.get(ChatGroupFile, file_id)
    if f is None or f.group_id != g.id:
        raise NotFoundError("File not found.")
    msg = db.get(ChatGroupMessage, f.message_id)
    if msg is None or msg.deleted_at is not None:
        raise NotFoundError("This message was deleted.")
    if f.stored_filename:
        path = files_dir(g.id) / f.stored_filename
    else:
        d = db.get(DriveFile, f.drive_file_id) if f.drive_file_id else None
        if d is None or d.deleted_at is not None:
            raise NotFoundError("The owner has removed this file from their Drive.")
        path = dv.root() / str(d.owner_id) / d.stored_filename
    if not path.exists():
        raise NotFoundError("The file is missing on the server.")
    if download or g.confidential:
        log_activity(db, actor_id=user.id, action="group.file_downloaded" if download else "group.file_viewed",
                     entity_type="chat_group", entity_id=g.id,
                     details={"file": f.original_filename, "file_id": f.id, "group": g.name}, ip_address=ip)
    return path, f


def audience(db: Session, group_id: int) -> set[int]:
    ids = {m.user_id for m in _active_members(db, group_id)}
    ids |= set(db.scalars(select(User.id).where(User.role == UserRole.ADMIN.value, User.is_active.is_(True))))
    return ids
