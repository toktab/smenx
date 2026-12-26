# SmenX

Georgian speech to text you can follow and fix. Upload an audio/video file or record in the browser;
ElevenLabs Scribe transcribes it with a timestamp per word; playback highlights the current word;
click a word to jump to it, double-click to fix it (timings are kept). Everything is stored locally
in MySQL and in `storage/audio/`.

Full specification: [APP_SPEC.txt](APP_SPEC.txt).

## Stack

- **Frontend**: React 18, Vite, TypeScript, Tailwind v4, React Query, zustand, wavesurfer.js v7, framer-motion, react-virtuoso
- **Backend**: Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, PyMySQL, httpx (ElevenLabs REST)
- **Database**: local MySQL (utf8mb4)
- **Audio tools**: ffmpeg/ffprobe (duration of browser recordings, waveform peaks, seekable webm)

## First-time setup (Windows)

Already installed on this machine: Python 3.12, Node.js, MySQL Server, ffmpeg.

1. **Create the database and app user.** Open `db\setup.sql` in MySQL Workbench (connected as root)
   and run it, or in PowerShell:
   ```powershell
   & "C:\Program Files\MySQL\MySQL Server 26.10\bin\mysql.exe" -u root -p -e "source db/setup.sql"
   ```
   `backend\.env` already contains the matching password for the `scribe` user.
2. **Add your ElevenLabs API key** to `backend\.env` (`ELEVENLABS_API_KEY=...`).
   Get one at elevenlabs.io → Developers → API Keys. The free plan is enough to try it.
3. **Install packages and create the tables:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\setup.ps1
   ```

## Run

Double-click **`Start SmenX.bat`**, or:

```powershell
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

This opens two windows (backend on http://127.0.0.1:8000, API docs at `/docs`; frontend on
http://localhost:5173) and the app in your browser. Close those windows to stop it.

Manual alternative:

```powershell
cd backend; .\venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000 --reload
cd frontend; npm run dev
```

## Using it

| Action | How |
| --- | --- |
| Play / pause | Space |
| Back / forward 5 s | ← / → |
| Jump to a word | Click it |
| Fix a word | Double-click (or select + Enter / F2); Enter or Tab saves, Esc cancels |
| Split a word | Type a space while editing |
| Merge words | Shift+click a range, then **Merge** (or Enter) |
| Insert / delete | Right-click a word |
| Undo / redo | Ctrl+Z / Ctrl+Y |
| Next uncertain word | N |
| Search in transcript | Ctrl+F |

The top bar shows **Clients** and **Calls**; everything used less often is under **More**:

| Page | What's there |
| --- | --- |
| **Clients** (`/`) | Everybody who called, one row each, who comes soon first. Sort, filter, search. |
| **Calls** (`/calls`) | One row per phone call the AI answered, the newest on top. Click one to listen to it and see the name, reason, day, time and number (`/calls/:id`); **Show everything** opens the conversation, the full note and the checks. |
| **Recordings** (`/recordings`) | Upload a file or record, then the list of everything (search, filter). Click one to open its transcript (`/r/:id`). |
| **Settings** (`/settings`) | Language, theme, AI models, phone answerer, usage, status, backup, shortcuts |

In the code, `frontend/src/App.tsx` lists every page, and components sit in folders named after the page
that uses them (`components/recordings`, `transcript`, `calls`, `settings`, `ui`).

## Configuration (`backend/.env`)

| Key | Default | Meaning |
| --- | --- | --- |
| `ELEVENLABS_API_KEY` | – | Required for transcription |
| `ELEVENLABS_STT_MODEL` | `scribe_v3` | Switch to `scribe_v2` if v3 does worse on your audio |
| `STT_LANGUAGE` | `ka` | Language sent to Scribe |
| `STT_DIARIZE` | `true` | Detect speakers |
| `DATABASE_URL` | – | `mysql+pymysql://scribe:...@127.0.0.1:3306/kartuli_scribe?charset=utf8mb4` |
| `STORAGE_DIR` | `../storage/audio` | Where audio files go |
| `MAX_UPLOAD_MB` | `500` | Upload size cap |
| `MAX_RECORDING_MINUTES` | `120` | Browser recording cap |
| `UNCERTAIN_LOGPROB_THRESHOLD` | `-1.0` | Words below this get a dotted underline |

## Tests

```powershell
cd backend; .\venv\Scripts\python.exe -m pytest -q
cd frontend; npx tsc -b
```

Backend tests cover word editing rules (replace/split/merge/insert/delete/restore/retime and
position renumbering), the SRT/VTT/TXT builders, and the API with a mocked ElevenLabs response.

### Testing without an ElevenLabs key

`.devtools/fake_elevenlabs.py` is a stand-in Scribe server that returns made-up Georgian words
spread over the audio's length. Run it, then add `ELEVENLABS_BASE_URL=http://127.0.0.1:8765` and
any non-empty `ELEVENLABS_API_KEY` to `backend\.env`:

```powershell
cd backend; .\venv\Scripts\python.exe ..\.devtools\fake_elevenlabs.py
```

## Phone answerer (calls)

The `phone_agent` folder answers phone calls in Georgian with the business info from Answerer settings,
and sends each finished call here; Gemini writes a call note that shows on the **Calls** page.
After every call the name, reason, time and number are listened to again three times. Green: every listen heard
the same (or you confirmed it). Yellow: please listen. Red: not understood or not said.
Setup and the three test stages: [phone_agent/README.md](phone_agent/README.md).
After updating, run `.\setup.ps1` once more (it adds the `call_notes` table).

**Test** (top right) opens a test call in a new tab: press Start and talk to the phone agent from the browser,
also from a phone held to the ear. See "Stage A2" in [phone_agent/README.md](phone_agent/README.md).

## Privacy

Audio and transcripts stay on this computer, except that audio is sent to ElevenLabs (HTTPS) to be
transcribed. The API key lives only in `backend\.env`, which git ignores; the browser never talks
to ElevenLabs directly. The backend listens on 127.0.0.1 only.
