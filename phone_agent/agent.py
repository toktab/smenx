"""SmenX phone agent: answers phone calls in Georgian and sends each finished call to SmenX for a call note.

Pipeline: caller audio -> Deepgram Nova-3 (ka) -> Gemini Flash (+ backup models) -> ElevenLabs voice -> caller.
The voice is the same ElevenLabs voice SmenX uses (Answerer settings), with its key from backend/.env.
Azure ka-GE is kept as a backup voice (TTS_PROVIDER=azure to use only Azure).
Calls arrive through LiveKit Cloud (free US test number, later a +995 number over SIP).

Run:
  python agent.py console   talk to it with your PC microphone (no phone, no LiveKit room)
  python agent.py dev       wait for real phone calls from LiveKit (stage B and C of the test plan),
                            and for tests from the SmenX website's Test page (browser microphone, e.g. a phone)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import dotenv_values, load_dotenv
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, StopResponse, cli
from livekit.agents import llm as lk_llm
from livekit.agents import stt as lk_stt
from livekit.agents import tts as lk_tts
from livekit.agents.beta.tools import EndCallTool
from livekit.agents.voice import room_io
from livekit.agents.voice.recorder_io import RecorderIO
import livekit.agents.voice.recorder_io.recorder_io as _recorder_mod
from livekit.plugins import azure, deepgram, elevenlabs, google, openai, silero

from echo_guard import EchoGuard
from georgian_numbers import read_spoken_numbers, speak_numbers_georgian
from live_feed import LiveFeed, is_web_test
from number_capture import ASK_AGAIN, ASK_WHOLE, WHERE_WRONG, NumberCapture
from noise_filter import MODES as NOISE_MODES
from noise_filter import NoiseFilterInput, clean_setting, krisp_options
from number_moments import NumberMoments
from ready_audio import ReadyAudio, play
from relevance_checker import RelevanceChecker, Verdict
from turn_timing import TimingLog, model_of, timing_of
from word_fixer import WordFixer, clean_terms

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")
# Reuse the keys SmenX already has (Gemini, ElevenLabs, Groq), so each is typed only once.
_backend_env = dotenv_values(HERE.parent / "backend" / ".env")

log = logging.getLogger("smenx-phone")


class _FlushingAv:
    """The recorder writes the file in 32 KB blocks (about 8 s of audio). Writing every packet at once
    keeps the file on disk up to date, so a closed window loses only the last 2-3 seconds."""

    def __init__(self, av_mod) -> None:
        self._av = av_mod

    def __getattr__(self, name):
        return getattr(self._av, name)

    def open(self, *args, **kw):
        if kw.get("mode") == "w":
            kw["options"] = {**(kw.get("options") or {}), "flush_packets": "1"}
        return self._av.open(*args, **kw)


_recorder_mod.av = _FlushingAv(_recorder_mod.av)


# ---- a short, readable window -------------------------------------------------------------
# start-console.bat runs with --log-level WARN: the console still prints what you and the AI say.
log.setLevel(logging.INFO)  # our own lines (call saved, AI switched...) stay visible

_HINTS = {
    "billing_no_api_budget_configured": "Mistral: open console.mistral.ai, Billing, and choose the free Experiment plan",
    "RESOURCE_EXHAUSTED": "Gemini free limit reached for this minute",
    "high demand": "Gemini is busy right now",
}


class _ShortErrors(logging.Filter):
    """One line per problem instead of a 60-line traceback; known harmless noise is dropped."""

    _drop = ("event loop blocked", "sampled the blocked event loop", "ignoring elevenlabs text-to-dialogue")

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if any(d in msg for d in self._drop):
            return False
        if record.exc_info and record.exc_info[1] is not None:
            err = record.exc_info[1]
            text = f"{err} {err.__cause__ or ''}"
            hint = next((h for k, h in _HINTS.items() if k in text), None)
            short = hint or (str(err).split("\n")[0][:200] or err.__class__.__name__)
            llm_name = getattr(record, "llm", None)
            record.msg = f"{msg}{f' ({llm_name})' if llm_name else ''}: {short}"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
        return True


LOG_DIR = HERE / "logs"


def _setup_log_file() -> None:
    """Everything, with full error details, goes to logs\\agent.log (5 files of 5 MB, oldest dropped).
    The window gets the short version: the file handler comes first, so it sees each record before
    the window's filter shortens it."""
    from logging.handlers import RotatingFileHandler

    LOG_DIR.mkdir(exist_ok=True)
    fh = RotatingFileHandler(LOG_DIR / "agent.log", maxBytes=5 * 1024 * 1024, backupCount=4, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(fh)
    root.setLevel(logging.DEBUG)
    for name in ("livekit", "livekit.agents", "livekit.plugins", "smenx-phone"):
        lg = logging.getLogger(name)
        if lg.level in (logging.NOTSET,) or lg.level > logging.DEBUG:
            lg.setLevel(logging.DEBUG)
    log.setLevel(logging.DEBUG)

    from livekit.agents.cli import _legacy

    original = _legacy._configure_logger

    def configure(c, log_level) -> None:
        original(c, log_level)
        level = logging.getLevelName(log_level) if isinstance(log_level, str) else log_level
        if not isinstance(level, int):
            level = logging.WARNING
        root.setLevel(logging.DEBUG)  # the file wants everything; the window keeps its own level
        for h in root.handlers:
            if h is not fh:
                h.setLevel(min(level, logging.INFO))
                h.addFilter(_ShortErrors())
                h.addFilter(_OurInfo(level))

    _legacy._configure_logger = configure
    log.debug("log file: %s", fh.baseFilename)


class _OurInfo(logging.Filter):
    """With --log-level WARN the window still shows our own short INFO lines (call saved, AI switched)."""

    def __init__(self, level: int) -> None:
        super().__init__()
        self.level = level

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno >= self.level or (record.name == "smenx-phone" and record.levelno >= logging.INFO)


def _quiet_console_shutdown() -> None:
    """Closing the console makes the sound card call into a finished program; ignore that instead of
    printing pages of 'Event loop is closed' and a Windows error box."""
    try:
        from livekit.agents.cli import _legacy
    except Exception:  # noqa: BLE001
        return

    def guard(fn, is_output: bool):
        def wrapper(self, data, *args):
            try:
                return fn(self, data, *args)
            except RuntimeError:
                if is_output:
                    data[:] = 0
        return wrapper

    console = getattr(_legacy, "AgentsConsole", None)
    for name, is_output in (("_sd_input_callback", False), ("_sd_output_callback", True)):
        if console is not None and hasattr(console, name):
            setattr(console, name, guard(getattr(console, name), is_output))

    old_hook = threading.excepthook

    def hook(args) -> None:
        if issubclass(args.exc_type, KeyboardInterrupt):  # Ctrl+C seen by the key-reader thread
            return
        old_hook(args)

    threading.excepthook = hook


_quiet_console_shutdown()


def env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or "").strip() or default


def backend_env(name: str) -> str:
    v = (_backend_env.get(name) or "").strip()
    return "" if v == "your_key_here" else v


