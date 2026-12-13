"""Backup export / import endpoints."""
from __future__ import annotations

import asyncio
import shutil
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, UploadFile
from fastapi.responses import FileResponse

from ..db import SessionLocal
from ..errors import ApiError
from ..services import backup

router = APIRouter(tags=["backup"])


@router.get("/backup/export")
async def export_backup(background: BackgroundTasks, audio: bool = True):
    def run():
        with SessionLocal() as db:
            return backup.export_zip(db, include_audio=audio)

    path = await asyncio.to_thread(run)
    background.add_task(path.unlink, missing_ok=True)
    name = f"smenx-backup-{datetime.now():%Y-%m-%d_%H-%M}{'' if audio else '-no-audio'}.zip"
    return FileResponse(path, media_type="application/zip", filename=name, background=background)


@router.post("/backup/import")
async def import_backup(file: UploadFile = File(...)):
    tmp = Path(tempfile.NamedTemporaryFile(prefix="smenx-import-", suffix=".zip", delete=False).name)
    try:
        with open(tmp, "wb") as out:
            await asyncio.to_thread(shutil.copyfileobj, file.file, out, 1 << 20)

        def run():
            with SessionLocal() as db:
                return backup.import_zip(db, tmp)

        try:
            return await asyncio.to_thread(run)
        except backup.BackupError as e:
            raise ApiError(400, e.code, e.message)
    finally:
        tmp.unlink(missing_ok=True)
