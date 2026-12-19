"""Backup and restore of everything in the database (and optionally the audio files) as one .zip.

API keys live in backend/.env, never in the database, so they are never part of a backup.

Zip layout:
  manifest.json          app, format, schema revision, created_at, counts, include_audio
  data/<table>.json      all rows of each table
  audio/<file>           audio files (only when include_audio)
"""
from __future__ import annotations

import json
import logging
import tempfile
import zipfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path, PurePosixPath

from sqlalchemy import DateTime, Numeric, delete, insert, select, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Base, CallNote, Recording

log = logging.getLogger("backup")

FORMAT = 1
APP = "SmenX"


class BackupError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _schema_revision(db: Session) -> str | None:
    try:
        return db.execute(text("SELECT version_num FROM alembic_version")).scalar()
    except Exception:  # noqa: BLE001 (sqlite tests have no alembic table)
        db.rollback()
        return None


def _to_json(v):
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, Decimal):
        return str(v)
    return v


def _from_json(col, v):
    if v is None:
        return None
    t = col.type
    if isinstance(t, DateTime) or isinstance(getattr(t, "impl", None), DateTime):
        return datetime.fromisoformat(v) if isinstance(v, str) else v
    if isinstance(t, Numeric) and not isinstance(v, (int, float, Decimal)):
        return Decimal(str(v))
    return v


def backups_dir() -> Path:
    d = get_settings().storage_path.parent / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def export_zip(db: Session, include_audio: bool, dest: Path | None = None) -> Path:
    if dest is None:
        fd = tempfile.NamedTemporaryFile(prefix="smenx-backup-", suffix=".zip", delete=False)
        fd.close()
        dest = Path(fd.name)
    counts: dict[str, int] = {}
    audio_files = 0
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for table in Base.metadata.sorted_tables:
            rows = [{c: _to_json(v) for c, v in r._mapping.items()} for r in db.execute(select(table))]
            counts[table.name] = len(rows)
            z.writestr(f"data/{table.name}.json", json.dumps(rows, ensure_ascii=False))
        if include_audio:
            from .storage import resolve

            names = [n for (n,) in db.execute(select(Recording.storage_path))]
            names += [n for (n,) in db.execute(select(CallNote.audio_path)) if n]
            for name in names:
                try:
                    f = resolve(name) if name else None
                except Exception:  # noqa: BLE001
                    f = None
                if f is not None and f.is_file():
                    # audio is already compressed: store, don't deflate
                    z.write(f, f"audio/{PurePosixPath(name).name}", compress_type=zipfile.ZIP_STORED)
                    audio_files += 1
        manifest = {
            "app": APP,
            "format": FORMAT,
            "schema_revision": _schema_revision(db),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "include_audio": include_audio,
            "audio_files": audio_files,
            "counts": counts,
        }
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return dest


def read_manifest(path: Path) -> dict:
    try:
        with zipfile.ZipFile(path) as z:
            m = json.loads(z.read("manifest.json"))
    except (zipfile.BadZipFile, KeyError, json.JSONDecodeError):
        raise BackupError("not_a_backup", "This file is not a SmenX backup (.zip made with Export).")
    if m.get("app") != APP or m.get("format") != FORMAT:
        raise BackupError("not_a_backup", "This file is not a SmenX backup, or it was made by a newer version.")
    return m


def import_zip(db: Session, path: Path) -> dict:
    """Replaces ALL data with the backup. Saves an automatic backup of the current data first."""
    m = read_manifest(path)
    current = _schema_revision(db)
    rev = m.get("schema_revision")
    known = {"0001_initial", "0002_ai_checker", "0003_ai_answers", "0004_call_notes", "0005_call_audio", "0006_call_numbers"}
    if rev and current and rev != current and rev not in known:
        raise BackupError("newer_backup", f"This backup was made by a newer SmenX (database version {rev}). Update the app first.")

    # safety net: current data (without audio) is kept before anything is replaced
    safety = backups_dir() / f"auto-before-import-{datetime.now():%Y%m%d-%H%M%S}.zip"
    export_zip(db, include_audio=False, dest=safety)

    storage = get_settings().storage_path
    counts: dict[str, int] = {}
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        tables = Base.metadata.sorted_tables
        mysql = db.bind.dialect.name == "mysql"
        try:
            db.execute(text("SET FOREIGN_KEY_CHECKS=0" if mysql else "PRAGMA foreign_keys=OFF"))
            for table in reversed(tables):
                db.execute(delete(table))
            for table in tables:
                key = f"data/{table.name}.json"
                if key not in names:
                    counts[table.name] = 0
                    continue
                rows = json.loads(z.read(key))
                cols = {c.name: c for c in table.columns}
                clean = [{k: _from_json(cols[k], v) for k, v in r.items() if k in cols} for r in rows]
                for i in range(0, len(clean), 2000):
                    if clean[i : i + 2000]:
                        db.execute(insert(table), clean[i : i + 2000])
                counts[table.name] = len(clean)
            db.execute(text("SET FOREIGN_KEY_CHECKS=1" if mysql else "PRAGMA foreign_keys=ON"))
            db.commit()
        except Exception as e:
            db.rollback()
            try:
                db.execute(text("SET FOREIGN_KEY_CHECKS=1" if mysql else "PRAGMA foreign_keys=ON"))
            except Exception:  # noqa: BLE001
                pass
            log.exception("Import failed")
            raise BackupError("import_failed", f"Import failed, nothing was changed: {e.__class__.__name__}: {str(e)[:200]}")

        restored = 0
        for n in names:
            if not n.startswith("audio/") or n.endswith("/"):
                continue
            fname = PurePosixPath(n).name
            if not fname or fname.startswith(".") or "/" in fname or "\\" in fname:
                continue  # never write outside the storage folder
            target = storage / fname
            if not target.exists():
                with z.open(n) as src, open(target, "wb") as out:
                    while chunk := src.read(1 << 20):
                        out.write(chunk)
                restored += 1
    return {"counts": counts, "audio_restored": restored, "safety_backup": safety.name, "backup_created_at": m.get("created_at")}