AGENT_NAME = env("AGENT_NAME", "smenx-answerer")
SMENX_URL = env("SMENX_URL", "http://127.0.0.1:8000").rstrip("/")
SMENX_TOKEN = env("SMENX_AGENT_TOKEN")
# The AI that answers. LLM_PROVIDER goes first; Gemini and Groq (when they have a key) are backups,
# used at once when the first one is busy (503), out of free quota (429) or slower than LLM_TIMEOUT_S.
# Mistral is used only when LLM_PROVIDER=mistral (it needs a paid or Experiment plan).
LLM_PROVIDER = env("LLM_PROVIDER", "gemini").lower()  # gemini | groq | mistral
LLM_TIMEOUT_S = float(env("LLM_TIMEOUT_S", "4"))  # longest wait for one AI request as a whole
# no first word from an AI within this many seconds: the next AI answers (a stalled Gemini used to mean 5 s of silence)
LLM_FIRST_TOKEN_S = float(env("LLM_FIRST_TOKEN_S", "1.8"))
GEMINI_THINKING = env("GEMINI_THINKING", "minimal").lower()  # minimal | low | medium | high | off (= Google's default)
GROQ_REASONING = env("GROQ_REASONING", "low").lower()  # gpt-oss on Groq: low | medium | high
GEMINI_KEY = env("GOOGLE_API_KEY") or backend_env("GEMINI_API_KEY")
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-3.5-flash-lite")
# a second Gemini before Groq: Gemini often stalls for a few seconds on one model, and Groq's gpt-oss speaks
# poor Georgian (20 Dec web test: made-up number, "[END_CALL]" said aloud, lists). "-" = no Gemini backup.
GEMINI_BACKUP_MODELS = [m.strip() for m in env("GEMINI_BACKUP_MODELS", "gemini-3.1-flash-lite").split(",")
                        if m.strip() and m.strip() != "-"]
MISTRAL_KEY = env("MISTRAL_API_KEY") or backend_env("MISTRAL_API_KEY")
MISTRAL_MODEL = env("MISTRAL_MODEL", "mistral-medium-latest")
GROQ_KEY = env("GROQ_API_KEY") or backend_env("GROQ_API_KEY")
GROQ_MODEL = env("GROQ_MODEL", "openai/gpt-oss-120b")

# Voice: same as SmenX (backend/app/services/tts.py). The voice picked in SmenX Answerer settings wins.
TTS_PROVIDER = env("TTS_PROVIDER", "elevenlabs").lower()  # elevenlabs | azure
ELEVEN_KEY = env("ELEVENLABS_API_KEY") or backend_env("ELEVENLABS_API_KEY")
ELEVEN_VOICE = env("ELEVENLABS_VOICE_ID")  # empty = SmenX's voice
ELEVEN_DEFAULT_VOICE = "EXAVITQu4vr4xnSDxMaL"  # "Sarah", SmenX's default
ELEVEN_MODEL = env("ELEVENLABS_TTS_MODEL", "eleven_v4_turbo")  # fast (about 150 ms) and speaks Georgian
TTS_VOICE = env("AZURE_TTS_VOICE", "ka-GE-EkaNeural")  # backup voice; or ka-GE-GiorgiNeural (male)
STT_LANGUAGE = env("STT_LANGUAGE", "ka")
STT_NUMERALS = env("STT_NUMERALS", "0") in ("1", "true", "yes")  # experiment: Deepgram writes numbers as digits
ENDPOINT_DELAY_S = float(env("ENDPOINT_DELAY_S", "1.0"))  # pause that ends the caller's turn (0.8 cut callers off)
# The AI stops talking only for real speech: at least this long and this many words. A phone's own speaker
# (the AI's voice coming back into the microphone) or a short noise used to cut the AI off mid-sentence.
INTERRUPT_MIN_S = float(env("INTERRUPT_MIN_S", "0.8"))
INTERRUPT_MIN_WORDS = int(env("INTERRUPT_MIN_WORDS", "2"))
NUMBER_DELAY_S = float(env("NUMBER_DELAY_S", "1.6"))  # ... while the caller is dictating a phone number
NUMBER_WAIT_S = float(env("NUMBER_WAIT_S", "2.5"))  # quiet this long in the middle of a number: the AI answers
RECORD_CALLS = env("RECORD_CALLS", "1") not in ("0", "false", "no")  # record both sides of every call
# Misheard words: the business words are given to the speech recognition, and a small fast AI fixes
# words that don't fit while the caller talks (see word_fixer.py). Turn off with WORD_FIXER=0.
WORD_FIXER = env("WORD_FIXER", "1") not in ("0", "false", "no")
FIXER_MODEL = env("FIXER_MODEL", "openai/gpt-oss-20b")  # on Groq: its own free quota, separate from the answering AI
FIX_WAIT_S = float(env("FIX_WAIT_S", "0.25"))  # the answering AI waits at most this long for a fix
# Noise: a second small fast AI decides if each finished piece of the caller's speech was really said to the AI
# (not a TV, background talk or a misheard phrase). Noise gets no reply and stays out of the call note, but is
# kept in the saved text marked "ignored". Numbers and yes/no always count. See relevance_checker.py.
RELEVANCE_CHECK = env("RELEVANCE_CHECK", "1") not in ("0", "false", "no")
CHECKER_PROVIDER = env("CHECKER_PROVIDER", "groq").lower()  # groq | gemini (the other one is the backup)
CHECKER_MODEL = env("CHECKER_MODEL", "openai/gpt-oss-20b")  # on Groq
CHECKER_GEMINI_MODEL = env("CHECKER_GEMINI_MODEL", GEMINI_MODEL)
CHECK_WAIT_S = float(env("CHECK_WAIT_S", "0.6"))  # the answering AI waits at most this long for the verdict
CHECK_MIN_CONFIDENCE = float(env("CHECK_MIN_CONFIDENCE", "0.75"))  # drop a line only when this sure
STT_KEYTERMS_AUTO = env("STT_KEYTERMS_AUTO", "1") not in ("0", "false", "no")
STT_KEYTERMS = [t.strip() for t in env("STT_KEYTERMS").split(",") if t.strip()]  # your own extra words
# the greeting and the fixed number lines are said from audio made once (ready_audio.py). 0 = always the voice service
# Noise filter (wind, street, fan): set on the website, Settings, Phone answerer. NOISE_FILTER here overrides it
# (off | on | auto). Auto turns the filter on when the background is louder than NOISE_AUTO_ON_DB and off
# when it is quieter than NOISE_AUTO_OFF_DB (dBFS; the Test page's console shows the measured level).
NOISE_FILTER = env("NOISE_FILTER").lower()
NOISE_AUTO_ON_DB = float(env("NOISE_AUTO_ON_DB", "-52"))
NOISE_AUTO_OFF_DB = float(env("NOISE_AUTO_OFF_DB", "-58"))
# Echo guard: while the AI talks, words that are only its own voice coming back into the microphone (laptop
# speakers, no headphones) are dropped, so it does not stop itself or answer its own words. The caller's
# own words still interrupt it. ECHO_TAIL_S: how long after the AI stops its echo can still arrive.
ECHO_GUARD = env("ECHO_GUARD", "1") not in ("0", "false", "no")
ECHO_TAIL_S = float(env("ECHO_TAIL_S", "1.5"))
READY_AUDIO = env("READY_AUDIO", "1") not in ("0", "false", "no")
READY_AUDIO_DIR = HERE / "ready_audio"

