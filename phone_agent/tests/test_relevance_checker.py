import asyncio, json, sys, time
"""Checks the noise checker against fake AI servers (no keys, nothing sent anywhere).
Run from the phone_agent folder: venv/Scripts/python.exe tests/test_relevance_checker.py"""
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from aiohttp import web
from relevance_checker import RelevanceChecker, always_relevant

SEEN = {"calls": 0, "backup_calls": 0, "recent": None}
CFG = {"delay": 0.05, "status": 200, "confidence": 0.95}
NOISE = "ტელევიზორს ხმას აუწიე ბავშვებო"  # "turn the TV up, kids": said to someone in the room


async def chat(req):
    body = await req.json()
    SEEN["calls"] += 1
    await asyncio.sleep(CFG["delay"])
    if CFG["status"] != 200:
        return web.Response(status=CFG["status"], headers={"retry-after": "7"})
    u = json.loads(body["messages"][1]["content"])
    SEEN["recent"] = u["recent"]
    noise = "ტელევიზორ" in u["newest_from_caller_side"]
    out = {"relevant": not noise, "confidence": CFG["confidence"], "reason": "side talk" if noise else "answer"}
    return web.json_response({"choices": [{"message": {"content": json.dumps(out)}}]})


async def backup(req):
    SEEN["backup_calls"] += 1
    out = {"relevant": False, "confidence": 0.9, "reason": "backup says noise"}
    return web.json_response({"choices": [{"message": {"content": json.dumps(out)}}]})


async def main():
    app = web.Application(); app.router.add_post("/v1/chat/completions", chat); app.router.add_post("/b/chat/completions", backup)
    runner = web.AppRunner(app); await runner.setup(); await web.TCPSite(runner, "127.0.0.1", 8898).start()
    main_p, backup_p = ("http://127.0.0.1:8898/v1", "k", "m"), ("http://127.0.0.1:8898/b", "k", "g")

    # 0. lines that always count, without an AI request
    assert always_relevant("599 12 34 56") == "number"
    assert always_relevant("ხუთი ცხრა ცხრა ოცი") == "number"
    assert always_relevant("კი, სწორია") == "yes/no"
    assert always_relevant("არა, ეგ არ არის") == "yes/no"
    assert always_relevant("ალო") == "one word"
    assert always_relevant("ალო გისმენთ") == "call words"
    assert always_relevant("რაღაც სულ სხვა რამე", number_talk=True) == "number talk"
    assert always_relevant(NOISE) is None

    c = RelevanceChecker([main_p], wait_s=0.4)
    c.context("ai", "რით შემიძლია დაგეხმაროთ?")
    # 1. a real answer counts
    v = await c.verdict("კბილის დაბლომბვა მინდა ხვალ")
    assert v.relevant and v.by == "ai", v
    # 2. side talk is dropped; checked while the caller talked, so no extra wait at the end
    c.heard(NOISE); await asyncio.sleep(0.1)
    t = time.monotonic(); v = await c.verdict(NOISE); waited = time.monotonic() - t
    assert not v.relevant and v.reason == "side talk" and waited < 0.05, (v, waited)
    assert SEEN["recent"] == ["AI: რით შემიძლია დაგეხმაროთ?"]
    assert c.ignored == 1
    # 3. numbers and yes/no never go to the AI and always count
    n = SEEN["calls"]
    for line in ("ტელევიზორი 599 12 34 56", "კი ტელევიზორი", "ხუთი ხუთი ხუთი"):
        assert (await c.verdict(line)).relevant, line
    assert (await c.verdict(NOISE + " ერთი", number_talk=True)).relevant
    assert SEEN["calls"] == n
    # 4. not sure enough: it counts
    CFG["confidence"] = 0.5
    assert (await c.verdict(NOISE + " ახლავე")).relevant
    CFG["confidence"] = 0.95
    # 5. slow checker: the answering AI does not wait for it, the line counts
    CFG["delay"] = 1.5
    t = time.monotonic(); v = await c.verdict(NOISE + " გთხოვ"); waited = time.monotonic() - t
    assert v.relevant and v.by == "timeout" and waited < 0.6, (v, waited)
    CFG["delay"] = 0.05
    # 6. rate limited: the backup provider answers, and the first one rests
    CFG["status"] = 429
    b = RelevanceChecker([main_p, backup_p], wait_s=0.5)
    v = await b.verdict(NOISE + " ერთხელ კიდევ")
    assert not v.relevant and v.reason == "backup says noise", v
    n = SEEN["calls"]; await b.verdict(NOISE + " მეორედ"); assert SEEN["calls"] == n  # resting
    CFG["status"] = 200
    await b.aclose()
    # 7. everything down: the line counts, the call goes on
    d = RelevanceChecker([("http://127.0.0.1:1/v1", "k", "m")], wait_s=0.5)
    v = await d.verdict(NOISE)
    assert v.relevant and v.by in ("error", "timeout"), v
    await d.aclose()
    # 8. no key at all: no checker work
    e = RelevanceChecker([("http://x", "", "m")])
    assert (await e.verdict(NOISE)).relevant
    await e.aclose()
    await c.aclose()
    print("relevance checker checks ok")
    await runner.cleanup()

asyncio.run(main())
