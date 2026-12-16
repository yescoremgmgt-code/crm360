"""Backups: nightly (21:30), the Settings "Back up now" button, and before every update.

v2.71.1 (Boss, 16 Dec 2026) — space-saving backups. Each daily backup is
    backups/<YYYY-MM-DD_HHMMSS>/coreteam360.dump      the whole database (small)
    backups/<YYYY-MM-DD_HHMMSS>/files/...             the uploaded files AS THEY WERE that night
A file that has not changed since the previous backup is not stored again: the new backup's entry is a
hard link to the previous backup's copy (same data on disk, counted once). Only new / changed files take
space. The backup copies are never linked to the LIVE files, so later edits to live files can't touch them.
14 daily backups are kept (= 14 days of history). Update safety backups ("..._update") hold the database only
(updates never change uploaded files); the newest 5 are kept.
Older full backups (storage.zip) are cleaned up once a new-style backup with all files exists.
The backups folder is never served over the web.
"""
import glob
import json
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
KEEP_UPDATE = 5
SKIP_SUFFIXES = (".part", ".tmp")  # unfinished uploads / temporary files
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
        meta = _meta(d)
        out.append({
            "name": d.name,
            "created_at": datetime.fromtimestamp(dump.stat().st_mtime).astimezone(),
            "database_bytes": dump.stat().st_size,
            # space this backup really added (new/changed files only)
            "files_bytes": files.stat().st_size if files.is_file() else int(meta.get("new_bytes", 0)),
            "files_total_bytes": int(meta.get("total_bytes", files.stat().st_size if files.is_file() else 0)),
            "files_count": int(meta.get("files", 0)),
            "kind": "update" if d.name.endswith("_update") else "daily",
        })
    return out


def _meta(d: Path) -> dict:
    try:
        return json.loads((d / "backup.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _latest_snapshot(exclude: Path) -> Path | None:
    """The newest earlier backup that has a complete files/ folder."""
    for d in sorted((p for p in BACKUP_DIR.iterdir() if p.is_dir() and p != exclude), reverse=True):
        if (d / "files").is_dir() and _meta(d).get("complete"):
            return d / "files"
    return None


def _snapshot_files(storage: Path, dest: Path, prev: Path | None) -> dict:
    """Copy storage into dest; unchanged files are hard-linked to the previous backup instead of copied."""
    new_bytes = total = count = linked = 0
    for src in storage.rglob("*"):
        if not src.is_file() or src.is_symlink() or src.name == ".gitkeep" or src.name.endswith(SKIP_SUFFIXES):
            continue
        rel = src.relative_to(storage)
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        st = src.stat()
        total += st.st_size
        count += 1
        old = prev / rel if prev is not None else None
        if old is not None:
            try:
                ost = old.stat()
                if ost.st_size == st.st_size and int(ost.st_mtime) == int(st.st_mtime):
                    os.link(old, out)
                    linked += 1
                    continue
            except OSError:
                pass  # not there / can't link: copy instead
        try:
            shutil.copy2(src, out)
        except FileNotFoundError:  # deleted while we were copying
            total -= st.st_size
            count -= 1
            continue
        new_bytes += st.st_size
    return {"files": count, "total_bytes": total, "new_bytes": new_bytes, "linked": linked}


def _prune() -> None:
    dirs = sorted((p for p in BACKUP_DIR.iterdir() if p.is_dir()), reverse=True)
    daily = [d for d in dirs if not d.name.endswith("_update")]
    update = [d for d in dirs if d.name.endswith("_update")]
    for old in daily[KEEP:] + update[KEEP_UPDATE:]:
        shutil.rmtree(old, ignore_errors=True)
    # once a complete new-style backup exists, the old full copies of all files are no longer needed
    if any((d / "files").is_dir() and _meta(d).get("complete") for d in daily[:KEEP]):
        for d in dirs:
            z = d / "storage.zip"
            if z.is_file():
                z.unlink(missing_ok=True)


_size_cache: dict = {"at": 0.0, "bytes": 0}


def disk_usage() -> dict:
    """Disk space, and the real space the backups use (hard-linked files counted once; recounted every 10 min)."""
    import time

    du = shutil.disk_usage(PROJECT_DIR)
    if time.time() - _size_cache["at"] < 600:
        return {"disk_total": du.total, "disk_used": du.used, "disk_free": du.free, "backups_bytes": _size_cache["bytes"]}
    seen: set[tuple[int, int]] = set()
    size = 0
    if BACKUP_DIR.is_dir():
        for f in BACKUP_DIR.rglob("*"):
            try:
                st = f.lstat()
            except OSError:
                continue
            if f.is_file() and (st.st_dev, st.st_ino) not in seen:
                seen.add((st.st_dev, st.st_ino))
                size += st.st_size
    _size_cache.update(at=time.time(), bytes=size)
    return {"disk_total": du.total, "disk_used": du.used, "disk_free": du.free, "backups_bytes": size}


def create_backup(*, with_files: bool = True) -> dict:
    if not _lock.acquire(blocking=False):
        raise ServiceError("A backup is already running. Please wait a moment.")
    try:
        pg_dump = find_pg_dump()
        if not pg_dump:
            raise ServiceError("pg_dump was not found on the server. Is PostgreSQL installed?")
        url = make_url(get_settings().database_url)
        target = BACKUP_DIR / (datetime.now().strftime("%Y-%m-%d_%H%M%S") + ("" if with_files else "_update"))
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

        meta: dict = {"kind": "daily" if with_files else "update"}
        storage = Path(get_settings().storage_dir)
        if with_files and storage.is_dir():
            meta.update(_snapshot_files(storage, target / "files", _latest_snapshot(target)))
            meta["complete"] = True
        (target / "backup.json").write_text(json.dumps(meta), encoding="utf-8")

        _prune()
        return next(b for b in list_backups() if b["name"] == target.name)
    finally:
        _lock.release()
