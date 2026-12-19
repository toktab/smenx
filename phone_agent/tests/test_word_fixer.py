import asyncio, json, sys, time, os
"""Checks the word fixer against a fake AI server (no keys, nothing sent anywhere).
Run from the phone_agent folder: venv/Scripts/python.exe tests/test_word_fixer.py"""
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from aiohttp import web
import word_fixer
from word_fixer import WordFixer, bad_fix, normalize, small_change

SEEN = {"llm_user": [], "fix_calls": 0}
DELAY = {"fix": 0.05, "status": 200}

async def chat(req):
    body = await req.json()
    if body.get("response_format") or body.get("temperature") == 0:
        SEEN["fix_calls"] += 1
        await asyncio.sleep(DELAY["fix"])
        if DELAY["status"] == 400 and body.get("response_format"):  # Groq's JSON mode refusing the answer
            return web.json_response({"error": {"message": "Failed to validate JSON. Please adjust your prompt."}}, status=400)
        if DELAY["status"] not in (200, 400):
            return web.Response(status=DELAY["status"], headers={"retry-after": "7"})
        u = json.loads(body["messages"][1]["content"])
        if "heard" in u:
            out = {"text": u["heard"].replace("ყელი", "კბილი").replace("დიდი", "დიდიi").replace("Გა", "გა")}
        elif "call" in u:
            out = {"fixes": [{"i": l["i"], "text": l["text"].replace("ბლომბა", "პლომბა")} for l in u["call"] if "ბლომბა" in l["text"]]}
        else:
            out = {"terms": ["კბილის გათეთრება", "პლომბა", "ექიმი ნინო", "პლომბა", "a b c d e"]}
        return web.json_response({"choices": [{"message": {"content": json.dumps(out, ensure_ascii=False)}}]})
    # answering LLM: stream
    SEEN["llm_user"].append([m for m in body["messages"] if m["role"] == "user"][-1]["content"])
    resp = web.StreamResponse(headers={"Content-Type": "text/event-stream"}); await resp.prepare(req)
    for piece in ["კარგი, ", "ჩაგწერთ."]:
        chunk = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
                 "choices": [{"index": 0, "delta": {"role": "assistant", "content": piece}, "finish_reason": None}]}
        await resp.write(f"data: {json.dumps(chunk)}\n\n".encode())
    await resp.write(b'data: {"id":"x","object":"chat.completion.chunk","created":0,"model":"m","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
    return resp

async def main():
    app = web.Application(); app.router.add_post("/v1/chat/completions", chat)
    runner = web.AppRunner(app); await runner.setup(); await web.TCPSite(runner, "127.0.0.1", 8899).start()
    base = "http://127.0.0.1:8899/v1"

    # guard
    assert small_change("ყელი მტკივა ძალიან", "კბილი მტკივა ძალიან")
    assert not small_change("ყელი მტკივა", "გამარჯობა, რით შემიძლია დაგეხმაროთ დღეს?")

    # 1. fast fix is used
    f = WordFixer(api_key="k", model="m", base_url=base, keyterms=["პლომბა"])
    f.heard("ყელი მტკივა")
    assert await f.fix_turn("ყელი მტკივა") == "კბილი მტკივა"
    # 2. slow fix: heard text used at once, fix shows up later
    DELAY["fix"] = 1.0
    f.heard("ყელი მაინც მტკივა")
    t = time.monotonic(); out = await f.fix_turn("ყელი მაინც მტკივა"); waited = time.monotonic() - t
    assert out == "ყელი მაინც მტკივა" and waited < 0.4, (out, waited)
    await asyncio.sleep(1.0)
    assert f.apply("ყელი მაინც მტკივა") == "კბილი მაინც მტკივა"
    # 3. rate limited: quiet, heard text used, rests
    DELAY.update(fix=0.01, status=429)
    f.heard("ახლა ყელი მაქვს"); assert await f.fix_turn("ახლა ყელი მაქვს") == "ახლა ყელი მაქვს"
    n = SEEN["fix_calls"]; f.heard("ისევ ყელი მაქვს"); await asyncio.sleep(0.1); assert SEEN["fix_calls"] == n  # paused
    DELAY["status"] = 200; f._pause_until = 0
    # 4. server down
    g = WordFixer(api_key="k", model="m", base_url="http://127.0.0.1:1/v1")
    g.heard("ყელი მტკივა"); await asyncio.sleep(0.3); assert g.apply("ყელი მტკივა") == "ყელი მტკივა"; await g.aclose()
    # 4b. bad fixes are never used: Latin letters added, only capitals changed
    assert bad_fix("მადლობა დიდი კარგად", "მადლობა დიდიi კარგად") == "adds Latin letters"
    assert bad_fix("Გამარჯობა, კბილი მტკივა", "გამარჯობა, კბილი მტკივა") == "only capitals or punctuation"
    assert normalize("Გამარჯობა, კბილი!") == "გამარჯობა კბილი"
    f.heard("მადლობა დიდი კარგად"); assert await f.fix_turn("მადლობა დიდი კარგად") == "მადლობა დიდი კარგად"
    f.heard("Გამარჯობა კარგად ხართ"); assert await f.fix_turn("Გამარჯობა კარგად ხართ") == "Გამარჯობა კარგად ხართ"
    # 4c. JSON mode refused (HTTP 400): asked again without it, the fix still arrives
    DELAY["status"] = 400
    f.heard("ყელი ისევ მტკივა"); assert await f.fix_turn("ყელი ისევ მტკივა") == "კბილი ისევ მტკივა"
    DELAY["status"] = 200
    # 5. cleanup after the call
    turns = [{"role": "ai", "text": "რით დაგეხმაროთ?"}, {"role": "client", "text": "ბლომბა ამომივარდა"}]
    c = await f.cleanup(turns)
    assert c[1] == {"role": "client", "text": "პლომბა ამომივარდა", "heard": "ბლომბა ამომივარდა"}, c
    # 6. keyterms, cached
    cache = HERE / "_keyterms_test.json"; cache.unlink(missing_ok=True)
    kt = await f.keyterms_for("სტომატოლოგია ...", cache); assert kt == ["კბილის გათეთრება", "პლომბა", "ექიმი ნინო"], kt
    n = SEEN["fix_calls"]; assert await f.keyterms_for("სტომატოლოგია ...", cache) == kt and SEEN["fix_calls"] == n
    cache.unlink(missing_ok=True)
    await f.aclose()
    print("word fixer checks ok")

    await runner.cleanup()

asyncio.run(main())
