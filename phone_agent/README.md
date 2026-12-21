# SmenX phone agent

Answers phone calls in Georgian when the business does not pick up, then sends the whole conversation
to SmenX, where Gemini writes a call note (who, what they want, when, callback number, mood).

```
caller -> business phone (forwards on no answer / busy / off) -> our number -> LiveKit Cloud
       -> this agent: Deepgram (hears Georgian) -> Gemini Flash (decides) -> ElevenLabs voice, same as SmenX (speaks)
after hang-up -> SmenX /api/calls -> call note on the Calls page
```

The agent connects *out* to LiveKit, so nothing on this PC is opened to the internet.
Full plan, costs and forwarding codes: https://claude.ai/artifact/3UjrFd5QBAU6LEEVdy3zuy

## Setup (once)

1. Update SmenX first: in `backend` run `.\venv\Scripts\python.exe -m pip install -r requirements.txt`
   and `.\venv\Scripts\alembic.exe upgrade head` (adds the `call_notes` table). Or just run `..\setup.ps1`.
2. Double-click **`setup.bat`** in this folder. It makes `venv`, installs packages, downloads the
   voice-activity model and creates `.env`.
3. Open `.env` and paste the keys:
   - **Deepgram**: console.deepgram.com, sign up (gives $200 credit), API Keys, Create.
   - **ElevenLabs voice**: nothing to do, the key comes from `backend\.env` and the voice from
     SmenX **Answerer settings** (the voice you picked there).
   - **Azure Speech** (optional backup voice): portal.azure.com, Create a resource, "Speech service", pricing tier **Free F0**,
     region West Europe. Then Keys and Endpoint: copy KEY 1 and the region.
   - **Gemini**: nothing to do if `backend\.env` already has `GEMINI_API_KEY`.
   - **LiveKit** (only for stages B and C): cloud.livekit.io, create a project, Settings, API keys:
     copy URL, key and secret.

## Stage A: talk to it with your microphone

1. Start SmenX (`Start SmenX.bat`) and fill in **Answerer settings** (business info, greeting, closing).
   If the greeting is empty, a default Georgian greeting that says it is an AI and that the call is noted is used.
2. Put on **headphones** (otherwise the microphone hears the AI's own voice from the speakers and it
   answers itself). Double-click **`start-console.bat`** and speak Georgian. Press Ctrl+C to end the "call".
   End the talk with **Ctrl+C** (closing the window also works: SmenX finishes the call after 90 seconds).
3. Open SmenX, **Calls** (phone icon at the top): the talk shows as "Console test", the note appears a few seconds later.

## Stage A2: test from the website (also on your phone)

The same conversation as `start-console.bat`, but from the browser microphone, so you can hold your phone to
your ear like a real call. Same AI, same checks, and the call is saved in **Calls** as "Web test" with its
recording, number moments and call note, exactly like a console test.

1. Needs the LiveKit keys in `.env` (see Setup). Double-click **`start-agent.bat`** (not `start-console.bat`)
   and keep it open: it waits for calls and picks up the test.
2. On this PC: SmenX, **Test** at the top right. A new page opens: press **Start**.
3. On your phone: start SmenX with **`Start SmenX for phone.bat`** (in the SmenX folder). It runs the website on
   https (phone browsers allow the microphone only over https) and prints the address to open on the phone,
   for example `https://192.168.100.5:5173/test`. The phone and the PC must be on the same Wi-Fi. The phone
   warns that the certificate is not trusted (it is made on your PC): choose Advanced, then Continue.
   The start script makes sure the phone can get in (`phone-network.ps1`): it adds a firewall rule for your
   Wi-Fi only, removes Node.js block rules, and asks whether to mark the Wi-Fi Private if Windows blocks all
   incoming connections on it (Windows asks for administrator permission once). It then checks the site is up
   and shows a QR code to scan with the phone's camera. If the phone still cannot open it, the phone is on
   another network (guest Wi-Fi, mobile data) or the router keeps Wi-Fi devices apart ("AP isolation").

**Console** shows the listening bars, what speech recognition heard as you talk, the AI's lines, and a mark on
each of your lines when you finish it:

- **related**: said to the AI, it answers. If the word fixer changed a word, "heard:" shows what was heard.
- **misheard / not for AI**: the noise check decided it was not said to the AI (TV, side talk, a phrase
  nobody said), with the reason. No answer; it is kept in the saved text marked "ignored".
- **number, waiting**: half a phone number; the agent waits for the rest.

**Simple** shows only a circle that moves with your voice (blue while the AI speaks). End with the red button,
or let the AI end the call. The agent sends these lines only to a web test (`live_feed.py`); console tests and
real phone calls are unchanged.

