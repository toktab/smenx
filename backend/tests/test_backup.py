import io
import json
import zipfile

from app.config import get_settings
from app.services import stt_usage

from .test_api import client, upload


def test_backup_export_import_roundtrip(monkeypatch):
    monkeypatch.setattr(stt_usage, "credits_used", lambda: None)
    rid = upload(monkeypatch).json()["id"]
    client.put("/api/answerer/profile", json={"business": "სტომატოლოგია", "greeting": "გამარჯობა", "closing": "ნახვამდის"})

    r = client.get("/api/backup/export", params={"audio": "true"})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    m = json.loads(z.read("manifest.json"))
    assert m["app"] == "SmenX" and m["counts"]["recordings"] == 1 and m["audio_files"] == 1
    assert any(n.startswith("audio/") for n in z.namelist())
    backup_bytes = r.content

    # wipe: delete recording (hard) and change profile, remove audio file
    client.delete(f"/api/recordings/{rid}", params={"hard": "true"})
    client.put("/api/answerer/profile", json={"business": "", "greeting": "", "closing": ""})
    assert client.get("/api/recordings").json()["total"] == 0

    r = client.post("/api/backup/import", files={"file": ("b.zip", io.BytesIO(backup_bytes), "application/zip")})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["counts"]["recordings"] == 1 and res["counts"]["words"] >= 2
    assert res["audio_restored"] == 1
    assert (get_settings().storage_path.parent / "backups" / res["safety_backup"]).exists()

    t = client.get(f"/api/recordings/{rid}/transcript").json()
    assert [w["text"] for w in t["words"]][:1] == ["გამარჯობა"]
    assert client.get("/api/answerer/profile").json()["business"] == "სტომატოლოგია"
    assert client.get(f"/api/recordings/{rid}/audio").status_code == 200


def test_import_rejects_non_backup():
    r = client.post("/api/backup/import", files={"file": ("x.zip", io.BytesIO(b"not a zip"), "application/zip")})
    assert r.status_code == 400 and r.json()["error"]["code"] == "not_a_backup"
