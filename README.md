# Movie Recapper

**Turn a feature film into a short, vertical, Burmese-narrated recap video, on your own computer.**

Movie Recapper is a local web dashboard. It transcribes a film and finds its scenes. An LLM checks the story, plans the clips and writes the narration, and a Burmese voice reads it. The app then crops each clip to 9:16 with face tracking, adds your logo and copyright text, and exports a finished MP4.
Everything runs on your machine with native GPU acceleration: Metal and VideoToolbox on macOS, CUDA and NVENC on Ubuntu. Your API keys stay in the system keychain.

---

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Clean rebuild and moving between Mac and Ubuntu](#clean-rebuild-and-moving-between-mac-and-ubuntu)
- [Step-by-step guide](#step-by-step-guide)
- [Using the dashboard](#using-the-dashboard)
- [Pipeline](#pipeline)
- [AI providers and API keys](#ai-providers-and-api-keys)
- [Security](#security)
- [Configuration](#configuration)
- [Command line](#command-line)
- [Project structure](#project-structure)
- [Models](#models)
- [Development](#development)
- [Troubleshooting](#troubleshooting)
- [Roadmap](#roadmap)

---

## Features

| Area | What you get |
|---|---|
| **Workflow** | Two-step flow: **Scan & analyze**, then review and edit, then **Recap now**, then **Export** |
| **Job control** | Live step-by-step progress with **Pause / Resume**, **Stop after this step / Continue** and **Cancel** |
| **Transcription** | whisper.cpp (Metal) with Silero VAD, mlx-whisper, faster-whisper (CUDA) or the OpenAI API, picked by hardware |
| **Story** | Transcript quality report, LLM story check, outline, clip plan, and editable Burmese narration |
| **Weak transcripts** | Gaps shown on a timeline, your own plot summary, the movie title plus the AI's knowledge of the film, and an optional AI look at scene frames |
| **Look** | 9:16, 1:1, 4:5 or 16:9. Face-tracking crop, or the full picture on a blur, dark blur, fog, zoom, mirror, black or colour background |
| **Branding** | Logo in a circle, star, heart, hexagon or rounded shape with a coloured border, animated GIF logos, and copyright text (Burmese supported, optional slow drift), all with a **live preview** |
| **Audio** | edge-tts Burmese voice with effects. The film sound dips under the voice, and the voice starts in a gap in the dialogue |
| **Output** | Optional burned-in Burmese captions, GPU encoding, and export to any folder (it never overwrites) |
| **Privacy** | Runs locally. Keys are saved in the macOS Keychain and are never shown again |
| **Without AI** | "Algorithm only" mode builds a highlight recap from loudness, dialogue and scene changes |

---

## Requirements

| | macOS (Apple Silicon recommended) | Ubuntu |
|---|---|---|
| Python tooling | [uv](https://docs.astral.sh/uv/) | uv |
| Node.js | 20 or newer | 20 or newer |
| ffmpeg | `brew install ffmpeg` | `sudo apt install ffmpeg` |
| Captions and copyright text | `brew install ffmpeg-full` (it has libass) | an ffmpeg build with libass |
| Local transcription | `brew install whisper-cpp` | faster-whisper (`uv sync --extra nvidia`) |
| Burmese font | Noto Sans Myanmar or Padauk | `fonts-noto-core` or Padauk |

`./recap.sh` checks for each of these and tells you what's missing. It never installs system packages or drivers for you.

---

## Quick start

```bash
cd /Volumes/portable/movie-recapper
./recap.sh
```

The launcher:
1. checks your OS, GPU and tools;
2. installs the Python packages;
3. builds the dashboard if needed;
4. starts the server, prints the address and opens **http://127.0.0.1:8765**.

When the server is ready, the Terminal shows the address and port:

```
  ==================================================
   Movie Recapper dashboard is running
   Open in your browser:  http://127.0.0.1:8765
   Port: 8765   (Ctrl+C to stop)
  ==================================================
```

Press `Ctrl+C` to stop it. If the app is already running, `./recap.sh` shows the same address and opens the browser. If port 8765 is used by another program, it picks the next free port and shows that one. To choose a port yourself, set `RECAP_PORT` in `.env`.

| Command | Purpose |
|---|---|
| `./recap.sh` | Start and open the browser |
| `./recap.sh --no-open` | Start without opening the browser |
| `./recap.sh --check` | Print hardware, encoders and models found, then exit |
| `./build-no-cache.sh` | Clean rebuild of all installed packages (see below) |
| `./build-no-cache.sh --models` | Clean rebuild, and download any missing model files |
| `GEMINI_API_KEY= ./recap.sh` | Start with a key from your shell switched off (useful for testing without spending credit) |

**First run checklist**
1. **Settings**: paste at least one API key (Claude, OpenAI or Gemini), or leave them empty to use *Algorithm only*.
2. **Projects**: use **+ New project** to add a short test clip.
3. Click **Scan & analyze**, review the **Story** tab, set the **Look** tab, then click **Recap now** and **Export**.

---

## Clean rebuild and moving between Mac and Ubuntu

The project folder can live on an external drive that you move between a Mac and an Ubuntu computer.

**What is shared and what is not**

| | Where it lives | Shared between computers? |
|---|---|---|
| Code, `.env`, `data/`, `models/` | the project folder | ✅ yes: these work on both systems |
| Python packages | each computer's own disk: `~/.cache/movie-recapper/venv-<system>-<cpu>` | ❌ no: each computer has its own |
| Node packages | `frontend/node_modules/` | ❌ no: reinstalled automatically when the system changes |
| Built dashboard | `frontend/dist/` | ✅ yes: plain HTML and JavaScript |

Installed packages contain programs built for one system, so a Mac's packages don't run on Ubuntu and the other way round. That's why the Python packages stay on each computer, not on the drive. `./recap.sh` handles this by itself, so switching computers needs no extra step.

**`./build-no-cache.sh`: start fresh**

Like `docker compose build --no-cache`, it throws away the installed packages and builds them again for the computer you're on. Use it the first time on a new computer, or whenever something is broken (for example `ImportError` or `ModuleNotFoundError` when the server starts).

```bash
./build-no-cache.sh            # clean rebuild
./build-no-cache.sh --models   # clean rebuild, and download any missing model files
./recap.sh                     # then start the app
```

| It deletes and rebuilds | It never touches |
|---|---|
| this computer's Python packages | your code |
| `frontend/node_modules/`, `frontend/dist/` | `.env` (settings and keys) |
| `__pycache__/` folders | `data/` (projects and videos) |
| `._*` files macOS leaves on exFAT drives | `models/` |
| an old `.venv/` inside the project folder | |

On Ubuntu with an NVIDIA GPU it also installs the `nvidia` extra.

**exFAT drives.** Drives shared between macOS and Linux are usually exFAT. The scripts set `UV_LINK_MODE=copy` so uv copies files instead of linking them, which fails on exFAT. To keep the Python packages somewhere else, set `RECAP_VENV=/path/to/venv` before running either script.

---

## Step-by-step guide

The whole workflow is **Scan & analyze → edit the story → Recap now → Export**.

### 1. Start the app
```bash
cd /Volumes/portable/movie-recapper
./recap.sh
```
The browser opens **http://127.0.0.1:8765**. Keep the Terminal window open while you work; press `Ctrl+C` there to stop the app.

### 2. Add your API key (once)
Open **Settings** in the left menu, paste a Claude, OpenAI or Gemini key, and click **Save**. The app sends one tiny test request to check the key.
Without a key the app still works in *Algorithm only* mode: it picks highlight clips but writes no story or narration.

### 3. Create a project
On **Projects**, use the first card, **+ New project**:
1. Type a project name.
2. Drop a video on the card, click *choose a file*, or paste the file's path (best for large films, because nothing is copied).
3. Click **Create**. The project page opens.

### 4. Click 🔍 Scan & analyze
This processes the **whole film** automatically, one step after another:

> Extract audio → Transcribe → Detect scenes → Look at scenes *(only if switched on)* → Story check → Plan clips → Write narration

Watch it in the **Progress** tab. You don't need to click anything between steps. When it shows **Done ✓**, it stops and waits for you.

### 5. Review and edit the story
Open the **Story** tab:
- Read the narration written for each clip, change any line, and click **Save**.
- If the transcript quality is low, help the AI: add the movie title, tick *use what the AI knows about this film*, write a plot summary, or switch on *Look at scenes*. Then run **Scan & analyze** again with **redo** ticked (*Progress → Advanced*) so the story is rewritten with this help.
- Wrong subtitle lines can be fixed in the **Subtitles** tab. Like the hints above, they are used the next time **Scan & analyze** runs.

### 6. Choose the look (optional, once per project)
Open the **Look** tab and set the shape, background, logo and copyright text. Watch the preview on the right, then click **Save look**.

### 7. Click 🎬 Recap now
This runs automatically:

> Voice → Cut clips → Reframe (your Look) → Render → Stranger read

When it shows **Done ✓**, watch the result in **Results**.

### 8. Click ⬇ Export
The button at the top right turns green when the recap is ready. Click it, pick a folder in the Mac window, and the MP4 is copied there.

### Changing something later
Edit a line, change the voice, or change the look, click **Save**, then click **Recap now** again. Only what changed is remade:

| You changed | Recap now remakes |
|---|---|
| A narration line | That line's voice, then its clip (cut longer if the new voice is longer), then that part of the mix |
| Voice, speed, pitch or voice effects | All voices, then everything after them |
| The Look (background, logo, text, shape) | Every clip's picture, then the mix |
| Captions, ducking, quality | The mix and the final video |

> **Remember:** changes you don't save are not used. The Look tab warns *Unsaved changes*; on the Story tab, **Save** is enabled only while you have unsaved edits.

### What runs by itself, and when it stops
- **Skipped automatically** (shown with "–", and the job carries on): steps that need AI when no key is set, *Look at scenes* when it is switched off, and steps whose results already exist.
- **Stops on its own:**
  - a step fails: the error is shown, and **Continue from here** resumes once you have fixed the cause;
  - the story check finds big holes: add a plot summary, the movie title, or tick *continue anyway* in the Story tab, then click **Continue from here**.
- **Recap now never starts on its own** after Scan & analyze. That's deliberate, so you can edit the story first.
- **Pause / Resume**, **Stop after this step** and **Cancel** are there when you want to step in. The ▶ buttons under *Advanced* run a single step.

---

## Using the dashboard

### Projects
- The first card, **+ New project**, takes a name and a video. Drop a file, choose one (it is copied into the project), or paste a path (the file stays where it is, which suits large films).
- Each project card shows a status: *New*, *Analyzing…*, *Ready to edit*, *Rendering…*, *Paused* or *Done*.
- The **⋯** menu on a card opens or deletes the project.

### Project page

The buttons at the top of the page follow the workflow:

| Button | Enabled when | What it does |
|---|---|---|
| 🔍 **Scan & analyze** | no job is running | Extracts audio, transcribes, finds scenes, optionally looks at scenes, checks the story, plans the clips and writes the narration |
| 🎬 **Recap now** | a clip plan exists | Records the voice, cuts the clips, applies the Look, mixes, joins, and runs the stranger read |
| ⬇ **Export** | the recap exists | Opens the macOS folder picker and copies the MP4 there. An existing file is never overwritten: the copy gets " (2)" added |
| **⋯** | always | Browser download, a quick low-res preview of 2 clips, and project delete |

**Tabs**

| Tab | Contents |
|---|---|
| **Progress** | Live timeline of the current job: each step with a plain-language description, a progress bar, elapsed time and messages. An **Advanced** section runs single steps |
| **Story** | Transcript quality, help for the AI (movie title, film knowledge, look at scenes, plot summary), the story check, the outline, and narration you can edit line by line |
| **Look** | Shape, framing, background, burned-in subtitle cover, logo and copyright text, with a live preview (see below) |
| **Subtitles** | The video beside the SRT. Click a cue to seek, then edit its text or timing. The first save keeps `transcript.orig.srt` |
| **Settings** | Resolution, quality, encoder, captions, sound ducking, voice, clip count and target length |
| **Results** | Final and preview players, every part with its narration, and the stranger read |

### Job control

| Control | Behaviour |
|---|---|
| **Pause / Resume** | Freezes the running ffmpeg or whisper process immediately (SIGSTOP / SIGCONT). An AI request already in flight finishes first, then the job pauses |
| **Stop after this step** | Lets the current step finish cleanly, then stops. **Continue from here** runs only the remaining steps |
| **Cancel** | Stops the running process now and marks the job as cancelled |

Finished steps are never redone unless you tick **redo** in *Advanced*.

### Look and live preview

The preview re-renders 0.3 s after each change. It uses **the same code as the final render**, at low resolution, so what you see is what you get. **▶ 5 s clip** renders a short clip, which shows face tracking and drifting text in motion.

| Setting | Options |
|---|---|
| Shape | 9:16 · 1:1 · 4:5 · 16:9 |
| Framing | Crop and follow faces · Crop, centred · Fit the whole picture |
| Background (fit mode) | Blur · Dark blur · Fog / frosted · Zoom · Mirror · Black · Solid colour, with a strength slider |
| Burned-in subtitles | Leave them · Blur a band · Keep only a band (mirror the rest). You place the band on a real frame |
| Logo | PNG, JPG, WebP or **animated GIF** (loops for the whole video). Shape: original, circle, rounded square, star, hexagon or heart, with an optional coloured border. 6 positions, size, opacity. Can be saved as the default for new projects |
| Copyright text | Free text (Burmese works), 7 positions, size, opacity, colour, optional slow drift so it's harder to crop out |

#### Logo tips
- **Shapes** crop your image to the chosen shape, using its centre. Use a square-ish image for the best result. *Original* keeps the image as it is, including PNG transparency.
- **Border**: the slider sets its width, and the colour box next to it sets the colour. *none* means no border.
- **Animated GIF**: upload a `.gif` and it loops for the whole video, also inside a shape with a border. The Look tab marks it *animated GIF · loops in the video*. Use **▶ 5 s clip** to see it move; the still preview shows a single frame.
- **Default logo**: tick *also use for new projects* before uploading, and every new project starts with this logo.
- Uploading a new logo replaces the old one. Files up to 10 MB are accepted.

### When the transcript is incomplete

Whisper can miss speech under music or shouting, and it sometimes makes up lines. In those places the subtitles alone can't tell the whole story. The **Story** tab gives you four ways to fill the gaps:

1. **Transcript quality**: a score, dialogue coverage, minute-long gaps marked in red on a timeline (click one to watch it), repeated-line loops, and lines Whisper probably made up.
2. **Movie title + film knowledge**: the AI may fill gaps from what it reliably knows about the film. Anything it adds this way is marked *(from film knowledge)*.
3. **Look at scenes** (optional; uses more API credit): up to 120 key frames go to a vision model, starting with frames inside the gaps. It writes one line per scene.
4. **Plot summary**: your own summary, which the planner trusts over the subtitles.

After that, edit anything that's still wrong in the narration before you click **Recap now**.

### Deleting a project
- Delete removes `data/projects/<slug>/` (every file the app made, including `archive/`) and the project's database records.
- If the video was imported **by path**, the dialog asks whether to delete the original file too. That box is **off by default**.
- You confirm by typing the project name. A project with a running job can't be deleted until the job is cancelled.

> ⚠️ The **Demo** project's `movie.mp4` is stored inside its project folder, so deleting the demo deletes that movie.

---

## Pipeline

| # | Step | Description | Needs AI |
|---|---|---|:-:|
| 1 | Extract audio | 16 kHz mono WAV for Whisper. 24 kbps Opus chunks (under 24 MB) for cloud APIs | |
| 2 | Transcribe | whisper.cpp / mlx-whisper / faster-whisper / OpenAI, writing `srt/transcript.srt` | |
| 3 | Detect scenes | PySceneDetect cuts plus one frame per scene, in `scenes.json` and `thumbs/scenes/` | |
| 3b | Look at scenes | *Optional.* Scene frames go to a vision model in batches of 12, written to `scene_notes.json` | ✓ |
| 4 | Story check | Do the subtitles tell the whole story? Lists the gaps. Planning waits for a plot summary or "continue anyway" | ✓ |
| 5 | Plan clips | Outline (setup, problem, turn, ending), then N clips in story order, snapped to scene cuts and validated. *No AI:* loudness, dialogue and scene-change highlights | ✓* |
| 6 | Write narration | One Burmese paragraph per clip, sized to the clip at 14.3 characters/second | ✓ |
| 7 | Voice | edge-tts `my-MM-ThihaNeural`, −15% rate, −8 Hz pitch, bass + echo + loudnorm | |
| 8 | Cut clips | From the source. A clip grows if its voice runs longer | |
| 9 | Reframe | One encode per clip: crop or fit, background, subtitle cover, black-bar removal, logo, copyright text | |
| 10 | Render | Voice placed in a dialogue gap, film sound ducked, optional captions, GPU encode, joined into `recap_final.mp4` | |
| 11 | Stranger read | An AI that hasn't seen the film reads only the narration and dialogue, and reports whether the story makes sense | ✓ |

\* Without AI, *Plan clips* falls back to the highlight method.

Steps 1–6 make up **Scan & analyze**, and steps 7–11 make up **Recap now**.
Planning again moves the previous clips, narration and recap to `archive/<time>-replan/`.
A project with a hand-made clip list (the demo) is re-planned only when *redo* is ticked.

---

## AI providers and API keys

You can set keys for one or more providers. The app picks a provider automatically.

| Provider | Default model | Can see images |
|---|---|:-:|
| Claude (Anthropic) | `claude-opus-5-5` | ✓ |
| OpenAI | `gpt-4.1` | ✓ |
| Gemini (Google) | `gemini-3.5-flash-lite` | ✓ |
| Ollama (local) | `llama3.2:3b` | only vision models (llava, gemma3, qwen-vl…) |

- **Auto** (default): uses the first configured provider in `LLM_PRIORITY` order. If a call fails (bad key, no credit, network error), it tries the next one.
- **Pinned**: choose a single provider on the Settings page. It is used alone, with no fallback.
- **Algorithm only**: with no provider configured, the app still produces a highlight recap, without narration.

**Choosing a model:** each provider on the Settings page has a model menu, filled from the provider's own list of models.

| Choice | What it does |
|---|---|
| **Auto** (default) | Uses the model from `.env` (`GEMINI_MODEL` and so on). If the provider says that model is gone (HTTP 404, for example when Google retires a Gemini model), the app picks the newest stable model from the provider's list, remembers it and retries. This works for Gemini and Claude. For OpenAI and Ollama, pick a model by hand. |
| A model name | Always uses that model, with no switching. |

**Adding a key:** open **Settings**, paste the key, and click **Save**. The app sends one tiny test request to confirm the key works. Keys in `.env` also work. A key saved in Settings takes precedence.

---

## Security

| Concern | How it is handled |
|---|---|
| Key storage | macOS **Keychain**, service name `recapper`, encrypted with your login password (visible in Keychain Access). Without a keychain (e.g. a headless Linux server): Fernet-encrypted `data/secrets.enc`, whose key is `~/.config/recapper/secret.key` with permissions `600` |
| Key exposure | Write-only: no API endpoint ever returns a key. The UI shows only the last four characters and where the key came from |
| Logs | Anything that looks like an API key is masked before it is written |
| Network | The server listens on `127.0.0.1` only and rejects requests with any other `Host` header |
| Cross-site requests | Changes (POST / PUT / DELETE) and the live-progress WebSocket connection are refused when they come from another website's page |
| Files | The file endpoint serves only files inside the project folder. Delete only works on folders inside `data/projects/` |

Never commit `.env`. It is listed in `.gitignore`, together with `data/` and the model files.

---

## Configuration

`./recap.sh` creates `.env` from `.env.example` on first run.

| Variable | Default | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | empty | Provider keys. Optional if you save keys in Settings |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Local Ollama server. Counts as configured only while it is running |
| `LLM_PROVIDER` | `auto` | `auto` or a single provider name |
| `LLM_PRIORITY` | `claude,openai,gemini,ollama` | Auto-pick order |
| `CLAUDE_MODEL`, `OPENAI_MODEL`, `GEMINI_MODEL`, `OLLAMA_MODEL` | see above | Model per provider |
| `RECAP_PORT` | `8765` | Dashboard port |
| `RECAP_DATA_DIR` | `./data` | Projects and the SQLite database |
| `RECAP_MODELS_DIR` | `./models` | Model files |

Per-project settings (look, voice, quality, story options) are set in the dashboard and stored with each project.

---

## Command line

Every step is also available from the terminal. The CLI runs the same code as the dashboard.

```bash
uv run recapper projects                         # list projects
uv run recapper import /path/to/film.mp4         # add a project (file used in place)
uv run recapper recap-now  -p film               # full pipeline
uv run recapper preview    -p film               # first 2 clips at 360p -> recap_preview.mp4
```

| Command | Step |
|---|---|
| `extract -p film` | Extract audio |
| `transcribe -p film [--engine whisper_cpp] [--language zh] [--redo]` | Transcribe |
| `scenes -p film` | Detect scenes |
| `check -p film` | Story check (AI) |
| `plan -p film [--segments 12 --minutes 5] [--redo]` | Plan clips |
| `write -p film` | Write narration (AI) |
| `narrate -p film [--only 1 --only 3] [--redo]` | Voice |
| `cut -p film` | Cut clips |
| `reframe -p film [--ratio 9:16 --fill blur]` | Reframe |
| `recap -p film [--limit 2]` | Render (`--limit` writes the preview file instead) |
| `stranger -p film` | Stranger read (AI) |
| `serve [--port 8765] [--reload]` | Start the server only |

Each step skips outputs that already exist. Add `--redo` to make them again.
The original script-style commands (`vertical`, `mirror`, `all`) still work on the demo project.

---

## Project structure

```
recap.sh                     One-command launcher
pyproject.toml, uv.lock      Python package "recapper" (extras: mlx, nvidia)
backend/recapper/
  main.py                    FastAPI app; local-only guard; serves the built UI
  cli.py                     `recapper` command
  core/                      config (.env), SQLite tables, paths, secrets (Keychain / encrypted file)
  api/                       system, settings & keys, projects & jobs, story, look & export, WebSocket
  services/                  ffmpeg, hardware detection, model inventory, projects, export
  jobs/                      in-process job runner (pause / stop / cancel) and event bus
  pipeline/
    base.py                  Step interface and child-process control
    steps/                   one module per pipeline step
    story.py                 plan validation, transcript quality, prompt context
    brand.py                 logo and copyright-text overlay
    captions.py, options.py  Burmese captions, per-project defaults
    transcribe/              whisper.cpp, mlx, faster-whisper, OpenAI, SRT tools
  llm/                       Claude, OpenAI, Gemini, Ollama adapters and the auto-pick registry
frontend/                    React 19, TypeScript, Vite, Tailwind CSS
tests/                       pytest suite
models/                      whisper/, vad/, face/          (not in git)
data/                        recapper.db, projects/<slug>/  (not in git)
legacy/scripts/              original shell scripts, still runnable
docs/MOVED.md                where each file from the old whisper/ folder went
Dockerfile, compose.yaml     kept for a future cloud deployment
```

Each project folder `data/projects/<slug>/` contains:
- folders `source/`, `audio/`, `srt/`, `thumbs/`, `clips/`, `final/`, `narration/`, `recap_parts/`, `brand/` (logo and logo shapes), `preview/` and `archive/`;
- files `scenes.json`, `story_check.json`, `plan.json`, `narration.txt`, `recap_final.mp4` and `recap_preview.mp4`.

---

## Models

The app uses model files that are already on disk and **never downloads models by itself**.

| Model | Location | Size | Needed for |
|---|---|---|---|
| whisper.cpp large-v3-turbo | `models/whisper/ggml-large-v3-turbo.bin` | ~1.6 GB | Local transcription |
| Silero VAD | `models/vad/ggml-silero-v5.1.2.bin` | ~1 MB | Skipping silence during transcription |
| MediaPipe face detector | `models/face/blaze_face_full_range.tflite` | ~1 MB | Face-focused crop (Look preview, reframe) |
| mlx-whisper / faster-whisper small | `~/.cache/huggingface` (used when those extras are installed) | | Optional engines |

The files in `models/` live on the drive, and the same files work on both Mac and Ubuntu, so you download them only once.

To download the missing ones in one go, run `./build-no-cache.sh --models`. Or by hand:

```bash
mkdir -p models/whisper models/vad models/face
curl -L -o models/whisper/ggml-large-v3-turbo.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
curl -L -o models/vad/ggml-silero-v5.1.2.bin https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin
curl -L -o models/face/blaze_face_full_range.tflite https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_full_range/float16/latest/blaze_face_full_range.tflite
```

Optional engines: `uv sync --extra mlx` (Apple GPU; a large download that includes torch) and `uv sync --extra nvidia` (faster-whisper on Ubuntu).

---

## Development

```bash
uv run pytest                              # backend tests
uv run recapper serve --reload             # API on :8765 with auto-reload
cd frontend && npm run dev                 # UI on :5173, proxies /api and /ws to :8765
cd frontend && npm run build               # production build served by the API
```

The tests use a temporary data folder and an in-memory key store, so they never touch your projects or your Keychain.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Can't find the address of the dashboard | Look for the green *dashboard is running* box in the Terminal: it shows the URL and port |
| `address already in use` on port 8765 | `./recap.sh` now moves to the next free port by itself. To free 8765: `lsof -ti tcp:8765 \| xargs kill` |
| LLM test: `HTTP 404 ... model ... is no longer available` | The provider retired that model. Set the model menu in Settings to **Auto** (it switches by itself) or pick a newer model |
| Story tab has no narrative | The story steps haven't run, or failed because the LLM failed. Fix the LLM (Settings → **Test**), then click **Scan & analyze** again. Finished steps such as the transcript are reused |
| `FileNotFoundError: Face model not found in .../models/face` | The face model is missing: run `./build-no-cache.sh --models`, or use the face `curl` line in [Models](#models). No restart needed |
| `ImportError` / `ModuleNotFoundError` when the server starts | Installed packages are broken or from another system: run `./build-no-cache.sh` |
| Moved the drive to the other computer and the dashboard won't build | Run `./build-no-cache.sh` |
| "Copyright text needs an ffmpeg with libass" | `brew install ffmpeg-full`. It is used only for steps that draw text |
| Burmese text shows boxes | Install Noto Sans Myanmar or Padauk |
| "whisper-cli not found" | `brew install whisper-cpp`, or choose another engine in Settings |
| Brain shows *Algorithm only* | No key is set, or Ollama isn't running. Add a key in Settings and click **Test** |
| Export shows a path box instead of a folder window | The native picker is macOS-only. Type a folder path instead |
| Black strip or website text at the top of the picture | It's in the source video. In **Look**, choose *Keep only a band* and move the band past it |
| Old GPU (e.g. GTX 950, 2 GB) | large-v3 doesn't fit: use medium int8 or a cloud engine. Driver branch 580 is the last for GTX 900 cards, and the System page warns about 590+ |

---

## Roadmap

- RVC voice conversion
- AI removal of burned-in subtitles
- Docker / AWS GPU workers

> **Note:** OpenAI plans to retire timestamps for `whisper-1` on 2027-02-26. Local Whisper is the primary engine; the cloud engine is a backup.
