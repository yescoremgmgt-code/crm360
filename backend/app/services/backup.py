"""One-click backup from the Settings page (same output as scripts/backup.ps1).

Creates backups/<YYYY-MM-DD_HHMMSS>/coreteam360.dump (+ storage.zip) on the server PC.
The backups folder is never served over the web.
"""
import glob
import os
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.core.config import PROJECT_DIR, get_settings
from app.services.errors import ServiceError

BACKUP_DIR = PROJECT_DIR / "backups"
KEEP = 14
_lock = threading.Lock()


def find_pg_dump() -> str | None:
    found = shutil.which("pg_dump")
    if found:
        return found
    candidates = glob.glob(r"C:\Program Files\PostgreSQL\*\bin\pg_dump.exe")
    candidates.sort(key=lambda p: int("".join(c for c in Path(p).parents[1].name if c.isdigit()) or 0), reverse=True)
    return candidates[0] if candidates else None


def list_backups() -> list[dict]:
    if not BACKUP_DIR.is_dir():
        return []
    out = []
    for d in sorted((p for p in BACKUP_DIR.iterdir() if p.is_dir()), reverse=True):
        dump = d / "coreteam360.dump"
        if not dump.is_file():
            continue
        files = d / "storage.zip"
        out.append({
            "name": d.name,
            "created_at": datetime.fromtimestamp(dump.stat().st_mtime).astimezone(),
            "database_bytes": dump.stat().st_size,
            "files_bytes": files.stat().st_size if files.is_file() else 0,
        })
    return out


def create_backup() -> dict:
    if not _lock.acquire(blocking=False):
        raise ServiceError("A backup is already running. Please wait a moment.")
    try:
        pg_dump = find_pg_dump()
        if not pg_dump:
            raise ServiceError("pg_dump was not found. Is PostgreSQL installed in C:\\Program Files\\PostgreSQL?")
        url = make_url(get_settings().database_url)
        target = BACKUP_DIR / datetime.now().strftime("%Y-%m-%d_%H%M%S")
        target.mkdir(parents=True, exist_ok=True)
        env = {**os.environ, "PGPASSWORD": url.password or ""}
        cmd = [
            pg_dump, "--host", url.host or "localhost", "--port", str(url.port or 5432),
            "--username", url.username or "", "--format", "custom", "--no-owner",
            "--file", str(target / "coreteam360.dump"), url.database or "",
        ]
        try:
            result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
        except subprocess.TimeoutExpired as err:
            raise ServiceError("The backup took too long and was stopped.") from err
        if result.returncode != 0:
            shutil.rmtree(target, ignore_errors=True)
            raise ServiceError("pg_dump failed: " + (result.stderr.strip().splitlines() or ["unknown error"])[-1][:300])

        storage = Path(get_settings().storage_dir)
        if storage.is_dir() and any(p.is_file() and p.name != ".gitkeep" for p in storage.rglob("*")):
            shutil.make_archive(str(target / "storage"), "zip", root_dir=storage)

        # Keep the newest KEEP backups.
        for old in [p for p in sorted(BACKUP_DIR.iterdir(), reverse=True) if p.is_dir()][KEEP:]:
            shutil.rmtree(old, ignore_errors=True)
        return next(b for b in list_backups() if b["name"] == target.name)
    finally:
        _lock.release()