DEFAULT_GREETING = (
    "გამარჯობა! თქვენ ესაუბრებით ხელოვნური ინტელექტის ასისტენტს. "
    "საუბარი მუშავდება და ინიშნება, რომ თქვენი მოთხოვნა სწორად გადავცეთ. რით შემიძლია დაგეხმაროთ?"
)
DEFAULT_CLOSING = "გმადლობთ დარეკვისთვის, ნახვამდის!"

INSTRUCTIONS = """You are the phone assistant of a business. The staff could not answer this call, so you answer it.
Speak Georgian only, polite and formal (თქვენ form), but SHORT: one sentence per turn, two at most, about 15 words.
Say only what is needed. No small talk, no lists, no emoji, no markdown, no links.
Never write brackets, tool names or tags like [END_CALL]: to end the call, call the end_call tool.
Do not start with filler ("რა თქმა უნდა", "გასაგებია", "მადლობა, რომ ...", "კარგი კითხვაა"). Do not repeat what the caller
just said, except a phone number and the summary at the end.

ONE QUESTION PER TURN (most important rule): every reply asks exactly ONE thing and ends with that single question.
Never put two questions, or a list of things to say, in one reply. Wrong: "გთხოვთ მითხრათ სახელი, რა გაწუხებთ და რომელი
დღე გაწყობთ?" Right: ask "როგორ გქვიათ?", wait for the answer, then the next question in the next turn.
Day and hour are two separate questions: first "რომელ დღეს გაწყობთ?", then "რომელ საათზე?".
Skip a question the caller already answered (if they said the day and the hour together, do not ask them again).
This also holds when the business info below lists several things to ask: ask them one by one, never together.
Good examples: "როგორ გქვიათ?" / "რომელ დღეს გაწყობთ?" / "ამის შესახებ ინფორმაცია არ მაქვს, თანამშრომელი დაგიკავშირდებათ."

The caller's words come from speech recognition and can contain a misheard word. If a word does not fit,
understand it from the context and the business info (for example "ყელი" in a dental clinic is likely "კბილი").
Ask again only if it really matters and is unclear (a name, a day, a time).
Times, dates and prices: write them in Georgian words (თხუთმეტი საათი და ოცდაათი წუთი; ორმოცდაათი ლარი).
Georgian clock talk: "ოთხის ნახევარზე" = 3:30 (half of the NEXT hour), "ხუთს აკლია ათი" = 4:50, "თორმეტზე" = 12:00,
"დილის ათზე" = 10:00, "საღამოს შვიდზე" = 19:00. If AM/PM is unclear for a business hour, pick the one the business is open.

PHONE NUMBERS (these rules replace anything about phone numbers in the business info below):
{number_rules}
- A caller's line can end with a [System note ...]: it comes from the system, not from the caller. Follow it.

What you can do:
1. Answer questions using ONLY the business info below. Never invent prices, services, hours or addresses.
   If the answer is not there, say in one sentence that a staff member will call back about it.
2. Appointment requests: you cannot book directly yet. Collect, one question per turn and in this order:
   the client's name, the service (e.g. consultation), the day, the hour, the phone number.
   Say the staff will confirm by calling back.
3. Messages / callback: nobody can answer right now; ask, one per turn, the name, the reason, a good time to call
   and the phone number. Promise a call back as soon as possible.
4. Before ending, repeat in one sentence what you will pass on ({summary_items}), then say goodbye
   with the closing line and call the end_call tool.
The caller's number from the phone network is: {caller}. If it is known, ask "ამ ნომერზე დაგიკავშირდეთ?"
instead of asking them to dictate it.

Closing line: {closing}

BUSINESS INFO:
{business}"""


# Default: the number is never said back (it is checked from the recording after the call, on the website).
NUMBER_READBACK = env("NUMBER_READBACK", "0") in ("1", "true", "yes")
NUMBER_RULES_QUIET = """- Never say the caller's phone number back to them, not even in the final summary. Never ask them to confirm,
  repeat or spell it. The system saves it and checks it from the recording after the call. After they give it,
  go straight on with the next question."""
NUMBER_RULES_READBACK = """- The system reads a dictated number back to the caller by itself and waits for their yes. You do not need to.
- When you do write a phone number, write it in DIGITS, in the groups the caller used, for example 599 96 10 96
  (or 599 333 333). Never in words. The voice says the first three digits one by one, then the groups.
- If you must ask about a number, keep it to a few words, for example "599 96 10 96, სწორად გავიგე?"
  or "ბოდიში, სად შევცდი?". Never ask the caller to say it digit by digit.
- Once the caller has confirmed a number, never repeat it or ask for it again (only in the final summary)."""


async def fetch_profile() -> dict:
    """Business info, greeting and closing from SmenX (Answerer settings). Empty if SmenX is not running."""
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{SMENX_URL}/api/answerer/profile")
            r.raise_for_status()
            return r.json()
    except Exception as e:  # noqa: BLE001
        log.warning("Could not load the business profile from SmenX (%s). Is SmenX running?", e)
        return {}


async def fetch_noise_setting() -> dict:
    """Noise filter mode from SmenX (off | on | auto, and whether to use Krisp). Default auto if SmenX is down."""
    raw: dict = {}
    try:
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{SMENX_URL}/api/answerer/noise")
            r.raise_for_status()
            raw = r.json()
    except Exception as e:  # noqa: BLE001
        log.debug("Could not load the noise filter setting from SmenX (%s)", e)
    if NOISE_FILTER in NOISE_MODES:
        raw = {**raw, "mode": NOISE_FILTER}
    return clean_setting(raw)


UNSENT = HERE / "unsent_calls"  # calls not (fully) in SmenX yet: sent automatically later
RECORDINGS = HERE / "recordings"  # the recording of a call until SmenX has it
SYNC_EVERY_S = 3  # while a call goes on, send the newest text to SmenX this often
AUDIO_EVERY_S = 15  # ... and the recording so far this often
_bg_tasks: set[asyncio.Task] = set()


def _bg(coro) -> None:
    t = asyncio.create_task(coro)
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)


def _why(e: Exception) -> str:
    if isinstance(e, httpx.HTTPStatusError):
        try:
            return f"{e.response.status_code}: {e.response.json()['error']['message']}"
        except Exception:  # noqa: BLE001
            return f"{e.response.status_code}: {e.response.text[:200]}"
    return str(e) or e.__class__.__name__


def _headers() -> dict:
    return {"X-Agent-Token": SMENX_TOKEN} if SMENX_TOKEN else {}


def _write_json(path: Path, data: dict) -> None:
    """Atomic: a window closed mid-write never leaves a broken file."""
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


