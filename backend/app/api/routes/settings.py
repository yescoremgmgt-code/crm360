"""Settings: my sessions, departments, system status and one-click backup."""
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, text, update
from starlette.concurrency import run_in_threadpool

from app.api.deps import AdminUser, CurrentUser, DbDep, client_ip, get_current_session
from app.core.config import get_settings
from app.models import Department, Task, TaskAttachment, TaskComment, User, UserSession
from app.services import backup as backup_svc
from app.services.activity import log_activity
from app.services.errors import NotFoundError, ServiceError
from app.websocket.hub import hub

router = APIRouter(tags=["settings"])
APP_VERSION = "2.111.0"

SessionDep = Annotated[UserSession, Depends(get_current_session)]


# ----------------------------------------------------------------------------- my sessions


def _device(agent: str | None) -> str:
    a = (agent or "").lower()
    browser = next((n for k, n in (("edg/", "Edge"), ("chrome", "Chrome"), ("firefox", "Firefox"), ("safari", "Safari")) if k in a), "Browser")
    system = next((n for k, n in (("android", "Android"), ("iphone", "iPhone"), ("ipad", "iPad"), ("windows", "Windows"), ("mac os", "Mac"), ("linux", "Linux")) if k in a), "")
    return f"{browser} on {system}" if system else browser


@router.get("/auth/sessions")
def my_sessions(sess: SessionDep, db: DbDep):
    now = datetime.now(timezone.utc)
    rows = db.scalars(
        select(UserSession)
        .where(UserSession.user_id == sess.user_id, UserSession.revoked_at.is_(None), UserSession.expires_at > now)
        .order_by(UserSession.last_seen_at.desc())
    ).all()
    return [
        {
            "id": s.id, "device": _device(s.user_agent), "ip_address": s.ip_address,
            "created_at": s.created_at, "last_seen_at": s.last_seen_at, "current": s.id == sess.id,
        }
        for s in rows
    ]


@router.post("/auth/sessions/{session_id}/revoke", status_code=204)
def revoke_session(session_id: int, sess: SessionDep, db: DbDep):
    target = db.get(UserSession, session_id)
    if target is None or target.user_id != sess.user_id:
        raise NotFoundError("Session not found.")
    if target.id == sess.id:
        raise ServiceError("Use Logout to end the session you are using.")
    target.revoked_at = datetime.now(timezone.utc)
    target.revoke_reason = "revoked_by_user"
    db.commit()
    hub.drop_session(target.id)
    return Response(status_code=204)


@router.post("/auth/sessions/revoke-others", status_code=204)
def revoke_other_sessions(request: Request, sess: SessionDep, db: DbDep):
    ids = db.scalars(
        select(UserSession.id).where(
            UserSession.user_id == sess.user_id, UserSession.revoked_at.is_(None), UserSession.id != sess.id
        )
    ).all()
    db.execute(
        update(UserSession)
        .where(UserSession.id.in_(ids or [0]))
        .values(revoked_at=datetime.now(timezone.utc), revoke_reason="revoked_by_user")
    )
    log_activity(db, actor_id=sess.user_id, action="auth.sessions_revoked", entity_type="user",
                 entity_id=sess.user_id, details={"count": len(ids)}, ip_address=client_ip(request))
    db.commit()
    for sid in ids:
        hub.drop_session(sid)
    return Response(status_code=204)


# ----------------------------------------------------------------------------- departments


class DepartmentIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    code: str | None = Field(default=None, max_length=32)
    description: str | None = Field(default=None, max_length=1000)

    @field_validator("name", "description", mode="before")
    @classmethod
    def _strip(cls, v):
        return v.strip() if isinstance(v, str) else v


