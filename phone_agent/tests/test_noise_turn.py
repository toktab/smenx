import asyncio, sys, time
"""The answering agent gives no reply to noise, keeps it in the saved text marked "ignored",
and still answers numbers and real lines. Fake checker, no keys, nothing sent anywhere.
Run from the phone_agent folder: venv/Scripts/python.exe tests/test_noise_turn.py"""
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import agent
from livekit.agents import StopResponse
from livekit.agents import llm as lk_llm
from relevance_checker import RelevanceChecker, Verdict


class FakeChecker(RelevanceChecker):
    def __init__(self):
        super().__init__([])
        self.asked = []

    async def verdict(self, text, *, number_talk=False):
        self.asked.append((text, number_talk))
        if "ტელევიზორ" in text and not number_talk:
            return Verdict(False, "side talk", 0.9, by="ai")
        return Verdict(True)


async def main():
    log = agent.CallLog({"caller_number": "test"})
    log.journal = HERE / "_noise_turn_test.json"
    log.t0 = 0.0
    log.checker = FakeChecker()
    a = agent.PhoneAgent(log, instructions="x")
    a._slow_endpointing = lambda on: None

    # noise: no reply, kept in the text, marked
    log.client_final, log.client_now_at = ["ტელევიზორს ხმას აუწიე"], time.time()
    msg = lk_llm.ChatMessage(role="user", content=["ტელევიზორს ხმას აუწიე"])
    try:
        await a.on_user_turn_completed(None, msg)
        raise AssertionError("noise must not get a reply")
    except StopResponse:
        pass
    turns = log.transcript()
    assert len(turns) == 1 and turns[0]["ignored"] and turns[0]["ignore_reason"] == "side talk", turns
    assert turns[0]["text"] == "ტელევიზორს ხმას აუწიე" and "start" in turns[0]
    assert log.client_final == []  # not shown again as "still being said"

    # a real line goes on to the answering AI
    msg = lk_llm.ChatMessage(role="user", content=["ხვალ მოვალ"])
    await a.on_user_turn_completed(None, msg)
    assert msg.text_content == "ხვალ მოვალ"

    # while a number is being read back, every line counts (even if it sounds like noise)
    a.numbers.pending = "599123456"
    msg = lk_llm.ChatMessage(role="user", content=["ტელევიზორი არა"])
    await a.on_user_turn_completed(None, msg)
    assert log.checker.asked[-1] == ("ტელევიზორი არა", True)
    assert len(log.ignored) == 1
    await log._http.aclose()
    log.journal.unlink(missing_ok=True)
    print("noise turn checks ok")

asyncio.run(main())
