"""Audio duration probing: ffprobe first (handles header-less webm), mutagen as fallback."""
from __future__ import annotations

import glob
import json
import os
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path


@lru_cache
def find_ffprobe() -> str | None:
    found = shutil.which("ffprobe")
    if found:
        return found
    # winget installs ffmpeg here and only updates PATH for new shells
    local = os.environ.get("LOCALAPPDATA", "")
    for pattern in (
        os.path.join(local, "Microsoft", "WinGet", "Links", "ffprobe.exe"),
        os.path.join(local, "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin", "ffprobe.exe"),
    ):
        hits = glob.glob(pattern)
        if hits:
            return hits[0]
    return None


def probe_duration_ms(path: Path) -> int | None:
    ffprobe = find_ffprobe()
    if ffprobe:
        try:
            out = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
                capture_output=True, text=True, timeout=60,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            dur = json.loads(out.stdout or "{}").get("format", {}).get("duration")
            if dur not in (None, "N/A"):
                return int(float(dur) * 1000)
            # webm from MediaRecorder: no duration in header -> decode to find the end
            out = subprocess.run(
                [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries", "packet=pts_time",
                 "-of", "csv=p=0", str(path)],
                capture_output=True, text=True, timeout=300,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            times = [float(x) for x in out.stdout.split() if x.replace(".", "", 1).isdigit()]
            if times:
                return int(max(times) * 1000)
        except Exception:
            pass
    try:
        import mutagen

        f = mutagen.File(str(path))
        if f is not None and f.info is not None and getattr(f.info, "length", 0):
            return int(f.info.length * 1000)
    except Exception:
        pass
    return None


def find_ffmpeg() -> str | None:
    probe = find_ffprobe()
    if not probe:
        return shutil.which("ffmpeg")
    cand = Path(probe).with_name("ffmpeg.exe" if probe.lower().endswith(".exe") else "ffmpeg")
    return str(cand) if cand.exists() else shutil.which("ffmpeg")


def compute_peaks(path: Path, buckets: int = 2000) -> dict | None:
    """Waveform peaks (0..1) via ffmpeg, cached next to the audio as <name>.peaks.json."""
    cache = path.with_suffix(path.suffix + f".peaks{buckets}.json")
    if cache.exists():
        try:
            return json.loads(cache.read_text())
        except Exception:
            pass
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return None
    rate = 2000
    try:
        proc = subprocess.run(
            [ffmpeg, "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"],
            capture_output=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        return None
    import array

    samples = array.array("h")
    samples.frombytes(proc.stdout[: len(proc.stdout) // 2 * 2])
    n = len(samples)
    if n == 0:
        return None
    size = max(n // buckets, 1)
    peaks = []
    for i in range(0, n, size):
        chunk = samples[i:i + size]
        peaks.append(round(max(max(chunk), -min(chunk)) / 32768, 3))
    top = max(peaks) or 1
    data = {"duration": n / rate, "peaks": [round(p / top, 3) for p in peaks]}
    try:
        cache.write_text(json.dumps(data))
    except Exception:
        pass
    return data


def remux_webm(path: Path) -> None:
    """MediaRecorder webm has no duration/cues, which makes seeking slow or broken.
    A stream copy (no re-encode, same audio) adds them. Leaves the file alone on any error."""
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        return
    tmp = path.with_name(path.stem + ".remux.webm")
    try:
        r = subprocess.run(
            [ffmpeg, "-v", "error", "-y", "-i", str(path), "-c", "copy", str(tmp)],
            capture_output=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if r.returncode == 0 and tmp.exists() and tmp.stat().st_size > 0:
            os.replace(tmp, path)
    except Exception:
        pass
    finally:
        tmp.unlink(missing_ok=True)
