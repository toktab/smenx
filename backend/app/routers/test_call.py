"""Test call from the website: the browser (a PC or a phone held to the ear) talks to the same phone agent
as start-console.bat, with the same AI, checks and saving.

POST /api/test-call/token gives the browser a LiveKit room of its own and a token whose room settings send the
phone agent into that room (explicit dispatch by agent name). The agent must be running and waiting for calls
(phone_agent/start-agent.bat). LiveKit's address, key and secret are read from backend/.env or, if not there,
from phone_agent/.env, so they are typed only once.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from pathlib import Path

from dotenv import dotenv_values
from fastapi import APIRouter

from ..config import BACKEND_DIR, get_settings
from ..errors import ApiError

router = APIRouter(tags=["test-call"])

PHONE_AGENT_ENV = BACKEND_DIR.parent / "phone_agent" / ".env"
DEFAULT_AGENT_NAME = "smenx-answerer"
TOKEN_TTL_S = 2 * 60 * 60


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_jwt(claims: dict, secret: str) -> str:
    """HS256 JWT, as LiveKit's own token library makes it."""
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(claims, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), f"{header}.{body}".encode("ascii"), hashlib.sha256).digest()
    return f"{header}.{body}.{_b64(sig)}"


def livekit_config(agent_env: Path = PHONE_AGENT_ENV) -> dict:
    s = get_settings()
    agent = {k: (v or "").strip() for k, v in dotenv_values(agent_env).items()} if agent_env.exists() else {}
    return {
        "url": s.livekit_url or agent.get("LIVEKIT_URL", ""),
        "key": s.livekit_api_key or agent.get("LIVEKIT_API_KEY", ""),
        "secret": s.livekit_api_secret or agent.get("LIVEKIT_API_SECRET", ""),
        "agent_name": agent.get("AGENT_NAME") or DEFAULT_AGENT_NAME,
    }


def make_test_token(cfg: dict, *, now: float | None = None) -> dict:
    now = int(now if now is not None else time.time())
    room = f"smenx-test-{time.strftime('%Y%m%d-%H%M%S', time.localtime(now))}-{secrets.token_hex(3)}"
    identity = f"web-test-{secrets.token_hex(4)}"
    claims = {
        "iss": cfg["key"],
        "sub": identity,
        "nbf": now - 10,
        "exp": now + TOKEN_TTL_S,
        "name": "Web test",
        "video": {"roomJoin": True, "room": room, "canPublish": True, "canSubscribe": True, "canPublishData": True},
        # the agent sees this and saves the call as "Web test", and sends the live lines to the page
        "attributes": {"smenx.test": "web"},
        # the room is new: LiveKit sends the phone agent into it as soon as the browser joins
        "roomConfig": {"agents": [{"agentName": cfg["agent_name"]}]},
    }
    return {"url": cfg["url"], "token": make_jwt(claims, cfg["secret"]), "room": room, "agent_name": cfg["agent_name"]}


@router.post("/test-call/token")
def create_test_token():
    cfg = livekit_config()
    missing = [n for n, k in (("LIVEKIT_URL", "url"), ("LIVEKIT_API_KEY", "key"), ("LIVEKIT_API_SECRET", "secret")) if not cfg[k]]
    if missing:
        raise ApiError(
            400,
            "livekit_not_configured",
            f"LiveKit is not set up: put {', '.join(missing)} in phone_agent\\.env (cloud.livekit.io, Settings, API keys).",
        )
    return make_test_token(cfg)
