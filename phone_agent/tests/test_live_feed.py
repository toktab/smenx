import asyncio, json, sys, time
"""The website's Test page gets each caller turn marked related / ignored / number, the AI's lines and the
states, and nothing at all is sent outside a web test (console mode, real phone calls). Fake room, no keys.
Run from the phone_agent folder: venv/Scripts/python.exe tests/test_live_feed.py"""
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import agent
from livekit.agents import StopResponse
from livekit.agents import llm as lk_llm
from live_feed import LiveFeed, is_web_test
from relevance_checker import RelevanceChecker, Verdict


class FakeChecker(RelevanceChecker):
    def __init__(self):
        super().__init__([])

    async def verdict(self, text, *, number_talk=False):
        if "ტელევიზორ" in text and not number_talk:
            return Verdict(False, "side talk", 0.9, by="ai")
        return Verdict(True, "", None, by="rule")


class FakeParticipant:
    def __init__(self):
        self.got = []

    async def publish_data(self, payload, *, reliable=True, topic=""):
        self.got.append((topic, json.loads(payload.decode("utf-8"))))


class FakeRoom:
    def __init__(self):
        self.local_participant = FakeParticipant()


async def main():
    assert is_web_test({"smenx.test": "web"}) and not is_web_test({"sip.phoneNumber": "+995"}) and not is_web_test(None)

    # outside a web test nothing is sent
    quiet = LiveFeed()
    quiet.heard("გამარჯობა", True)
    assert quiet.sent == [] and not quiet.on

    room = FakeRoom()
    log = agent.CallLog({"caller_number": "Web test"})
    log.journal = HERE / "_live_feed_test.json"
    log.t0 = 0.0
    log.checker = FakeChecker()
    log.feed = LiveFeed(room)
    a = agent.PhoneAgent(log, instructions="x")
    a._slow_endpointing = lambda on: None

    # noise: marked ignored with the reason
    log.client_final, log.client_now_at = ["ტელევიზორს ხმას აუწიე"], time.time()
    try:
        await a.on_user_turn_completed(None, lk_llm.ChatMessage(role="user", content=["ტელევიზორს ხმას აუწიე"]))
        raise AssertionError("noise must not get a reply")
    except StopResponse:
        pass

    # a real line: related
    await a.on_user_turn_completed(None, lk_llm.ChatMessage(role="user", content=["ხვალ მოვალ"]))

    # half a phone number: the agent waits for the rest
    try:
        await a.on_user_turn_completed(None, lk_llm.ChatMessage(role="user", content=["ხუთას ოთხმოცდაცხრამეტი"]))
        marked_number = False
    except StopResponse:
        marked_number = True
    if a._wait is not None:
        a._wait.cancel()

    log.feed.ai("როდის გაწყობთ?")
    log.feed.state("ai", "speaking")
    log.feed.call(42)
    await asyncio.sleep(0.05)

    got = room.local_participant.got
    assert all(topic == "smenx" for topic, _ in got), got
    msgs = [m for _, m in got]
    turns = [m for m in msgs if m["t"] == "turn"]
    assert turns[0]["mark"] == "ignored" and turns[0]["reason"] == "side talk" and turns[0]["by"] == "ai", turns
    assert turns[0]["heard"] == "ტელევიზორს ხმას აუწიე"
    assert turns[1]["mark"] == "related" and turns[1]["heard"] == "ხვალ მოვალ", turns
    if marked_number:
        assert turns[2]["mark"] == "number", turns
    assert {"t": "ai", "text": "როდის გაწყობთ?"} in msgs
    assert {"t": "state", "who": "ai", "state": "speaking"} in msgs
    assert {"t": "call", "id": 42} in msgs
    await log._http.aclose()
    log.journal.unlink(missing_ok=True)
    print("live feed checks ok")

asyncio.run(main())