async def upload_call(c: httpx.AsyncClient, data: dict, *, final: bool, with_audio: bool = True) -> None:
    """Creates or updates the call in SmenX (data["smenx_id"] is set the first time), then its recording."""
    body = {k: data.get(k) for k in ("caller_number", "dialed_number", "started_at", "ended_at", "transcript")}
    body["live"] = not final
    body["numbers"] = data.get("numbers") or []  # moments where the caller said a phone number
    audio = RECORDINGS / data["audio_file"] if data.get("audio_file") else None
    send_audio = with_audio and audio is not None and audio.exists() and audio.stat().st_size > 0
    # the finished recording comes right after: SmenX re-transcribes it with Scribe, then writes the call note
    body["audio_follows"] = final and send_audio
    if data.get("smenx_id") is None:
        r = await c.post(f"{SMENX_URL}/api/calls", json=body, headers=_headers())
        r.raise_for_status()
        data["smenx_id"] = r.json()["id"]
    else:
        r = await c.put(f"{SMENX_URL}/api/calls/{data['smenx_id']}", json=body, headers=_headers())
        if r.status_code == 404:  # deleted in SmenX meanwhile: save it as a new call
            data["smenx_id"] = None
            return await upload_call(c, data, final=final, with_audio=with_audio)
        r.raise_for_status()
    if send_audio:
        r = await c.put(
            f"{SMENX_URL}/api/calls/{data['smenx_id']}/audio",
            content=audio.read_bytes(),
            headers={**_headers(), "Content-Type": "audio/ogg"},
            timeout=120,
        )
        r.raise_for_status()


async def send_leftovers() -> None:
    """Calls that did not fully reach SmenX (SmenX was off, or the window was closed mid-call)."""
    if not UNSENT.exists():
        return
    async with httpx.AsyncClient(timeout=20) as c:
        for f in sorted(UNSENT.glob("*.json")):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001
                continue  # being written right now or broken: try again next time
            if f.name.startswith("live-") and data.get("key") in _active_calls:
                continue  # a call that is going on now
            try:
                if f.name.startswith("call-"):  # old format: whole call, no recording
                    r = await c.post(f"{SMENX_URL}/api/calls", json=data, headers=_headers())
                    r.raise_for_status()
                else:
                    await upload_call(c, data, final=True)
                    _write_json(f, data)
                    (RECORDINGS / data.get("audio_file", "-")).unlink(missing_ok=True)
                f.unlink()
                log.info("Earlier call %s sent to SmenX", f.name)
            except Exception as e:  # noqa: BLE001
                log.warning("Earlier call %s not sent yet (%s)", f.name, _why(e))
                return


_active_calls: set[str] = set()


class CallLog:
    """The call as it happens: written to disk at once and sent to SmenX every few seconds, so a closed
    window or a crash loses nothing. The recording is one stereo file: client left, AI right."""

    def __init__(self, base: dict) -> None:
        self.key = f"{datetime.now():%Y%m%d-%H%M%S}"
        _active_calls.add(self.key)
        self.journal = UNSENT / f"live-{self.key}.json"
        self.data = {**base, "key": self.key, "smenx_id": None, "audio_file": f"call-{self.key}.ogg", "transcript": []}
        self.audio_path = RECORDINGS / self.data["audio_file"]
        RECORDINGS.mkdir(exist_ok=True)
        self.t0: float | None = None  # wall time where the recording starts
        self.session: AgentSession | None = None
        self.ai_now, self.ai_now_at = "", None  # what the AI is saying right now
        self.client_final: list[str] = []  # heard, not yet a finished turn
        self.client_now, self.client_now_at = "", None
        self.dirty = True
        self.closed = False
        self.fixer: WordFixer | None = None
        self.checker: RelevanceChecker | None = None
        self.ignored: list[dict] = []  # caller's lines the checker found were not said to the AI
        self.final_turns: list[dict] | None = None
        self.user_raw: dict[str, str] = {}  # caller's turn id -> what speech recognition heard
        self.numbers = NumberMoments()  # where in the recording the caller said a phone number
        self.timing = TimingLog(self.key, LOG_DIR / "timings.csv")  # how long each reply took
        self.ready_audio_said = False  # the AI line now being added was played from ready audio
        self.noise_filter = None  # NoiseFilterInput, for the log at the end
        self.echo: EchoGuard | None = None  # drops the AI's own voice heard back by the microphone
        self.feed = LiveFeed()  # live lines for the website's Test page (sends nothing unless it is a web test)
        self._lock = asyncio.Lock()
        self._sent_ok = True
        self._last_audio = 0.0
        # one connection for the whole call: making a new one every 3 s briefly freezes the voice
        self._http = httpx.AsyncClient(timeout=10)

    def rel(self, t: float | None) -> float | None:
        if t is None or self.t0 is None:
            return None
        return round(max(0.0, t - self.t0), 2)

    def transcript(self) -> list[dict]:
        turns = []
        for item in self.session.history.items if self.session else []:
            role = getattr(item, "role", None)
            if role not in ("user", "assistant"):
                continue
            text = (item.text_content or "").strip()
            if not text:
                continue
            m = getattr(item, "metrics", None) or {}
            turn = {"role": "client" if role == "user" else "ai", "text": text}
            raw = self.user_raw.get(getattr(item, "id", ""))
            if raw is not None:
                shown = self.fixer.apply(raw) if self.fixer else text  # fixes that arrived late count too
                turn["text"] = shown
                if shown != raw:
                    turn["heard"] = raw
            start, end = self.rel(m.get("started_speaking_at")), self.rel(m.get("stopped_speaking_at"))
            if start is None:
                start = self.rel(getattr(item, "created_at", None))
            if start is not None:
                turn["start"] = start
            if end is not None and (start is None or end >= start):
                turn["end"] = end
            if getattr(item, "interrupted", False):
                turn["interrupted"] = True
            timing = timing_of(turn["role"], m)
            if timing:
                turn["timing"] = timing
            turns.append(turn)
        turns += [dict(t) for t in self.ignored]
        # still being said: saved too, so a closed window keeps it
        client_now = " ".join([*self.client_final, self.client_now]).strip()
        if client_now:
            turn = {"role": "client", "text": client_now, "partial": True, **({"start": self.rel(self.client_now_at)} if self.client_now_at else {})}
            if self.fixer:
                shown = self.fixer.apply(client_now)
                if shown != client_now:
                    turn["text"], turn["heard"] = shown, client_now
            turns.append(turn)
        if self.ai_now.strip():
            turns.append({"role": "ai", "text": self.ai_now.strip(), "partial": True, **({"start": self.rel(self.ai_now_at)} if self.ai_now_at else {})})
        turns.sort(key=lambda t: t.get("start", float("inf")))
        return turns

    def snapshot(self) -> dict:
        self.data["transcript"] = self.final_turns or self.transcript()
        self.data["numbers"] = self.numbers.moments(self.t0)
        self.data["ended_at"] = datetime.now(timezone.utc).isoformat()
        return self.data

    async def sync(self, *, final: bool = False) -> None:
        async with self._lock:
            data = self.snapshot()
            _write_json(self.journal, data)  # on disk first: survives anything
            now = time.monotonic()
            with_audio = final or now - self._last_audio >= AUDIO_EVERY_S
            try:
                had_id = data.get("smenx_id")
                await upload_call(self._http, data, final=final, with_audio=with_audio)
                if data.get("smenx_id") != had_id:
                    self.feed.call(data["smenx_id"])  # the Test page links to the call in SmenX
                if with_audio:
                    self._last_audio = now
                _write_json(self.journal, data)  # keeps smenx_id
                if not self._sent_ok:
                    log.info("SmenX reachable again")
                self._sent_ok = True
                if final:
                    self.journal.unlink(missing_ok=True)
                    self.audio_path.unlink(missing_ok=True)  # SmenX has it now
                    log.info("Call saved in SmenX (id %s)", data["smenx_id"])
            except Exception as e:  # noqa: BLE001
                if self._sent_ok or final:
                    log.warning("Could not send the call to SmenX (%s). It is kept in %s and sent later.", _why(e), self.journal.name)
                self._sent_ok = False

    async def run(self) -> None:
        """While the call goes on: send changes every SYNC_EVERY_S, the recording every AUDIO_EVERY_S."""
        while not self.closed:
            await asyncio.sleep(SYNC_EVERY_S)
            if self.closed:
                break
            if self.dirty or time.monotonic() - self._last_audio >= AUDIO_EVERY_S:
                self.dirty = False
                await self.sync()

    def watch(self, session: AgentSession) -> None:
        self.session = session

        @session.on("conversation_item_added")
        def _item(ev) -> None:
            role = getattr(ev.item, "role", None)
            if role in ("user", "assistant"):
                for helper in (self.fixer, self.checker):
                    if helper:
                        helper.context("ai" if role == "assistant" else "client", ev.item.text_content or "")
            if role == "assistant":
                self.ai_now, self.ai_now_at = "", None
                self.numbers.ai_said(ev.item.text_content or "")
                self.feed.ai(ev.item.text_content or "")
            elif role == "user":
                self.client_final, self.client_now, self.client_now_at = [], "", None
            try:
                m = getattr(ev.item, "metrics", None) or {}
                if role == "assistant":
                    ready, self.ready_audio_said = self.ready_audio_said, False
                    self.timing.ai(timing_of("ai", m), model_of(m), ready_audio=ready)
                elif role == "user":
                    self.timing.client(timing_of("client", m))
            except Exception:  # noqa: BLE001  timings never break the call
                log.debug("could not note the reply timing", exc_info=True)
            self.dirty = True

        @session.on("user_input_transcribed")
        def _heard(ev) -> None:
            if self.client_now_at is None:
                self.client_now_at = time.time()
            if ev.is_final:
                self.client_final.append(ev.transcript)
                if self.fixer:
                    self.fixer.heard(ev.transcript)  # fixed in the background while they keep talking
                if self.checker:
                    self.checker.heard(" ".join(self.client_final))  # checked in the background too
                self.client_now = ""
            else:
                self.client_now = ev.transcript
            self.feed.heard(ev.transcript, ev.is_final)
            self.dirty = True

        @session.on("agent_state_changed")
        def _agent_state(ev) -> None:
            self.feed.state("ai", ev.new_state)
            if self.echo is not None:
                self.echo.ai_state(ev.new_state == "speaking")

        @session.on("user_state_changed")
        def _user_state(ev) -> None:
            self.feed.state("client", ev.new_state)
            if self.echo is not None and ev.new_state == "speaking":
                self.echo.user_speaking()

    def ai_said(self, piece: str) -> None:
        if self.ai_now_at is None:
            self.ai_now_at = time.time()
        self.ai_now += piece
        self.dirty = True

    def fixed(self) -> None:
        self.dirty = True

    def ignore(self, text: str, reason: str) -> None:
        """The caller's turn was noise: no reply, but it stays in the saved text, marked."""
        turn = {"role": "client", "text": text, "ignored": True}
        if reason:
            turn["ignore_reason"] = reason[:200]
        start, end = self.rel(self.client_now_at), self.rel(time.time())
        if start is not None:
            turn["start"] = start
            if end is not None and end >= start:
                turn["end"] = end
        self.ignored.append(turn)
        self.client_final, self.client_now, self.client_now_at = [], "", None
        self.dirty = True

    async def finish(self) -> None:
        self.closed = True
        summary = self.timing.summary()
        if summary:
            log.info(summary)
        if self.fixer:
            try:  # one last look at the whole call, for the saved text and the call note
                turns = self.transcript()
                cleaned = await self.fixer.cleanup(turns)
                if cleaned != turns:
                    self.final_turns = cleaned
            except Exception:  # noqa: BLE001
                log.debug("final word cleanup failed", exc_info=True)
            await self.fixer.aclose()
        if self.checker:
            await self.checker.aclose()
        await self.sync(final=True)
        _active_calls.discard(self.key)
        await self._http.aclose()


