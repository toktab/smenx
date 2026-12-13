"""File storage: stream uploads to disk under UUID names, hash, validate type by extension + magic bytes."""
from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path

from fastapi import UploadFile

from ..config import get_settings

ALLOWED_EXT = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "aac": "audio/aac",
    "ogg": "audio/ogg",
    "opus": "audio/ogg",
    "webm": "audio/webm",
    "flac": "audio/flac",
    "mp4": "video/mp4",
    "mov": "video/quicktime",
}

MIME_TO_EXT = {
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/mp4": "m4a",
    "audio/x-m4a": "m4a",
    "video/mp4": "mp4",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/aac": "aac",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
    "video/quicktime": "mov",
}


class StorageError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def pick_extension(filename: str | None, content_type: str | None) -> str:
    ext = ""
    if filename and "." in filename:
        ext = filename.rsplit(".", 1)[1].lower()
    if not ext:  # no extension (e.g. a recorded blob): fall back to the MIME type
        base = (content_type or "").split(";")[0].strip().lower()
        ext = MIME_TO_EXT.get(base, ext)
    if ext not in ALLOWED_EXT:
        raise StorageError(415, "unsupported_type", f"File type not supported. Allowed: {', '.join(sorted(ALLOWED_EXT))}")
    return ext


def sniff_ok(head: bytes, ext: str) -> bool:
    """Check the first bytes look like the claimed container."""
    if len(head) < 12:
        return False
    if ext == "mp3":
        return head[:3] == b"ID3" or (head[0] == 0xFF and (head[1] & 0xE0) == 0xE0)
    if ext == "wav":
        return head[:4] == b"RIFF" and head[8:12] == b"WAVE"
    if ext in ("ogg", "opus"):
        return head[:4] == b"OggS"
    if ext == "flac":
        return head[:4] == b"fLaC" or head[:3] == b"ID3"
    if ext == "webm":
        return head[:4] == b"\x1a\x45\xdf\xa3"
    if ext in ("m4a", "mp4", "mov"):
        return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip")
    if ext == "aac":
        return head[:3] == b"ID3" or (head[0] == 0xFF and (head[1] & 0xF6) == 0xF0)
    return False


async def save_upload(upload: UploadFile) -> dict:
    s = get_settings()
    ext = pick_extension(upload.filename, upload.content_type)
    max_bytes = s.max_upload_mb * 1024 * 1024
    name = f"{uuid.uuid4()}.{ext}"
    dest = s.storage_path / name
    sha = hashlib.sha256()
    size = 0
    head = b""
    try:
        with open(dest, "wb") as fh:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                if len(head) < 64:
                    head += chunk[: 64 - len(head)]
                size += len(chunk)
                if size > max_bytes:
                    raise StorageError(413, "too_large", f"File is larger than {s.max_upload_mb} MB")
                sha.update(chunk)
                fh.write(chunk)
        if size == 0:
            raise StorageError(400, "empty_file", "The file is empty")
        if not sniff_ok(head, ext):
            raise StorageError(415, "bad_content", "The file content does not look like a ." + ext + " audio file")
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return {
        "storage_name": name,
        "path": dest,
        "ext": ext,
        "mime_type": ALLOWED_EXT[ext] if ext != "webm" else "audio/webm",
        "size": size,
        "sha256": sha.hexdigest(),
    }


def resolve(storage_name: str) -> Path:
    base = get_settings().storage_path
    p = (base / os.path.basename(storage_name)).resolve()
    if p.parent != base.resolve():
        raise StorageError(400, "bad_path", "Invalid storage path")
    return p


def delete_file(storage_name: str) -> None:
    try:
        p = resolve(storage_name)
        p.unlink(missing_ok=True)
        for extra in p.parent.glob(p.name + ".peaks*.json"):
            extra.unlink(missing_ok=True)
    except Exception:
        pass