def _code_from(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", name.upper())
    return "-".join(w[:6] for w in words[:3])[:32] or "DEPT"


def _dept_out(d: Department, counts: dict[int, int]) -> dict:
    return {"id": d.id, "name": d.name, "code": d.code, "description": d.description, "people": counts.get(d.id, 0)}


@router.get("/settings/departments")
def departments_with_counts(_: AdminUser, db: DbDep):
    counts = dict(db.execute(
        select(User.department_id, func.count(User.id)).where(User.deleted_at.is_(None)).group_by(User.department_id)
    ).all())
    return [_dept_out(d, counts) for d in db.scalars(select(Department).where(Department.deleted_at.is_(None)).order_by(Department.name))]


@router.post("/settings/departments", status_code=201)
def create_department(payload: DepartmentIn, request: Request, admin: AdminUser, db: DbDep):
    code = (payload.code or _code_from(payload.name)).strip().upper()
    if db.scalar(select(Department.id).where(func.lower(Department.name) == payload.name.lower())):
        raise ServiceError("A department with this name already exists.", field="name")
    base, n = code, 2
    while db.scalar(select(Department.id).where(Department.code == code)):
        code, n = f"{base[:29]}-{n}", n + 1
    d = Department(name=payload.name, code=code, description=payload.description)
    db.add(d)
    db.flush()
    log_activity(db, actor_id=admin.id, action="department.created", entity_type="department",
                 entity_id=d.id, details={"name": d.name}, ip_address=client_ip(request))
    db.commit()
    return _dept_out(d, {})


@router.patch("/settings/departments/{dept_id}")
def rename_department(dept_id: int, payload: DepartmentIn, request: Request, admin: AdminUser, db: DbDep):
    d = db.get(Department, dept_id)
    if d is None or d.deleted_at is not None:
        raise NotFoundError("Department not found.")
    clash = db.scalar(select(Department.id).where(func.lower(Department.name) == payload.name.lower(), Department.id != d.id))
    if clash:
        raise ServiceError("A department with this name already exists.", field="name")
    old = d.name
    d.name = payload.name
    d.description = payload.description
    log_activity(db, actor_id=admin.id, action="department.updated", entity_type="department",
                 entity_id=d.id, details={"from": old, "to": d.name}, ip_address=client_ip(request))
    db.commit()
    return _dept_out(d, {})


# ----------------------------------------------------------------------------- system status & backup


def _folder_size(path: Path) -> tuple[int, int]:
    total = count = 0
    if path.is_dir():
        for root, _, files in os.walk(path):
            for f in files:
                if f == ".gitkeep":
                    continue
                try:
                    total += os.path.getsize(os.path.join(root, f))
                    count += 1
                except OSError:
                    pass
    return total, count


@router.get("/system/status")
def system_status(_: AdminUser, db: DbDep):
    s = get_settings()
    db_bytes = db.execute(text("SELECT pg_database_size(current_database())")).scalar()
    pg_version = db.execute(text("SHOW server_version")).scalar()
    storage_bytes, storage_files = _folder_size(Path(s.storage_dir))
    backups = backup_svc.list_backups()
    return {
        "version": APP_VERSION,
        "server": {"host": __import__("socket").gethostname()},
        "environment": s.environment,
        "secure_cookies": s.cookie_secure,
        "timezone": s.timezone,
        "server_time": datetime.now(timezone.utc),
        "postgres_version": pg_version,
        "database_bytes": db_bytes,
        "storage_bytes": storage_bytes,
        "storage_files": storage_files,
        "counts": {
            "users": db.scalar(select(func.count(User.id)).where(User.deleted_at.is_(None))),
            "tasks": db.scalar(select(func.count(Task.id))),
            "messages": db.scalar(select(func.count(TaskComment.id))),
            "files": db.scalar(select(func.count(TaskAttachment.id)).where(TaskAttachment.deleted_at.is_(None))),
        },
        "live_connections": len(hub.connections),
        "online_users": len(hub.online_user_ids()),
        "pg_dump_found": backup_svc.find_pg_dump() is not None,
        "backups": backups[:10],
        "disk": backup_svc.disk_usage(),  # v2.71.1
        "last_backup_at": next((b["created_at"] for b in backups if b["kind"] == "daily"), None),
    }


@router.post("/system/backup")
async def run_backup(request: Request, admin: AdminUser, db: DbDep):
    result = await run_in_threadpool(backup_svc.create_backup)
    log_activity(db, actor_id=admin.id, action="system.backup", entity_type="system",
                 details={"name": result["name"]}, ip_address=client_ip(request))
    db.commit()
    return result


# ----------------------------------------------------------------------------- Claude connection (boss only)

class ClaudeSwitch(BaseModel):
    enabled: bool


def _claude_status(db, request: Request) -> dict:
    from app.api.routes.oauth import request_base
    from app.services import claude_link

    base = request_base(request)
    return {
        "enabled": claude_link.is_enabled(db),
        "connector_url": claude_link.mcp_url(base),
        "public_base_url_set": bool(get_settings().public_base_url),
        "connections": claude_link.connections(db),
    }


@router.get("/settings/claude")
def claude_status(request: Request, admin: AdminUser, db: DbDep) -> dict:
    return _claude_status(db, request)


@router.put("/settings/claude")
def claude_switch(payload: ClaudeSwitch, request: Request, admin: AdminUser, db: DbDep) -> dict:
    from app.services import claude_link

    claude_link.set_enabled(db, admin, payload.enabled)
    log_activity(
        db, actor_id=admin.id, action="claude.enabled" if payload.enabled else "claude.disabled",
        entity_type="integration", ip_address=client_ip(request),
    )
    db.commit()
    return _claude_status(db, request)


@router.post("/settings/claude/disconnect")
def claude_disconnect(request: Request, admin: AdminUser, db: DbDep) -> dict:
    from app.services import claude_link

    n = claude_link.revoke_all(db)
    log_activity(
        db, actor_id=admin.id, action="claude.disconnected", entity_type="integration",
        details={"connections": n}, ip_address=client_ip(request),
    )
    db.commit()
    return _claude_status(db, request)


# ----------------------------------------------------------------------------- voice tasks (v2.3)

VOICE_KEY = "voice_tasks"


def _voice_settings(db) -> dict:
    from app.models import AppSetting

    row = db.get(AppSetting, VOICE_KEY)
    v = (row.value or {}) if row else {}
    return {
        "enabled": bool(v.get("enabled", True)),
        "ai_enabled": bool(v.get("ai_enabled", True)),
        "title_language": v.get("title_language", "english") if v.get("title_language") in ("english", "same") else "english",
    }


def _voice_enabled(db) -> bool:
    return _voice_settings(db)["enabled"]


def _voice_out(db) -> dict:
    from app.services import voice_ai

    v = _voice_settings(db)
    return {**v, "ai_configured": voice_ai.configured(), "ai_available": v["enabled"] and v["ai_enabled"] and voice_ai.configured()}


class VoiceTasksIn(BaseModel):
    enabled: bool | None = None
    ai_enabled: bool | None = None
    title_language: str | None = Field(default=None, pattern="^(english|same)$")


@router.get("/settings/voice-tasks")
def get_voice_tasks(_: CurrentUser, db: DbDep) -> dict:
    """Is "Speak a task" on, and is the AI tidy-up available?"""
    return _voice_out(db)


@router.put("/settings/voice-tasks")
def put_voice_tasks(payload: VoiceTasksIn, request: Request, admin: AdminUser, db: DbDep) -> dict:
    from app.models import AppSetting

    before = _voice_settings(db)
    after = {**before, **payload.model_dump(exclude_none=True)}
    row = db.get(AppSetting, VOICE_KEY)
    if row is None:
        row = AppSetting(key=VOICE_KEY, value={})
        db.add(row)
    row.value = after
    row.updated_at, row.updated_by_id = datetime.now(timezone.utc), admin.id
    if before != after:
        log_activity(db, actor_id=admin.id, action="settings.voice_tasks", entity_type="setting", entity_id=None,
                     details={"from": before, "to": after}, ip_address=client_ip(request))
    db.commit()
    return _voice_out(db)


class VoiceTidyIn(BaseModel):
    text: str = Field(min_length=4, max_length=1500)


@router.post("/voice-tasks/tidy")
async def voice_tidy(payload: VoiceTidyIn, user: CurrentUser, db: DbDep) -> dict:
    """AI tidy-up of a spoken task (title, description, milestones). Never fails hard: {"ok": false} = use built-in."""
    from app.services import voice_ai

    v = _voice_out(db)
    if not v["ai_available"]:
        return {"ok": False, "reason": "AI is switched off or not set up."}
    try:
        out = await run_in_threadpool(voice_ai.tidy, user.id, payload.text, v["title_language"])
    except voice_ai.AIUnavailable as e:
        return {"ok": False, "reason": str(e)}
    return {"ok": True, **out}


@router.post("/settings/voice-tasks/test")
async def voice_ai_test(admin: AdminUser, db: DbDep) -> dict:
    """Boss: try the AI with a sample sentence and show the result and the time it took."""
    from app.services import voice_ai

    sample = "Rahul ko kal tak Dr Mehta ki 500 file cover ka design bhejna hai, pehle client se colour confirm karna, phir final design bhejna"
    if not voice_ai.configured():
        return {"ok": False, "reason": "No GROQ_API_KEY in backend/.env yet.", "sample": sample}
    try:
        out = await run_in_threadpool(voice_ai.tidy, admin.id, sample, _voice_settings(db)["title_language"])
    except voice_ai.AIUnavailable as e:
        return {"ok": False, "reason": str(e), "sample": sample}
    return {"ok": True, "sample": sample, **out}