class PhoneAgent(Agent):
    """Also notes what the AI is saying while it says it (kept even if the call is cut mid-sentence)."""

    def __init__(self, call_log: CallLog, ready: ReadyAudio | None = None, **kw) -> None:
        super().__init__(**kw)
        self.call_log = call_log
        self.ready = ready  # fixed lines as audio made once
        self._ready_line: str | None = None  # the fixed line llm_node just gave, to play from ready audio
        self.numbers = NumberCapture(readback=NUMBER_READBACK)
        self._wait: asyncio.Task | None = None
        self._say_next: str | None = None  # a fixed short line (number read-back) said instead of asking the AI

    async def on_enter(self) -> None:
        @self.session.on("user_input_transcribed")
        def _talking(ev) -> None:  # the caller goes on: wait for them again before answering the half number
            if self._wait is not None and (ev.transcript or "").strip():
                self._wait.cancel()
                self._wait = asyncio.create_task(self._answer_after_quiet())

        @self.session.on("conversation_item_added")
        def _ai(ev) -> None:
            if getattr(ev.item, "role", None) == "assistant":
                self.numbers.ai_said(ev.item.text_content or "")

    def _slow_endpointing(self, on: bool) -> None:
        try:
            self.session.update_options(endpointing_opts={"min_delay": NUMBER_DELAY_S if on else ENDPOINT_DELAY_S})
        except Exception:  # noqa: BLE001
            log.debug("could not change the end-of-turn pause", exc_info=True)

    async def _answer_after_quiet(self) -> None:
        """The caller stopped in the middle of a number: the AI says what it caught and asks for the rest."""
        await asyncio.sleep(NUMBER_WAIT_S)
        self._wait = None
        turn = self.numbers.silence()
        if turn is None:
            return
        self._slow_endpointing(False)
        msg = lk_llm.ChatMessage(role="user", content=[turn.for_ai or turn.said])
        self.call_log.user_raw[msg.id] = turn.said
        if turn.say:
            self._say_next = turn.say
            log.info("Number so far %r, agent says %r", turn.said, turn.say)
        else:
            log.info("Number so far %r, given to the AI as %r", turn.said, turn.for_ai)
        self.session.generate_reply(user_input=msg)

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        """The caller finished: give the answering AI the fixed words if they are ready in time,
        and a dictated phone number as clean digits (or wait if the number is not finished yet)."""
        self._say_next = None  # a read-back that was never said (the caller talked over it) is dropped
        fixer, checker = self.call_log.fixer, self.call_log.checker
        raw = (new_message.text_content or "").strip()
        if not raw:
            return

        async def fix() -> str:
            try:
                return await fixer.fix_turn(raw) if fixer is not None else raw
            except Exception:  # noqa: BLE001
                return raw

        async def check() -> Verdict:
            # in the middle of a number (or its read-back) every word counts
            number_talk = bool(self._wait is not None or self.numbers.pending or self.numbers.partial
                               or self.numbers.held or self.numbers.number_talk)
            try:
                return await checker.verdict(raw, number_talk=number_talk) if checker is not None else Verdict(True)
            except Exception:  # noqa: BLE001
                return Verdict(True, "checker failed", by="error")

        fixed, verdict = await asyncio.gather(fix(), check())  # side by side: the slower one sets the wait
        if not verdict.relevant:
            log.info("Not said to the AI (%s, %.2f), no reply: %r", verdict.reason, verdict.confidence or 0, raw)
            self.call_log.ignore(raw, verdict.reason)
            self.call_log.feed.turn(raw, "ignored", reason=verdict.reason, by=verdict.by, confidence=verdict.confidence)
            raise StopResponse()
        if self._wait is not None:
            self._wait.cancel()
            self._wait = None
        turn = self.numbers.turn(fixed)
        if turn.hold:  # half a number: say nothing, listen a little longer for the rest
            log.info("Number not finished yet, waiting for the rest: %r", turn.said)
            self.call_log.feed.turn(raw, "number", text=turn.said)
            self._slow_endpointing(True)
            self._wait = asyncio.create_task(self._answer_after_quiet())
            raise StopResponse()
        self._slow_endpointing(False)
        self.call_log.user_raw[new_message.id] = turn.said if turn.said != fixed else raw
        self.call_log.feed.turn(raw, "related", text=turn.said if turn.said != raw else fixed,
                                reason=verdict.reason, by=verdict.by, confidence=verdict.confidence)
        if turn.say:  # the number read-back / "where was I wrong?": said as is, no AI request
            self._say_next = turn.say
            log.info("Heard %r, agent says %r", raw, turn.say)
            return
        if turn.for_ai != raw:
            new_message.content = [turn.for_ai]
            log.info("Heard %r, understood %r", raw, turn.for_ai)

    async def llm_node(self, chat_ctx, tools, model_settings):
        """A fixed line from NumberCapture is spoken as it is (exact digits, short, no AI request)."""
        if self._say_next:
            line, self._say_next = self._say_next, None
            self._ready_line = line
            yield line
            return
        self._ready_line = None
        async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
            yield chunk

    async def stt_node(self, audio, model_settings):
        """Passes speech recognition through unchanged; notes the word times of each final piece,
        so the moment a phone number was said can be marked in the recording (number_moments.py)."""
        async for ev in Agent.default.stt_node(self, audio, model_settings):
            ev = self._without_echo(ev)
            if ev is None:
                continue
            if getattr(ev, "type", None) == lk_stt.SpeechEventType.FINAL_TRANSCRIPT:
                try:
                    self.call_log.numbers.add_event(ev, self._stt_anchor(), time.time())
                    self.call_log.dirty = True
                except Exception:  # noqa: BLE001
                    log.debug("could not note the word times", exc_info=True)
            yield ev

    def _without_echo(self, ev):
        """The AI's own voice heard back is taken out of what speech recognition heard (echo_guard.py)."""
        echo = self.call_log.echo
        kind = getattr(ev, "type", None)
        if echo is None or kind not in (lk_stt.SpeechEventType.INTERIM_TRANSCRIPT,
                                        lk_stt.SpeechEventType.PREFLIGHT_TRANSCRIPT,
                                        lk_stt.SpeechEventType.FINAL_TRANSCRIPT):
            return ev
        try:
            out = echo.filter_event(ev)
        except Exception:  # noqa: BLE001
            log.debug("echo guard failed", exc_info=True)
            return ev
        if out is not ev and kind == lk_stt.SpeechEventType.FINAL_TRANSCRIPT:
            heard = ev.alternatives[0].text if ev.alternatives else ""
            if out is None:
                log.info("Echo of the AI's own voice, ignored: %r", heard)
                self.call_log.feed.echo(heard)
            else:
                log.info("Echo taken out: %r -> %r", heard, out.alternatives[0].text)
        return out

    def _stt_anchor(self) -> float | None:
        """Wall time where the speech recognition's word times count from (None: estimated instead)."""
        try:
            return self._get_activity_or_raise()._audio_recognition._input_started_at
        except Exception:  # noqa: BLE001
            return None

    async def tts_node(self, text, model_settings):
        """A fixed line that has ready audio is played from it (starts at once); anything else goes to the voice."""
        line, self._ready_line = self._ready_line, None
        frames = self.ready.get(line) if (self.ready and line) else None
        if frames is None:
            async for frame in Agent.default.tts_node(self, text, model_settings):
                yield frame
            return
        got = "".join([piece async for piece in text])
        if " ".join(got.split()) == " ".join(line.split()):
            self.call_log.ready_audio_said = True
            for frame in frames:
                yield frame
            return

        async def again():  # not the line we expected: the voice says what came
            yield got

        async for frame in Agent.default.tts_node(self, again(), model_settings):
            yield frame

    async def transcription_node(self, text, model_settings):
        self.call_log.ai_now, self.call_log.ai_now_at = "", None
        if self.call_log.echo is not None:
            self.call_log.echo.new_line()
        async for piece in Agent.default.transcription_node(self, text, model_settings):
            self.call_log.ai_said(str(piece))
            if self.call_log.echo is not None:
                self.call_log.echo.ai_text(str(piece))
            yield piece


