# CLAY — A Personal AI Assistant with Face ID

CLAY is a personal AI assistant I designed and built end to end for a single owner. It combines **LLM tool calling**, a **long-term memory system**, **local face authentication**, and a **sandboxed project mode** in one Flask web app.

It runs entirely on my own machine. The only external calls are to LLM and search APIs; biometric data never leaves the laptop.

> **Status:** personal project, self-hosted on Windows. About 25k lines of Python and 200+ automated tests.

<!-- Add a screenshot or GIF here, for example:
![CLAY chat](docs/screenshot-chat.png)
-->

---

## Highlights

| Area | What it does |
|---|---|
| **LLM orchestration** | Uses `gpt-oss-120b` through the Groq API, with automatic fallback to Cerebras, Gemini and Mistral when a provider is rate limited or times out. |
| **Tool calling** | Web search (Tavily, Jina, Firecrawl), a safe calculator, file and web page reading, and a set of project tools. |
| **Long-term memory** | Extracts facts about the owner, scores them, resolves conflicts, reinforces, consolidates, decays and expires them over time. |
| **Face ID** | Local face verification with OpenCV (YuNet + SFace) and a head-turn liveness check. No photos stored, only embeddings. |
| **Project mode** | Upload a ZIP/RAR/7Z/TAR, and CLAY reads, edits and syntax-checks the code inside an isolated folder. It never executes it. |
| **Scheduler** | Reminders, a morning summary, routine syntax checks and AI tasks that run on a schedule and arrive as notifications. |
| **Multimodal input** | Attach images (separate vision model) or documents (PDF, DOCX, TXT, MD, ZIP). |
| **Offline voice** | Indonesian male text-to-speech with Piper, running locally. |

---

## Architecture

```mermaid
flowchart LR
    U["Browser UI"] -->|"/api/chat"| W["Flask: web.py"]
    W --> F["Face ID gate<br/>face_auth.py"]
    W --> B["Brain: think()<br/>brain.py"]
    B --> M["Memory context<br/>retrieval + decision"]
    B --> T["Tools<br/>search, read, calculate"]
    B --> P["Project mode<br/>sandboxed folder"]
    B --> L{{"LLM providers"}}
    L --> G["Groq gpt-oss-120b"]
    L -. fallback .-> C["Cerebras / Gemini / Mistral"]
    B --> ML["Post-response learning<br/>memory lifecycle"]
    W --> S["Scheduler<br/>notifications"]
```

**Request flow**

1. The browser must pass the Face ID check before any chat endpoint responds.
2. `think()` in `src/brain.py` builds the prompt: personality, relevant memories, attachments and conversation history.
3. The model may call tools in a loop (search, read, project tools) until it has an answer.
4. If the primary provider is rate limited, the request is retried on the next provider automatically.
5. After the reply, a learning cycle updates memory importance and relevance.

---

## Feature details

### 1. Long-term memory

Memory is not a plain chat log. It is a small pipeline split into focused modules:

- **Extraction** (`memory_extractor.py`): pulls profile facts out of conversation.
- **Conflict rules** (`memory_conflict.py`): each fact type has a minimum confidence before it may overwrite an existing value. Names need much higher confidence than casual facts.
- **Metadata and scoring** (`memory_metadata.py`): confidence, usage count, reinforcement and time decay.
- **Retrieval and decision** (`intelligent_retrieval.py`, `memory_decision.py`): scores candidate memories and decides whether to *use*, *maybe use* or *skip* each one, using adaptive thresholds.
- **Learning** (`importance_learning.py`, `memory_feedback.py`, `relevance_evaluator.py`): learns which memories actually helped.
- **Lifecycle** (`memory_lifecycle.py`): creation, validation, update, reinforcement, consolidation, retrieval, decay, expiry, recovery and deletion.

### 2. Face ID (all local)

- **Detector:** YuNet. **Recognizer:** SFace. Both run through OpenCV, so no dlib or C++ compiler is needed.
- Only a numeric embedding is stored in `data/face/owner_face.json`, never a photo.
- **Liveness:** the user looks straight, turns the head slightly, then looks straight again. A flat photo barely changes the nose position relative to the eyes, a real 3D face does.
- **Lockout:** 5 failed attempts lock the system for 60 seconds, then the delay doubles up to 15 minutes. Attempts are logged without images.
- CLAY locks again when a new tab opens, the browser closes, the server restarts, after idle time (`CLAY_LOCK_MINUTES`), or on demand.

### 3. Project mode

A conversation can become a **project** with its own workspace folder.

- Upload ZIP, RAR, 7Z or TAR archives (up to 200 MB). Extraction guards against path traversal, absolute paths, symlinks and zip bombs, and skips junk folders such as `node_modules` and `.git`.
- CLAY can read, search, write and edit files with `project_*` tools, all locked to that one folder.
- It checks syntax for **Python, JSON, Lua and Luau**, then fixes its own mistakes (write → check → repair loop). **Code is never executed.**
- Project chats are isolated: they do not read or write the global memory.
- Natural-language delivery intent (send as ZIP or per file) is detected without calling the model, in 14 languages, including negation such as "don't zip".

### 4. Scheduler and notifications

| Type | Behavior |
|---|---|
| Reminder | Shows text at the set time, no model call. |
| Summary | Morning brief: today's schedule plus unfinished project plans. |
| Check | Routine syntax check on a project. |
| AI task | CLAY runs a prompt (for example "find the latest news about X") and stores the result. |

Repeat modes: once, daily, weekly on chosen days, or every N minutes. Results go to a notification inbox saved on disk, so reminders that fire while CLAY is locked still appear after unlocking.

