"""Website Test call: the LiveKit token sends the phone agent into a new room and marks the browser as a web test."""
import base64
import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.main import app
from app.routers import test_call


def _decode(token: str, secret: str) -> dict:
    head, body, sig = token.split(".")
    want = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    assert base64.urlsafe_b64decode(sig + "=" * (-len(sig) % 4)) == want
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def test_token_dispatches_agent_into_own_room():
    cfg = {"url": "wss://x.livekit.cloud", "key": "APIkey", "secret": "s3cret", "agent_name": "smenx-answerer"}
    out = test_call.make_test_token(cfg, now=1_800_000_000)
    claims = _decode(out["token"], "s3cret")
    assert out["url"] == "wss://x.livekit.cloud"
    assert claims["iss"] == "APIkey"
    assert claims["video"]["room"] == out["room"] and out["room"].startswith("smenx-test-")
    assert claims["video"]["roomJoin"] and claims["video"]["canPublish"] and claims["video"]["canPublishData"]
    assert claims["roomConfig"] == {"agents": [{"agentName": "smenx-answerer"}]}
    assert claims["attributes"] == {"smenx.test": "web"}
    assert claims["nbf"] < 1_800_000_000 < claims["exp"]
    # every test gets its own room, so the agent is sent again each time
    assert test_call.make_test_token(cfg)["room"] != test_call.make_test_token(cfg)["room"]


def test_config_from_phone_agent_env(tmp_path):
    env = tmp_path / ".env"
    env.write_text("LIVEKIT_URL=wss://a.livekit.cloud\nLIVEKIT_API_KEY=k\nLIVEKIT_API_SECRET=s\nAGENT_NAME=other\n")
    cfg = test_call.livekit_config(env)
    assert cfg == {"url": "wss://a.livekit.cloud", "key": "k", "secret": "s", "agent_name": "other"}
    cfg = test_call.livekit_config(tmp_path / "missing.env")
    assert cfg["agent_name"] == "smenx-answerer"


def test_endpoint_says_what_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(test_call, "livekit_config", lambda agent_env=None: {"url": "", "key": "", "secret": "", "agent_name": "a"})
    r = TestClient(app).post("/api/test-call/token")
    assert r.status_code == 400
    assert "LIVEKIT_URL" in r.json()["error"]["message"]