def build_llm() -> lk_llm.LLM:
    def gemini() -> list[lk_llm.LLM]:
        if not GEMINI_KEY:
            return []
        def one(m: str) -> lk_llm.LLM:
            # Gemini thinks before its first word unless told not to: on the phone that is silence
            thinking = {}
            if GEMINI_THINKING not in ("", "off", "default") and m.startswith("gemini-"):
                thinking = {"thinking_config": {"thinking_budget": 0} if m.startswith("gemini-2")
                            else {"thinking_level": GEMINI_THINKING}}
            try:
                return google.LLM(model=m, api_key=GEMINI_KEY, temperature=0.4, max_output_tokens=300, **thinking)
            except ValueError as e:  # this model does not take the setting: use it as it is
                log.warning("Gemini %s: thinking setting not used (%s)", m, e)
                return google.LLM(model=m, api_key=GEMINI_KEY, temperature=0.4, max_output_tokens=300)

        return [one(m) for m in dict.fromkeys([GEMINI_MODEL, *GEMINI_BACKUP_MODELS])]

    def mistral() -> list[lk_llm.LLM]:
        if not MISTRAL_KEY or LLM_PROVIDER != "mistral":
            return []
        return [openai.LLM(model=MISTRAL_MODEL, api_key=MISTRAL_KEY, base_url="https://api.mistral.ai/v1", temperature=0.4)]

    def groq() -> list[lk_llm.LLM]:
        if not GROQ_KEY:
            return []
        extra = {"reasoning_effort": GROQ_REASONING} if "gpt-oss" in GROQ_MODEL and GROQ_REASONING else {}
        return [openai.LLM(model=GROQ_MODEL, api_key=GROQ_KEY, base_url="https://api.groq.com/openai/v1",
                           temperature=0.4, **extra)]

    makers = {"gemini": gemini, "groq": groq, "mistral": mistral}
    order = [LLM_PROVIDER] + [p for p in makers if p != LLM_PROVIDER] if LLM_PROVIDER in makers else list(makers)
    llms = [x for p in order for x in makers[p]()]
    if not llms:
        raise RuntimeError("No AI key: put GEMINI_API_KEY or GROQ_API_KEY in backend\\.env")
    log.info("AI answers with: %s", " -> ".join(f"{x.provider}:{x.model}" for x in llms))
    if len(llms) == 1:
        return llms[0]
    fb = lk_llm.FallbackAdapter(llms, attempt_timeout=LLM_TIMEOUT_S, first_token_timeout=LLM_FIRST_TOKEN_S or None,
                                max_retry_per_llm=0, retry_interval=0.1)

    @fb.on("llm_availability_changed")
    def _changed(ev) -> None:
        name = f"{ev.llm.provider}:{ev.llm.model}"
        if ev.available:
            log.info("%s works again", name)
        else:
            log.warning("%s is not answering, using the next AI", name)

    return fb