### 5. Action tools (off by default)

`write_file`, `run_python` and `send_email` exist but are **disabled unless `ENABLE_ACTION_TOOLS=true`**. When enabled, `run_python` runs in a separate subprocess with a stripped environment (no API keys inherited) and a locked working directory. Email can only be sent to the owner's own address.

---

## Tech stack

- **Backend:** Python 3.12, Flask, Flask-Login, Flask-SQLAlchemy (SQLite)
- **LLM:** Groq (`openai/gpt-oss-120b`), with Cerebras, Gemini and Mistral through the OpenAI-compatible SDK
- **Search:** Tavily, Jina, Firecrawl
- **Vision / biometrics:** OpenCV (YuNet, SFace), Groq multimodal model for images
- **Voice:** Piper TTS (`id_ID-news_tts-medium`)
- **Documents:** pypdf, python-docx
- **Testing:** pytest

---

## Project structure

```
CLAY/
├── src/
│   ├── web.py                  # Flask app and API endpoints
│   ├── brain.py                # LLM orchestration, fallback, tool loop
│   ├── face_auth.py            # Face enrollment, verification, liveness
│   ├── project.py              # Sandboxed project mode and project tools
│   ├── project_check.py        # Syntax checker (Python, JSON, Lua/Luau)
│   ├── scheduler.py            # Scheduled tasks and notifications
│   ├── tools.py                # Search, read, calculate tools
│   ├── action_tools.py         # Optional action tools (disabled by default)
│   ├── memory_*.py             # Memory pipeline (see above)
│   ├── intent.py               # Multilingual delivery-intent detection
│   ├── vision.py, file_reader.py, tts.py
│   └── models.py, rate_limit.py, auth.py
├── web/templates/              # Frontend
├── scripts/                    # face_selftest.py, reset_face.py
├── tests/                      # 200+ pytest cases
├── config/settings.py
├── .env.example
└── JALANKAN_CLAY.bat           # Windows launcher
```

---

## Getting started (Windows)

**Requirements:** Python 3.12, a webcam, and API keys for Groq (required) plus Cerebras and Tavily (optional).

```bash
git clone https://github.com/nabielbreemer-art/CLAY.git
cd CLAY

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# edit .env and fill in GROQ_API_KEY, and optionally CEREBRAS_API_KEY, TAVILY_API_KEY
```

**Voice (optional):** CLAY speaks with a local Piper voice. Download the model once (with the venv active):

```bash
python -m piper.download_voices id_ID-news_tts-medium --data-dir models --download-dir models
```

If that command cannot find the voice, download `id_ID-news_tts-medium.onnx` and `.onnx.json` manually from [Hugging Face](https://huggingface.co/rhasspy/piper-voices/tree/main/id/id_ID/news_tts/medium) and put both files in the `models/` folder. Without the model, chat still works and only text-to-speech is unavailable.

Run it by double-clicking `JALANKAN_CLAY.bat`, or:

```bash
python src\web.py
```

The browser opens at `http://127.0.0.1:5000`. On first launch the face models (~39 MB) are downloaded and verified with SHA-256. Enroll your face once, then sign in.

**Useful scripts**

```bash
python scripts\face_selftest.py   # test camera and face detection
python scripts\reset_face.py      # reset a broken or forgotten face profile
python src\main.py                # terminal mode (also requires a face scan)
```

**Run the tests**

```bash
pytest
```

### Configuration

All settings live in `.env`. See `.env.example` for the full list. The most useful ones:

| Variable | Purpose |
|---|---|
| `GROQ_API_KEY` | Primary LLM provider (required). |
| `CEREBRAS_API_KEY` | Optional fallback when Groq is rate limited. |
| `TAVILY_API_KEY` | Optional web search. |
| `FACE_MATCH_THRESHOLD` | Face match strictness (default `0.42`, higher is stricter). |
| `FACE_LIVENESS` | Set `false` to disable the head-turn check. |
| `CLAY_LOCK_MINUTES` | Idle minutes before CLAY locks again. |
| `ENABLE_ACTION_TOOLS` | Enables `write_file`, `run_python`, `send_email`. Off by default. |

---

## Security notes and limitations

- The server listens on `127.0.0.1` only. Do not change it to `0.0.0.0`.
- The liveness check stops still photos and phone screens. It does **not** stop video replays or 3D masks. Treat it as personal-laptop security, not bank-level security.
- Anyone with access to your Windows account and project folder can delete the face data and enroll another face, so lock Windows as well.
- `.env`, `data/`, face models and logs are in `.gitignore`. Never commit them.
- Project-mode syntax checking for Luau is heuristic. Passing means the syntax looks reasonable, not that the logic is correct.

---

## What I learned

- Designing a provider-agnostic LLM layer with graceful fallback under rate limits.
- Building a memory system with confidence, decay and conflict resolution instead of simply appending chat history.
- Applying defense in depth to anything that touches files or code: sandboxed folders, safe archive extraction, stripped subprocess environments and opt-in dangerous tools.

---

## Author

**Nabiel** — AI & web developer. Feel free to open an issue or reach out through my GitHub profile.

---

## Ringkasan (Bahasa Indonesia)

CLAY adalah asisten AI pribadi untuk satu pemilik, dengan **Face ID lokal**, **memori jangka panjang**, **tool calling** (pencarian web, baca file), **mode proyek yang terisolasi**, dan **penjadwal tugas**. Berjalan di komputer sendiri; data wajah hanya berupa embedding dan tidak pernah dikirim keluar. Cara pasang ada di bagian *Getting started*.