## Stage B: call the free US number

1. LiveKit dashboard, **Telephony, Phone numbers**: take the free US number.
2. **Telephony, Dispatch rules, Create**: paste `dispatch-rule.json` (JSON tab). Assign the rule to the number
   (number's menu, Assign dispatch rule).
3. Double-click **`start-agent.bat`**, keep the window open, and call the number.

## Stage C: a +995 number and forwarding

1. Zadarma: sign up, upload passport, rent a **Georgia national +995 706** number (about $4/month).
2. LiveKit, **Telephony, SIP trunks, Create inbound trunk**: paste `inbound-trunk.json` with your real number.
   Make sure the dispatch rule from stage B also covers this trunk (rule settings, trunks: all or this one).
3. LiveKit **Project settings**: copy the **SIP URI** (looks like `sip:xxxx.sip.livekit.cloud`).
4. Zadarma, **Settings, Virtual numbers**, your number: send incoming calls to *external server / SIP URI*
   `sip:+995706XXXXXX@xxxx.sip.livekit.cloud`.
5. On your mobile: `**61*+995706XXXXXX**20#` (no answer, 20 s), `**67*+995706XXXXXX#` (busy),
   `**62*+995706XXXXXX#` (off). Turn all off with `##002#`.

## Settings (`.env`)

| Key | Default | Meaning |
| --- | --- | --- |
| `TTS_PROVIDER` | `elevenlabs` | `azure` to use only the Azure voice |
| `ELEVENLABS_VOICE_ID` | empty | empty = the voice picked in SmenX Answerer settings |
| `ELEVENLABS_TTS_MODEL` | `eleven_v4_turbo` | fast model that speaks Georgian (same as SmenX) |
| `AZURE_TTS_VOICE` | `ka-GE-EkaNeural` | backup voice; `ka-GE-GiorgiNeural` for a male voice |
| `LLM_PROVIDER` | `gemini` | which AI answers first: `gemini` or `groq` (the other one is the backup); `mistral` only if you have a Mistral plan |
| `MISTRAL_MODEL` | `mistral-medium-latest` | Mistral model, used only with `LLM_PROVIDER=mistral` |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | any Gemini model your key can use |
| `GEMINI_BACKUP_MODELS` | empty | more Gemini models to try, comma separated |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model (key from `backend\.env`) |
| `LLM_TIMEOUT_S` | `4` | longest wait for one AI request as a whole |
| `LLM_FIRST_TOKEN_S` | `1.8` | no first word from an AI within this many seconds: the next AI answers (stops the long silences when Gemini stalls) |
| `GEMINI_THINKING` | `minimal` | how much Gemini thinks before answering: `minimal` is fastest; `off` = Google's default |
| `GROQ_REASONING` | `low` | the same for gpt-oss on Groq: `low`, `medium` or `high` |
| `READY_AUDIO` | `1` | the greeting and the fixed number lines are played from audio made once (`ready_audio\`); `0` = always the voice service |
| `SMENX_URL` | `http://127.0.0.1:8000` | where the SmenX backend runs |
| `SMENX_AGENT_TOKEN` | empty | must match `PHONE_AGENT_TOKEN` in `backend\.env` when that is set |
| `AGENT_NAME` | `smenx-answerer` | must match `agent_name` in the dispatch rule |
| `RECORD_CALLS` | `1` | `0` to not record calls |

## Recording and saving

Every call (and every console test) is recorded: the client on the left channel, the AI on the right,
about 0.25 MB per minute. While the call goes on, the text is sent to SmenX every 3 seconds and the
recording every 15 seconds, and both are kept on this PC (`unsent_calls\live-*.json`, `recordings\`).
In SmenX, **Calls** shows the call as "In progress"; open it to play the recording with the text following
along, click a line to jump there, and mute the client or the AI to hear only the other side.

If the window is closed (X, Alt+F4) or the PC crashes, SmenX ends the call by itself after 90 seconds with
what it has, and the next start sends whatever was still only on this PC. If SmenX is off during a call,
the call waits in `unsent_calls\` and is sent the next time SmenX is reachable. The recordings are kept in
SmenX's storage folder (`call-<id>.ogg`) and are part of a backup with audio.

## Number moments (checking phone numbers by ear)

When the caller says a phone number, the agent marks the exact moment in the recording (start and end
of those words, from Deepgram's word timestamps) and sends it with the call: the digits it heard, how sure
speech recognition was, and whether the digit count fits a Georgian number (9 for 5XX, 10 for 0XX, 12 with 995).
A moment is saved even when the AI did not understand the number, and also when the AI asked for a number
and the answer could not be read at all. On the Calls page each moment has a play button that plays only
that piece, and a box to confirm or type the right number ("Checked"). The code is `number_moments.py`;
it only reads what was heard and does not change what the AI says.

## Log files

Everything the agent does, with full error details, is written to `logs\agent.log` (the window shows only
a short version).

**Reply times.** Every reply gets a line like `AI reply timing: total 1.62s (AI first word 0.55s, first sentence
0.71s, voice first sound 0.31s)`, and every caller turn `Caller turn timing: end-of-turn wait 0.93s (speech text
0.78s, our checks 0.15s)`. The same numbers go to `logs\timings.csv` (one row per reply, open it in Excel), to the
saved call in SmenX (`timing` on each line), and a call ends with `Reply times this call: 9 replies, median
1.70s, slowest 2.40s`. "total" is from the caller's last word to the AI's first sound, not counting the phone line. The SmenX backend writes `backend\logs\backend.log`, including errors from the website.
Each log keeps 5 files of at most 5 MB; the oldest is deleted.

## Ready audio (greeting and fixed lines)

The greeting and the fixed lines the agent says itself ("ბოდიში, სად შევცდი?", "ბოდიში, ნომერი ვერ გავიგე...",
"ბოდიში, მთლიანი ნომერი გამიმეორეთ...") are made once with the voice service and kept in `ready_audio\` as WAV
files. From the next call on they start at once and cost no voice credits. The file name comes from the voice,
the voice model and the exact text, so changing the greeting or the voice in SmenX simply makes new files on the
next call (old ones can be deleted). Lines with digits, like the number read-back, always use the voice service.

## After the call: the text heard again from the recording

When a call ends, SmenX sends its recording to ElevenLabs Scribe (the same transcriber SmenX uses for
recordings, much better in Georgian than live speech recognition) and puts the caller's words from it into the
saved call, before the call note is written. What the agent heard live stays in "heard". Lines with a phone
number the caller confirmed are left as they are. Words said where the AI heard nothing (during the greeting,
or over the AI) are added as ignored lines, so staff can see them. It costs one Scribe request per call; turn it
off with `CALL_RESCRIBE=0` in `backend\.env`.

## Privacy

Call audio goes to LiveKit and Deepgram; text goes to Mistral, Google Gemini or Groq and ElevenLabs (Azure as backup). The free Gemini tier may be used
by Google to improve its models: fine for tests, switch to a paid key before real clients call.

## Phone numbers the caller says

Deepgram writes a dictated number half in words, half in digits ("ხუთი ცხრაცხრა, 96 10 96"), so
`georgian_numbers.py` turns it into clean digit groups and `number_capture.py` handles the rest:

- A number said in pieces with pauses is held until it is complete (or the caller goes quiet:
  then the agent says the part it caught, "599 12... დანარჩენი?").
- A complete number is read back by the agent itself, short and exact, without an AI request:
  "599 12 34 56, სწორად გავიგე?" (first three digits one by one, then the caller's groups).
- "კი / დიახ / ჰო" confirms it. "არა" gets "ბოდიში, სად შევცდი?", and the caller can say only the wrong part
  ("ოცდაჩვიდმეტი, ოცდაჩვიდმეტი, ათი" fixes the end, "ოცდაჩვიდმეტი, არა ოცდათერთმეტი" swaps one group).
- After 3 read-backs (`NUMBER_MAX_TRIES`) the AI stops asking, says it is noted, and staff check the recording.

Check it with: `venv\Scripts\python.exe tests\test_number_capture.py` and `tests\test_phone_readback.py`

## Numbers in the voice

Before the AI's text goes to the voice, `georgian_numbers.py` changes digits into Georgian
words: phone numbers in small groups (599 12 34 56), times (15:30), dates (17.12.2026) and
prices (50₾, 12.50 ლარი). The text saved on the website keeps the digits.
Check it with: `venv\Scripts\python.exe tests\test_numbers.py`

## Misheard words

Speech recognition sometimes mishears a word (you say კბილი, it hears ყელი). Three things help:

1. **Business words.** At the start of a call the agent picks the important words from your SmenX
   business info (services, staff names) and tells Deepgram to listen for them. They are kept in
   `keyterms_cache.json` and worked out again only when the business info changes. Add your own
   with `STT_KEYTERMS=` in `.env`.
2. **Live fixer.** Each finished piece of what the caller says goes to a small fast AI on Groq
   (not Gemini, so the answering AI's free quota is not used). It swaps only words that clearly
   don't fit. It runs while the caller is still talking; the answering AI waits at most
   `FIX_WAIT_S` (0.25 s) for it and otherwise goes on with what was heard. On the website the fixed
   words are underlined: click one to see what was heard. If Groq is busy or down, nothing breaks.
3. **After the call** one more pass over the whole call cleans up the saved text and the call note.

The answering AI is also told that the caller's words may be misheard and to go by the context.
Turn the fixer off with `WORD_FIXER=0`, the business words with `STT_KEYTERMS_AUTO=0`.
Check it with: `venv\Scripts\python.exe tests\test_word_fixer.py`

## Echo guard (the AI hearing itself)

Without headphones the speakers play the AI and the microphone hears it again; speech recognition then writes
the AI's own (garbled) sentence as if the caller said it, and the AI stops or answers itself. While the AI
talks, and 1.5 s after (`ECHO_TAIL_S`), every piece that is heard is compared word by word with what the AI is
saying (`echo_guard.py`, fuzzy, so a garbled echo still matches). Echo words are taken out; if fewer than
2 real words are left, the piece is dropped: no interruption, nothing in the saved text. Your own words do not
match the AI's, so talking over it still stops it, as before. An answer you start after the AI finished is
never touched. The Test page's console shows dropped echo dimmed and struck through. `ECHO_GUARD=0` turns it off.

## Noise filter (wind, street, fan)

Raw audio with wind or street noise makes speech recognition "hear" words nobody said. The agent cleans the
caller's audio before speech recognition hears it, like Discord's noise suppression (`noise_filter.py`).
Set it on the website: **Settings, AI answerer settings, Noise filter** (also on the Test page before Start).
The agent reads it at the start of every call.

- **Off**: raw audio (the Test page also turns off the browser's own noise suppression), to compare.
- **Auto** (default): the agent measures the background noise all the time (the quiet part of the last 3
  seconds) and turns the filter on when it is louder than `NOISE_AUTO_ON_DB` (-52 dB), off again below
  `NOISE_AUTO_OFF_DB` (-58 dB) after at least 6 seconds. A clean voice is left untouched.
- **On**: always filtered. With **Krisp** ticked, phone and website calls get LiveKit Cloud's Krisp noise
  cancellation (the same kind Discord uses); console tests use the normal filter.

The normal filter is a 150 Hz low cut (wind is mostly deep rumble) plus WebRTC noise suppression, on this PC,
free. The recording is what the AI heard (after the filter). The Test page's console shows "filter on/off"
and the measured background level; the log file has one line per switch and a summary at the end of the call.
`NOISE_FILTER=off|on|auto` in `.env` overrides the website. After updating, run `setup.bat` once (Krisp package).

## Noise (things not said to the AI)

The phone also hears a TV, people in the room, the caller talking to someone else, and speech recognition
sometimes writes a phrase nobody said. A second small fast AI (`relevance_checker.py`, Groq `gpt-oss-20b`,
Gemini Flash as backup) checks each finished piece of the caller's speech against the last lines of the call:
was this said to the AI? It starts while the caller is still talking, so the verdict is usually ready when they stop.

- **Noise** gets no AI reply and stays out of the call note. It is kept in the saved text, shown on the
  Calls page with a dashed outline and "not said to the AI, ignored" (hover for the reason), so staff can check it.
- **Always counts, no AI request:** numbers, anything while a phone number is being dictated or read back,
  yes/no answers, a single word, and plain phone words (ალო, გისმენთ, ...). Number capture, the word fixer and
  number moments work exactly as before.
- **Never slows or breaks the call:** the answering AI waits at most `CHECK_WAIT_S` (side by side with the word
  fixer). Slow, rate limited, down or unsure (below `CHECK_MIN_CONFIDENCE`) means the line counts.

| Key | Default | Meaning |
| --- | --- | --- |
| `RELEVANCE_CHECK` | `1` | `0` turns the noise check off |
| `CHECKER_PROVIDER` | `groq` | which checks first: `groq` or `gemini` (the other is the backup) |
| `CHECKER_MODEL` | `openai/gpt-oss-20b` | Groq model for the check |
| `CHECKER_GEMINI_MODEL` | `GEMINI_MODEL` | Gemini model for the check |
| `CHECK_WAIT_S` | `0.6` | longest wait for the verdict before the line counts anyway |
| `CHECK_MIN_CONFIDENCE` | `0.75` | a line is dropped only when the checker is at least this sure |

Check it with: `venv\Scripts\python.exe tests\test_relevance_checker.py` and `tests\test_noise_turn.py`