def build_stt(keyterms: list[str], vad) -> lk_stt.STT:
    """Deepgram, told the business words. If Deepgram refuses them, the same model without them takes over."""
    plain = deepgram.STT(model="nova-3", language=STT_LANGUAGE, numerals=STT_NUMERALS)
    if not keyterms:
        return plain
    log.info("Speech recognition listens for %d business words", len(keyterms))
    boosted = deepgram.STT(model="nova-3", language=STT_LANGUAGE, keyterm=keyterms, numerals=STT_NUMERALS)
    return lk_stt.FallbackAdapter([boosted, plain], vad=vad, attempt_timeout=10.0, max_retry_per_stt=0)


def build_tts(profile: dict) -> tuple[lk_tts.TTS, lk_tts.TTS, str]:
    """The voice for the call, the main voice alone (ready audio is made only with it, never with the backup),
    and a key naming that voice (ready audio files depend on it)."""
    azure_tts = None
    if env("AZURE_SPEECH_KEY"):
        azure_tts = azure.TTS(
            voice=TTS_VOICE,
            language="ka-GE",
            speech_key=env("AZURE_SPEECH_KEY"),
            speech_region=env("AZURE_SPEECH_REGION"),
        )
    if TTS_PROVIDER == "azure" or not ELEVEN_KEY:
        if azure_tts is None:
            raise RuntimeError("No voice: put ELEVENLABS_API_KEY in backend\\.env (or AZURE_SPEECH_KEY in phone_agent\\.env)")
        if TTS_PROVIDER != "azure":
            log.warning("No ElevenLabs key found in backend\\.env, using the Azure voice")
        return azure_tts, azure_tts, f"azure:{TTS_VOICE}"
    voice = ELEVEN_VOICE or (profile.get("voice") or "").strip() or ELEVEN_DEFAULT_VOICE
    log.info("Voice: ElevenLabs %s, model %s", voice, ELEVEN_MODEL)
    eleven = elevenlabs.TTS(voice_id=voice, model=ELEVEN_MODEL, api_key=ELEVEN_KEY)
    key = f"elevenlabs:{voice}:{ELEVEN_MODEL}"
    if azure_tts is None:
        return eleven, eleven, key
    return lk_tts.FallbackAdapter([eleven, azure_tts]), eleven, key  # ElevenLabs down or out of credits -> Azure voice


_TAG = re.compile(r"\[[A-Z_ ]{3,}\]|\[System note[^\]]*\]?")


async def drop_tags(text):
    """An AI that writes "[END_CALL]" or copies a system note into its answer: never said aloud."""
    held = ""  # a tag can come split over pieces: hold text from an open "[" until it closes
    async for piece in text:
        held += piece
        cut = held.rfind("[")
        if cut != -1 and "]" not in held[cut:] and len(held) - cut < 200:
            out, held = held[:cut], held[cut:]
        else:
            out, held = held, ""
        out = _TAG.sub("", out)
        if out:
            yield out
    if held:
        yield _TAG.sub("", held)


_SENTENCE_END = re.compile(r"[.!?…]+\s+|[.!?…]+$")
_DIGIT_RUN = re.compile(r"\d[\d\s\-]{4,}\d")


def _says_a_number(sentence: str) -> bool:
    """A phone number (6+ digits, in digits or Georgian words) in what the AI is about to say."""
    if sum(len(re.sub(r"\D", "", m)) for m in _DIGIT_RUN.findall(sentence)) >= 6:
        return True
    _, numbers = read_spoken_numbers(sentence, min_digits=6)
    return bool(numbers)


async def drop_number_readback(text):
    """NUMBER_READBACK=0: the caller's number is never said back, even when the AI writes it anyway.
    Works sentence by sentence; a sentence with a phone number in it is left out."""
    if NUMBER_READBACK:
        async for piece in text:
            yield piece
        return
    held = ""
    async for piece in text:
        held += piece
        while True:
            m = _SENTENCE_END.search(held)
            if not m or m.end() == len(held) and not held.endswith((" ", "\n")):
                break
            sentence, held = held[: m.end()], held[m.end():]
            if _says_a_number(sentence):
                log.info("Left out of the AI's reply (it read the caller's number back): %s", sentence.strip())
            else:
                yield sentence
    if held and not _says_a_number(held):
        yield held


def prewarm(proc: JobProcess) -> None:
    proc.userdata["vad"] = silero.VAD.load()


server = AgentServer(setup_fnc=prewarm)


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    started = datetime.now(timezone.utc)
    await ctx.connect()

    # Phone caller: LiveKit puts the SIP numbers on the participant's attributes.
    # Web test: the SmenX website's Test page, talking through the browser microphone (works like console mode).
    caller_number = dialed_number = None
    is_console = ctx.is_fake_job()
    web_test = False
    if not is_console:  # console mode has no phone caller
        try:
            participant = await asyncio.wait_for(ctx.wait_for_participant(), timeout=30)
            caller_number = participant.attributes.get("sip.phoneNumber") or None
            dialed_number = participant.attributes.get("sip.trunkPhoneNumber") or None
            web_test = is_web_test(participant.attributes) and not caller_number
        except asyncio.TimeoutError:
            log.info("No caller joined within 30 s")
    if web_test:
        log.info("Test from the SmenX website (browser microphone)")

    call_log = CallLog(
        {
            # console tests are marked so they are easy to spot in SmenX Calls
            "caller_number": caller_number or ("Console test" if is_console else "Web test" if web_test else None),
            "dialed_number": dialed_number,
            "started_at": started.isoformat(),
        }
    )
    profile = await fetch_profile()
    if profile:
        _bg(send_leftovers())  # SmenX is up: send calls saved earlier
    greeting = (profile.get("greeting") or "").strip() or DEFAULT_GREETING
    closing = (profile.get("closing") or "").strip() or DEFAULT_CLOSING
    business = (profile.get("business") or "").strip() or "(The owner has not filled in the business info yet.)"

    fixer = None
    if WORD_FIXER and GROQ_KEY:
        fixer = WordFixer(api_key=GROQ_KEY, model=FIXER_MODEL, business=business if profile.get("business") else "",
                          wait_s=FIX_WAIT_S, on_change=call_log.fixed)
        call_log.fixer = fixer
    keyterms = list(STT_KEYTERMS)
    if fixer and STT_KEYTERMS_AUTO and profile.get("business"):
        keyterms += await fixer.keyterms_for(profile["business"], HERE / "keyterms_cache.json")
    keyterms = clean_terms(keyterms)
    if fixer:
        fixer.keyterms = keyterms
    if RELEVANCE_CHECK:
        groq_p = ("https://api.groq.com/openai/v1", GROQ_KEY, CHECKER_MODEL)
        gemini_p = ("https://generativelanguage.googleapis.com/v1beta/openai", GEMINI_KEY, CHECKER_GEMINI_MODEL)
        providers = [p for p in ([gemini_p, groq_p] if CHECKER_PROVIDER == "gemini" else [groq_p, gemini_p]) if p[1]]
        if providers:
            call_log.checker = RelevanceChecker(providers, wait_s=CHECK_WAIT_S, min_confidence=CHECK_MIN_CONFIDENCE)
            log.info("Noise check with: %s", " -> ".join(p[2] for p in providers))

    noise = await fetch_noise_setting()
    # Krisp (LiveKit Cloud) cleans phone and website calls when the filter is On; console mode has no LiveKit room
    krisp = krisp_options() if noise["mode"] == "on" and noise["krisp"] and not is_console else None
    log.info("Noise filter: %s%s", noise["mode"], " with Krisp" if krisp else "")

    tts, main_voice, voice_key = build_tts(profile)
    ready = ReadyAudio(READY_AUDIO_DIR, voice_key) if READY_AUDIO else None
    session = AgentSession(
        vad=ctx.proc.userdata["vad"],
        stt=build_stt(keyterms, ctx.proc.userdata["vad"]),
        llm=build_llm(),
        tts=tts,
        # wait for the caller to really finish, and don't start the AI early on half-heard words:
        # every early start is one more AI request (free tiers allow only a few per minute)
        # the voice gets numbers as Georgian words (599 12 34 56, 15:30, 50₾); the saved text keeps digits
        tts_text_transforms=["filter_markdown", "filter_emoji", drop_tags, drop_number_readback, speak_numbers_georgian],
        turn_handling={
            "endpointing": {"min_delay": ENDPOINT_DELAY_S},
            "interruption": {"min_duration": INTERRUPT_MIN_S, "min_words": INTERRUPT_MIN_WORDS},
            "preemptive_generation": {"enabled": False},
        },
    )
    if web_test:
        call_log.feed = LiveFeed(ctx.room)
    if ECHO_GUARD:
        call_log.echo = EchoGuard(tail_s=ECHO_TAIL_S, min_words=max(1, INTERRUPT_MIN_WORDS))
    call_log.watch(session)
    recorder: RecorderIO | None = None

    async def on_shutdown() -> None:
        if call_log.noise_filter is not None:
            log.info("Noise filter: %s", call_log.noise_filter.summary())
        if recorder is not None:
            try:
                await recorder.aclose()  # finishes the recording file
            except Exception:  # noqa: BLE001
                log.exception("Could not finish the recording")
        await call_log.finish()

    ctx.add_shutdown_callback(on_shutdown)

    @session.on("close")
    def _session_closed(_ev) -> None:
        # the caller hung up (or the web test pressed End): save the call now, not when LiveKit closes the
        # empty room 20 seconds later (the website showed the call as still going until then)
        ctx.shutdown(reason="call ended")

    agent = PhoneAgent(
        call_log,
        ready,
        instructions=INSTRUCTIONS.format(
            caller=caller_number or "unknown", closing=closing, business=business,
            number_rules=NUMBER_RULES_READBACK if NUMBER_READBACK else NUMBER_RULES_QUIET,
            summary_items="name, request, time, number" if NUMBER_READBACK else "name, request, day and time; not the number",
        ),
        tools=[EndCallTool(end_instructions=f"Say exactly this closing line in Georgian: {closing}", ignore_on_enter=True)],
    )
    room_options = room_io.RoomOptions(
        audio_input=room_io.AudioInputOptions(noise_cancellation=krisp, auto_gain_control=True)
    ) if krisp else None
    await session.start(agent=agent, room=ctx.room, record=False,  # record=False: nothing is uploaded to LiveKit
                        **({"room_options": room_options} if room_options else {}))

    # Noise filter: before VAD and speech recognition, and before the recorder, so the recording is what the
    # AI heard. Auto mode switches it on and off by the measured background noise.
    noise_filter: NoiseFilterInput | None = None
    if session.input.audio:
        noise_filter = NoiseFilterInput(
            session.input.audio, noise["mode"], krisp=krisp is not None,
            on_db=NOISE_AUTO_ON_DB, off_db=NOISE_AUTO_OFF_DB,
            on_change=lambda on, db: call_log.feed.noise(noise["mode"], on, db, krisp is not None),
        )
        session.input.audio = noise_filter
        call_log.noise_filter = noise_filter
        if call_log.feed.on:
            _bg(_noise_feed(call_log.feed, noise_filter, session))

    # Our own recording, kept on this PC and sent to SmenX: client on the left, AI on the right,
    # placed where each was heard / played, so the website can play it in sync with the text.
    if RECORD_CALLS and session.input.audio and session.output.audio:
        try:
            recorder = RecorderIO(agent_session=session, bit_rate=32000)
            session.input.audio = recorder.record_input(session.input.audio)
            session.output.audio = recorder.record_output(session.output.audio)
            await recorder.start(output_path=call_log.audio_path)
            call_log.t0 = recorder.recording_started_at
        except Exception:  # noqa: BLE001
            log.exception("Could not start the recording; the call goes on without it")
            recorder = None
    if call_log.t0 is None:
        call_log.t0 = time.time()
    _bg(call_log.run())
    greeting_audio = ready.get(greeting) if ready else None
    if greeting_audio:
        log.info("Greeting from ready audio")
        await session.say(greeting, audio=play(greeting_audio), allow_interruptions=False)
    else:
        await session.say(greeting, allow_interruptions=False)
    if ready:  # made after the greeting, so it never competes with this call's voice
        _bg(ready.make_all(main_voice, [greeting, WHERE_WRONG, ASK_AGAIN, ASK_WHOLE]))


async def _noise_feed(feed: LiveFeed, nf: NoiseFilterInput, session: AgentSession) -> None:
    """Every 2 s, the background level and whether the filter is on, for the Test page."""
    closed = asyncio.Event()
    session.on("close", lambda _ev: closed.set())
    while not closed.is_set():
        if nf.meter.ready:
            feed.noise(nf.mode, nf.active, nf.background_db, nf.krisp)
        try:
            await asyncio.wait_for(closed.wait(), timeout=2)
        except asyncio.TimeoutError:
            pass


if __name__ == "__main__":
    _setup_log_file()
    cli.run_app(server)
