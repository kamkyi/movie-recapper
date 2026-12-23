# Movie Recapper

**Turn a feature film into a short, vertical, Burmese-narrated recap video, on your own computer.**

Movie Recapper is a local web dashboard. It transcribes a film and finds its scenes. An LLM checks the story, plans the clips, writes the narration, explains what viewers would miss and designs the effects, and a Burmese voice reads it. The app then crops each clip to 9:16 with face tracking, adds your logo and copyright text, and exports a finished MP4.
The video work runs on your machine with native GPU acceleration: Metal and VideoToolbox on macOS, CUDA and NVENC on Ubuntu. Your API keys stay in the system keychain.

---

## Contents

- [Features](#features)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Build, clean rebuild and moving between Mac and Ubuntu](#build-clean-rebuild-and-moving-between-mac-and-ubuntu)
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
- [What's new](#whats-new)
- [Roadmap](#roadmap)

---

## Features

| Area | What you get |
|---|---|
| **Workflow** | Two-step flow: **Scan & analyze**, then review and edit, then **Recap now**, then **Export** |
| **Job control** | Live step-by-step progress with **Pause / Resume**, **Stop after this step / Continue** and **Cancel** |
| **Transcription** | whisper.cpp (Metal) with Silero VAD, mlx-whisper, faster-whisper (CUDA, or CPU int8 on older GPUs) or the OpenAI API, picked by hardware |
| **Story** | Transcript quality report, LLM story check, outline, clip plan, and editable Burmese narration |
| **Kind of video** | **Story** retells the film. **Review** judges it, with short clips and longer comments |
| **Extra story lines** | Short spoken lines between clips (who, why, what was skipped, what it means), each with an animated card, stock video or a freeze frame |
| **Story design** | The AI picks a look, overlay, camera move, start effect and title for every clip and card, with its reason. Plain is the normal choice, and you can change everything |
| **Weak transcripts** | Gaps shown on a timeline, your own plot summary, the movie title plus the AI's knowledge of the film, and an AI look at scene frames that runs by itself only where the subtitles have holes |
| **AI per job** | Settings by category (Story, Scenes, Voice, Transcription, Sound, Video). Story writing uses Gemini, then Claude; scene pictures use a local Ollama vision model, else Gemini. Each step shows the AI and model it uses |
| **Hardware** | Detects the GPU and picks the faster device: NVENC / VideoToolbox for video, GPU or CPU for MediaPipe face tracking (measured on your machine), the right compute type for Whisper |
| **Look** | 9:16, 1:1, 4:5 or 16:9. Face-tracking crop, or the full picture on a blur, dark blur, fog, zoom, mirror, black or colour background |
| **Branding** | Logo in a circle, star, heart, hexagon or rounded shape with a coloured border, animated GIF logos, and copyright text (Burmese supported, optional slow drift), all with a **live preview** |
| **Audio** | Burmese narrator: free edge-tts voices, or **Gemini**, where the AI picks the narrator and a tone for each line from the story. The film sound dips under the voice, and the voice starts in a gap in the dialogue |
| **Output** | Optional burned-in Burmese captions, GPU encoding, and export to any folder (it never overwrites) |
| **Privacy** | The video never leaves your computer, except audio or scene pictures if you choose a cloud AI for them. Subtitles and story text go to the AI provider you choose, and narration text goes to the voice service (Microsoft or Google). Keys are saved in the system keychain (macOS Keychain, or the Linux keyring) and are never shown again |
| **Without AI** | "Algorithm only" mode builds a highlight recap from loudness, dialogue and scene changes |

---

## Requirements

| | macOS (Apple Silicon recommended) | Ubuntu |
|---|---|---|
| Python tooling | [uv](https://docs.astral.sh/uv/) (installed for you) | uv (installed for you) |
| Node.js | 20 or newer (installed for you with nvm) | 20 or newer (installed for you with nvm) |
| ffmpeg | installed for you with Homebrew | installed for you with apt (asks for your password once) |
| Captions and copyright text | `brew install ffmpeg-full` (it has libass) | an ffmpeg build with libass |
| Local transcription | `brew install whisper-cpp` | faster-whisper (installed for you on NVIDIA computers) |
| Local AI for scene pictures (optional) | [Ollama](https://ollama.com) | [Ollama](https://ollama.com): `curl -fsSL https://ollama.com/install.sh \| sh` |
| Burmese font | Noto Sans Myanmar or Padauk | `fonts-noto-core` or Padauk |

`./recap.sh` (and the build scripts) install uv, Node 20 and ffmpeg when they are missing, so a fresh computer needs only one command. They never install GPU drivers; the System page tells you which driver to install.

---

## Quick start

Download the [latest release](https://github.com/kamkyi/movie-recapper/releases) (or `git clone` the repo), then:

```bash
cd movie-recapper
bash recap.sh          # first time from a zip: use "bash", or run  chmod +x *.sh  once
```

That one command does everything on a fresh computer. The launcher:
1. checks your OS, GPU and tools, and installs uv, Node 20 and ffmpeg if they are missing;
2. installs the Python packages;
3. builds the dashboard if needed;
4. if [Ollama](https://ollama.com) is installed: starts it and downloads the vision model for *Look at scenes* (once);
5. starts the server, prints the address and opens **http://127.0.0.1:8765**.

The transcription and face models download by themselves the first time they are needed. To download everything up front, run `./build.sh` first.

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
| `./build.sh` | Install or update everything and download missing models, keeping what works (see below) |
| `./build-no-cache.sh` | Clean rebuild from scratch, for when something is broken (see below) |
| `GEMINI_API_KEY= ./recap.sh` | Start with a key from your shell switched off (useful for testing without spending credit) |

**First run checklist**
1. **Settings**: paste at least one API key (Claude, OpenAI or Gemini), or leave them empty to use *Algorithm only*.
2. **Projects**: use **+ New project** to add a short test clip.
3. Click **Scan & analyze**, review the **Story** tab, set the **Look** tab, then click **Recap now** and **Export**.

---

## Build, clean rebuild and moving between Mac and Ubuntu

The project folder can live on an external drive that you move between a Mac and an Ubuntu computer.

**What is shared and what is not**

| | Where it lives | Shared between computers? |
|---|---|---|
| Code, `.env`, `data/`, `models/` | the project folder | ✅ yes: these work on both systems |
| Python packages | each computer's own disk: `~/.cache/movie-recapper/venv-<system>-<cpu>` | ❌ no: each computer has its own |
| Node packages | `frontend/node_modules/` | ❌ no: reinstalled automatically when the system changes |
| Built dashboard | `frontend/dist/` | ✅ yes: plain HTML and JavaScript |
| Transcription model (faster-whisper) | `~/.cache/huggingface` | ❌ no: per computer |
| Ollama vision model | `~/.ollama` | ❌ no: per computer |

Installed packages contain programs built for one system, so a Mac's packages don't run on Ubuntu and the other way round. `./recap.sh` handles this by itself, so switching computers needs no extra step.

**Two build commands, three stages**

Like `docker compose build` and `docker compose build --no-cache`. Both take the same stage flags; with no flag they run all three stages.

| Stage | `./build.sh` (keeps what works, fast) | `./build-no-cache.sh` (from scratch) |
|---|---|---|
| `--backend` | Installs missing Python packages (and ffmpeg) | Deletes this computer's Python environment, `__pycache__/`, `._*` files, then downloads and installs every package again |
| `--frontend` | Installs Node packages if needed, rebuilds the dashboard | Deletes `node_modules/` and `dist/`, downloads the packages and builds again |
| `--models` | Downloads the models enabled in [`models.json`](#models) that are **missing**; never downloads twice | **Downloads every enabled model again** (for a broken model) |

```bash
./build.sh                          # first install, or after pulling new code
./build.sh --frontend               # only rebuild the dashboard
./build-no-cache.sh                 # something is broken: rebuild everything from scratch
./build-no-cache.sh --backend       # e.g. ImportError / ModuleNotFoundError when the server starts
./build-no-cache.sh --models        # a model is broken: download it again
./recap.sh                          # then start the app
```

`build-no-cache.sh` gets everything from the internet, not from the uv and npm caches. Package versions still come from `uv.lock` and `frontend/package-lock.json`.

Models enabled by default in `models.json`:

| Model | Used for | When |
|---|---|---|
| MediaPipe face detector (1 MB) | face-tracking crop | always |
| faster-whisper medium (1.5 GB) | transcription | Linux with the NVIDIA extra |
| whisper.cpp large-v3-turbo + Silero VAD (1.6 GB) | transcription | when `whisper-cli` is installed (macOS) |
| Ollama vision model, `RECAP_VISION_MODEL` (moondream, 1.7 GB) | *Look at scenes* | always (installs Ollama if it is missing) |

Neither script touches your code, `.env` (settings and keys) or `data/` (projects and videos). On Ubuntu with an NVIDIA GPU they also install the `nvidia` extra.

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

> Extract audio → Transcribe → Detect scenes → Look at scenes *(Auto: only where the subtitles have holes)* → Story check → Plan clips → Write narration → Story lines and design

Each AI step shows which AI and model it uses, for example *Look at scenes (AI vision) / Ollama · moondream* or *Write narration / Gemini · gemini-3.5-flash-lite*.

Watch it in the **Progress** tab. You don't need to click anything between steps. When it shows **Done ✓**, it stops and waits for you.

### 5. Review and edit the story
Open the **Story** tab:
- Read the narration written for each clip, change any line, and click **Save**.
- Check the **extra story lines** and the **design** of each clip: look, overlay, camera, start and title, with the AI's reason. Change or remove what you don't like.
- If the transcript quality is low, help the AI: add the movie title, tick *use what the AI knows about this film*, write a plot summary, or set *Look at scenes* to *Always*. Then run **Scan & analyze** again with **redo** ticked (*Progress → Advanced*) so the story is rewritten with this help.
- Wrong subtitle lines can be fixed in the **Subtitles** tab. Like the hints above, they are used the next time **Scan & analyze** runs.

### 6. Choose the look (optional, once per project)
Open the **Look** tab and set the shape, background, logo and copyright text. Watch the preview on the right, then click **Save look**.

### 7. Click 🎬 Recap now
This runs automatically:

> Voice → Cut clips → Reframe (your Look) → Cards and B-roll → Render → Stranger read

When it shows **Done ✓**, watch the result in **Results**.

### 8. Click ⬇ Export
The button at the top right turns green when the recap is ready. Click it, pick a folder in the folder window (Finder on a Mac, the GNOME/KDE folder chooser on Ubuntu), and the MP4 is copied there. It starts in your last export folder (first time: `~/Movies` on a Mac, `~/Videos` on Ubuntu) and never overwrites a file.

### Changing something later
Edit a line, change the voice, or change the look, click **Save**, then click **Recap now** again. Only what changed is remade:

| You changed | Recap now remakes |
|---|---|
| A narration line | That line's voice, then its clip (cut longer if the new voice is longer), then that part of the mix |
| Narrator engine, voice, speed, pitch or voice effects | All voices, then everything after them |
| The tone of a line (Gemini voice) | That line's voice, then its clip and part of the mix |
| The effects of a clip, or an extra line and its picture | That part only |
| The Look (background, logo, text, shape) | Every clip's picture, then the mix |
| Captions, ducking, quality | The mix and the final video |

> **Remember:** changes you don't save are not used. The Look tab warns *Unsaved changes*; on the Story tab, **Save** is enabled only while you have unsaved edits.

### What runs by itself, and when it stops
- **Skipped automatically** (shown with "–" and the reason, and the job carries on): steps that need AI when no key is set, *Look at scenes* when the subtitles already tell the whole story (for example *Not needed: the story reads fine from the subtitles (score 9/10, no gaps)*) or when it is off, and steps whose results already exist.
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
| 🔍 **Scan & analyze** | no job is running | Extracts audio, transcribes, finds scenes, optionally looks at scenes, checks the story, plans the clips, writes the narration and extra lines, and designs the effects |
| 🎬 **Recap now** | a clip plan exists | Records the voice, cuts the clips, applies the Look, makes the cards and B-roll, adds the effects, mixes, joins, and runs the stranger read |
| ⬇ **Export** | the recap exists | Opens the macOS folder picker and copies the MP4 there. An existing file is never overwritten: the copy gets " (2)" added |
| **⋯** | always | Browser download, a quick low-res preview of 2 clips, and project delete |

**Tabs**

| Tab | Contents |
|---|---|
| **Progress** | Live timeline of the current job: each step with a plain-language description, a progress bar, elapsed time and messages. An **Advanced** section runs single steps |
| **Story** | Transcript quality, help for the AI (movie title, film knowledge, look at scenes, plot summary), the story check, the outline, narration you can edit line by line, extra story lines, the design of each clip, and the tone of each line (Gemini voice) |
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
| 6b | Story lines and design | Extra spoken lines with their pictures, and the effects of every clip and card, in `extras.json` | ✓ |
| 7 | Voice | edge-tts `my-MM-ThihaNeural`, −15% rate, −8 Hz pitch, bass + echo + loudnorm. Or **Gemini**: narrator and tone per line chosen from the story, in `voice.json` ([Narrator voice](#narrator-voice)) | |
| 8 | Cut clips | From the source. A clip grows if its voice runs longer | |
| 9 | Reframe | One encode per clip: crop or fit, background, subtitle cover, black-bar removal, logo, copyright text | |
| 9b | Cards and B-roll | Pictures for the extra lines, and for the seconds when a voice is longer than its clip: animated cards, stock video, freeze frames | |
| 10 | Render | The effects of each clip, voice placed in a dialogue gap, film sound ducked, optional captions, GPU encode, joined into `recap_final.mp4` | |
| 11 | Stranger read | An AI that hasn't seen the film reads only the narration and dialogue, and reports whether the story makes sense | ✓ |

\* Without AI, *Plan clips* falls back to the highlight method.

Steps 1–6b make up **Scan & analyze**, and steps 7–11 make up **Recap now**.
Planning again moves the previous clips, narration and recap to `archive/<time>-replan/`.
A project with a hand-made clip list (the demo) is re-planned only when *redo* is ticked.

---

## AI providers and API keys

You can set keys for one or more providers. **Settings** has a category for each kind of job, and each category picks its own AI:

| Category | What the AI does | Auto order |
|---|---|---|
| **Story** | story check, clip plan, narration writing, stranger read | Gemini, then Claude (OpenAI, then local only if neither has a key) |
| **Scenes** | describes one picture per scene where the subtitles have holes | local Ollama vision model, then Gemini, Claude, OpenAI |

Each category can also be pinned to one provider ("Only Gemini", "Only Ollama"…). Scene **cuts** are always found locally with PySceneDetect.

| Provider | Default model | Can see images |
|---|---|:-:|
| Claude (Anthropic) | `claude-opus-5-5` | ✓ |
| OpenAI | `gpt-4.1` | ✓ |
| Gemini (Google) | `gemini-3.5-flash-lite` | ✓ |
| Ollama (local) | `llama3.2:3b` (text), `moondream` (scenes) | only vision models (moondream, llava, gemma3, qwen2.5vl…) |

- **Auto** (default): uses the first configured provider in the category's order. If a call fails (bad key, no credit, network error, or a reply that isn't valid JSON twice), it tries the next one. Busy errors (HTTP 429/500/503) and requests with no answer are retried first; Gemini on Auto then uses its next newest model for 10 minutes.
- **Pinned**: choose a single provider for a category. It is used alone, with no fallback.
- **Algorithm only**: with no provider configured, the app still produces a highlight recap, without narration.

**Choosing a model:** each provider on the Settings page has a model menu, filled from the provider's own list of models.

| Choice | What it does |
|---|---|
| **Auto** (default) | Uses the model from `.env` (`GEMINI_MODEL` and so on). If the provider says that model is gone (HTTP 404, for example when Google retires a Gemini model), the app picks the newest stable model from the provider's list, remembers it and retries. This works for Gemini and Claude. For OpenAI and Ollama, pick a model by hand. |
| A model name | Always uses that model, with no switching. |

**Local AI with Ollama:** install [Ollama](https://ollama.com). `./recap.sh` then starts it with the app, downloads `RECAP_VISION_MODEL` (default `moondream`) once, and stops it again when you quit. If a system Ollama service is already running without the model, the app runs its own on a spare port with your models instead of downloading them again. Small local models get one picture per request and a short prompt, because they break on long instructions and JSON. On an old GPU (e.g. GTX 950M) expect about 10 s per picture; the cloud is much faster.

**Adding a key:** open **Settings → AI keys & models**, paste the key, and click **Save**. The app sends one tiny test request to confirm the key works. Keys in `.env` also work. A key saved in Settings takes precedence.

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
| `PEXELS_API_KEY`, `PIXABAY_API_KEY` | empty | Free stock video for B-roll |
| `LLM_PROVIDER` | `auto` | `auto` or a single provider name |
| `LLM_PRIORITY` | `claude,openai,gemini,ollama` | Auto-pick order |
| `CLAUDE_MODEL`, `OPENAI_MODEL`, `GEMINI_MODEL`, `OLLAMA_MODEL` | see above | Model per provider |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | The Gemini narrator |
| `RECAP_PORT` | `8765` | Dashboard port |
| `RECAP_DATA_DIR` | `./data` | Projects and the SQLite database |
| `RECAP_MODELS_DIR` | `./models` | Model files |
| `RECAP_OLLAMA` | `auto` | `off`: `recap.sh` never starts Ollama |
| `RECAP_VISION_MODEL` | `moondream` | Local vision model for *Look at scenes* (e.g. `qwen2.5vl:3b`). Used by the `ollama-vision` entry in `models.json` |

**Settings page:** app-wide choices (which AI per category, face tracking on GPU or CPU, transcription engine) and the **defaults for every project** (story length, voice, sound mix, video quality…). Each project starts from these defaults and can change any value for itself in its own Settings tab ("this project only"); **Defaults** there goes back to the app-wide values. The Look tab (shape, crop, background, logo, text) stays per project.

### Extra story lines and B-roll

After the narration, the AI reads the recap like a viewer who never saw the film and adds short spoken lines between the clips: **who** someone is, **why** they act, **what was skipped**, or **what it means**. Each line gets its own picture instead of film footage:

- **Cards drawn by the app:** who is who, timeline, place, big text. No downloads, works offline.
- **Stock video** from Pexels or Pixabay, with a free key (Settings → AI keys & models). Clips are kept in `data/broll/`, so nothing is downloaded twice, and `broll_credits.txt` in the project lists the source, author and license page of each one. Check the license before you publish.
- **Freeze frame + name:** the film stops on the last frame, with a name plate. Only you can choose this one, in the **Story** tab: the AI does not see who is in the frame and could name the wrong person.

Edit, add or remove lines in the **Story** tab. In Settings you can switch them off or change their length (default: up to 20% of the narration). When a voice is longer than its clip, stock video fills the gap; without a key, or with *Freeze the last frame* chosen, the last frame continues with a slow zoom.

### Story design

In the same step the AI designs every film clip and card from the story, and writes its reason for each choice:

| Effect | Choices |
|---|---|
| Look | clean, *cinema* (fine grain), *old film* (the past), *noir* (crime, secrets), *cold* (fear, loss), *warm* (love, hope), *dream* |
| Overlay | none, light leak, bokeh, dust, embers, rain, snow, or your own files |
| Camera | still, slow zoom in, slow zoom out, shake |
| Start | plain cut, from black, white flash, glitch, rewind (the scene runs backwards for a second first) |
| Title | a few animated words, such as a new time or place |

Plain is the normal choice. **Settings → Video → Effects** sets how much the AI may use: off, subtle, medium or strong. Change any choice in the **Story** tab. Your own overlays go in `data/overlays/`: `.mp4` or `.mov` on a black background, or a transparent `.gif`. The AI sees them by file name.

### Review mode

Settings → Story → **Kind of video: Review** makes a review instead of a retelling: clips of 5-12 seconds, film footage limited to about a third of the target length, narration that judges what is on screen, and longer comments over cards and B-roll. After switching, run **Scan & analyze** again with *redo*. It uses less of the film, but it does not guarantee that a video is fair use: that depends on the content and on the law where you publish. The same goes for effects, grain and overlays: they are style only.

### Narrator voice

Settings → Voice → **Narrator engine**:

| Engine | Sound | Cost |
|---|---|---|
| **edge-tts** (default) | Microsoft voices Thiha and Nilar, one tone for every line. You set rate, pitch and effects | Free, online |
| **Gemini** | Acts the story. The AI picks one of 30 narrators for the film (or you pick), and a tone for each line, such as *"quiet and tense, almost whispering"* | Needs a Gemini key; see [Google's prices](https://ai.google.dev/gemini-api/docs/pricing) |

- Tones are written the first time you render with Gemini, so projects you already have work without a new analysis. Edit them in the **Story** tab: only changed lines are recorded again, and *redo* keeps the tones you wrote.
- If Google's usage limit is reached, the step stops and finished lines are kept. Run it again later.
- Gemini gives no sentence times, so captions are matched to the pauses in the voice.
- Whisper can't be a narrator: it only turns speech into text.
- Listen to a preview before you render a whole film.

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
| `explain -p film` | Extra story lines and story design (AI) |
| `narrate -p film [--only 1 --only 3] [--redo]` | Voice |
| `cut -p film` | Cut clips |
| `reframe -p film [--ratio 9:16 --fill blur]` | Reframe |
| `broll -p film` | Cards and stock video for the extra lines |
| `recap -p film [--limit 2]` | Render (`--limit` writes the preview file instead) |
| `stranger -p film` | Stranger read (AI) |
| `serve [--port 8765] [--reload]` | Start the server only |

Each step skips outputs that already exist. Add `--redo` to make them again.
The original script-style commands (`vertical`, `mirror`, `all`) still work on the demo project.

---

## Project structure

```
recap.sh                     One-command launcher (also starts / stops Ollama)
build.sh                     Build or update: --backend --frontend --models (keeps what works)
build-no-cache.sh            Clean rebuild, same stages (deletes and rebuilds / re-downloads)
models.json                  Which models to download (true / false / auto)
scripts/recap-env.sh         Shared setup: per-computer venv, installs uv / Node 20 / ffmpeg if missing
scripts/build-lib.sh         The build stages used by both build scripts
pyproject.toml, uv.lock      Python package "recapper" (extras: mlx, nvidia)
backend/recapper/
  main.py                    FastAPI app; local-only guard; serves the built UI
  cli.py                     `recapper` command
  core/                      config (.env), SQLite tables, paths, secrets (Keychain / encrypted file)
  api/                       system, settings & keys, projects & jobs, story, look & export, WebSocket
  services/                  ffmpeg, hardware detection, face device (GPU/CPU), models (models.json), projects, export,
                             stock video (Pexels / Pixabay), Gemini speech
  jobs/                      in-process job runner (pause / stop / cancel) and event bus
  pipeline/
    base.py                  Step interface and child-process control
    steps/                   one module per pipeline step
    story.py                 plan validation, transcript quality, prompt context
    brand.py                 logo and copyright-text overlay
    captions.py, options.py  Burmese captions, per-project defaults
    extras.py, cards.py      extra story lines and the design file; animated cards and titles
    film.py                  effects: looks, grain, overlays, camera moves, starts
    voice.py                 Gemini narrator: voice and tones from the story
    transcribe/              whisper.cpp, mlx, faster-whisper, OpenAI, SRT tools
  llm/                       Claude, OpenAI, Gemini, Ollama adapters, auto-pick registry, AI per task (tasks.py)
frontend/                    React 19, TypeScript, Vite, Tailwind CSS
tests/                       pytest suite
models/                      whisper/, vad/, face/          (not in git)
data/                        recapper.db, projects/<slug>/, broll/, overlays/  (not in git)
legacy/scripts/              original shell scripts, still runnable
docs/MOVED.md                where each file from the old whisper/ folder went
Dockerfile, compose.yaml     kept for a future cloud deployment
```

Each project folder `data/projects/<slug>/` contains:
- folders `source/`, `audio/`, `srt/`, `thumbs/`, `clips/`, `final/`, `narration/`, `broll/`, `recap_parts/`, `brand/` (logo and logo shapes), `preview/` and `archive/`;
- files `scenes.json`, `story_check.json`, `plan.json`, `narration.txt`, `extras.json`, `voice.json`, `broll_credits.txt`, `recap_final.mp4` and `recap_preview.mp4`.

---

## Models

**`models.json` decides which models are downloaded.** Change `"pull"`, then run `./build.sh --models`:

| `"pull"` | Meaning |
|---|---|
| `true` | Download it. For `faster-whisper` and `mlx-whisper`, `--backend` also installs the Python engine. For Ollama models, `--models` also installs Ollama if it is missing |
| `false` | Never download it (not by the build scripts, `./recap.sh`, or the app). A model already on disk is not deleted and can still be used |
| `"auto"` | Download it only if this computer can use it (`whisper-cli`, an NVIDIA GPU or Ollama is there) |

```bash
./build.sh --models             # download the enabled models that are missing
./build-no-cache.sh --models    # download every enabled model again
./build.sh --backend --models   # after enabling mlx-whisper: install the engine too
```

To add a model, copy an entry and change it. Each entry has a `type`:

| `"type"` | Needs | Saved in |
|---|---|---|
| `file` | `url` and `path` (below `models/`); `needs`: a program that `"auto"` looks for | `models/` |
| `faster-whisper`, `mlx` | `model`: the Hugging Face name, e.g. `Systran/faster-whisper-small` | `~/.cache/huggingface` |
| `ollama` | `model`: the Ollama name, e.g. `qwen2.5vl:3b` | `~/.ollama` |

`${NAME:-default}` takes the value from `.env`. When several transcription models of one engine are on disk, the app uses the largest, so delete the big one if you want a smaller one. The face model and the faster-whisper model also download by themselves on first use, unless they are off.

| Model | Location | Size | Needed for |
|---|---|---|---|
| whisper.cpp large-v3-turbo | `models/whisper/ggml-large-v3-turbo.bin` | ~1.6 GB | Local transcription |
| Silero VAD | `models/vad/ggml-silero-v5.1.2.bin` | ~1 MB | Skipping silence during transcription |
| MediaPipe face detector | `models/face/blaze_face_full_range.tflite` | ~1 MB | Face-focused crop (Look preview, reframe) |
| faster-whisper medium | `~/.cache/huggingface` | ~1.5 GB | Transcription on Linux (NVIDIA extra) |
| Ollama vision model (`moondream`) | `~/.ollama` | ~1.7 GB | *Look at scenes* on this computer (optional) |
| mlx-whisper large-v3-turbo | `~/.cache/huggingface` | ~1.6 GB | Optional engine on Apple Silicon (off by default) |
| Ollama text model (`llama3.2:3b`) | `~/.ollama` | ~2 GB | Story and narration without a cloud AI (off by default) |

The files in `models/` live on the drive, and the same files work on both Mac and Ubuntu, so you download them only once.

To download the missing ones in one go, run `./build.sh --models`. Or by hand:

```bash
mkdir -p models/whisper models/vad models/face
curl -L -o models/whisper/ggml-large-v3-turbo.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
curl -L -o models/vad/ggml-silero-v5.1.2.bin https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin
curl -L -o models/face/blaze_face_full_range.tflite https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_full_range/float16/latest/blaze_face_full_range.tflite
```

Optional engines: set `mlx-whisper` (Apple GPU; a large download that includes torch) or `faster-whisper` to `true` in `models.json`, then run `./build.sh --backend --models`.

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
| Gemini `HTTP 503 ... high demand`, `429` or a timeout | Google is busy, or your limit for that model is used up. With the model on **Auto**, the app tries again and then uses the next Gemini model for 10 minutes. If all are busy, click **Continue from here** later |
| LLM test: `HTTP 404 ... model ... is no longer available` | The provider retired that model. Set the model menu in Settings to **Auto** (it switches by itself) or pick a newer model |
| Story tab has no narrative | The story steps haven't run, or failed because the LLM failed. Fix the LLM (Settings → **Test**), then click **Scan & analyze** again. Finished steps such as the transcript are reused |
| `FileNotFoundError: Face model not found in .../models/face` | The app now downloads it on first use. Offline? Run `./build.sh --models` when you are online |
| A model seems broken or half-downloaded | `./build-no-cache.sh --models` downloads the enabled models again |
| `ImportError` / `ModuleNotFoundError` when the server starts | Installed packages are broken or from another system: run `./build-no-cache.sh --backend` |
| Moved the drive to the other computer and the dashboard won't build | Run `./build-no-cache.sh` |
| `Permission denied` running a `.sh` file (downloaded zip) | Run it with `bash recap.sh`, or `chmod +x *.sh` once |
| Look tab: `Unsupported channel layout "38 channels"` / `Number of bands exceeds limit` | Fixed in 1.0.1: the film's AC-3 audio is labelled AAC; the app now decodes it correctly |
| `Requested int8 compute type, but the target device or backend do not support efficient int8 computation` | Fixed in 1.0.1: GPUs older than GTX 10xx (e.g. GTX 950M) transcribe on the CPU in int8 instead |
| `write_narration: The LLM did not return valid JSON` | Fixed in 1.0.1: Gemini uses structured output; a provider that keeps sending bad JSON hands the job to the next one |
| Settings → Scenes: *Ollama is not running* | Start the app with `./recap.sh` (it starts Ollama), or pick Auto / Gemini |
| `Ollama: HTTP 500 ... unexpected EOF` in *Look at scenes* | Ollama ran out of memory after about 50 pictures. Fixed after 1.0.2: update the app and restart it |
| *Look at scenes* is slow or vague with moondream | Small local models on old GPUs are slow (~10 s per picture). Pin Scenes to Gemini, or try `RECAP_VISION_MODEL=qwen2.5vl:3b` on a faster GPU |
| "Copyright text needs an ffmpeg with libass" | `brew install ffmpeg-full`. It is used only for steps that draw text |
| `The Gemini voice needs a Gemini API key` | Add the key in Settings → AI keys & models, or set the narrator engine back to edge-tts |
| `Gemini voice: usage limit reached` | Finished lines are kept. Run **Recap now** again later |
| Extra lines show a text card instead of stock video | Add a free Pexels or Pixabay key in Settings → AI keys & models |
| No extra lines or effects on an older project | Run **Scan & analyze**, or only *Story lines and design* under *Progress → Advanced* |
| A freeze frame is dark or misses the face | It uses the last frame of the clip before it. Pick another picture for that line in the **Story** tab |
| Burmese text shows boxes | Install Noto Sans Myanmar or Padauk |
| "whisper-cli not found" | `brew install whisper-cpp`, or choose another engine in Settings |
| Brain shows *Algorithm only* | No key is set, or Ollama isn't running. Add a key in Settings and click **Test** |
| Export shows a path box instead of a folder window | No folder window available (Ubuntu needs `zenity` or `kdialog`, and the app must be started from your desktop session). Type a folder path; a new folder inside an existing one is created |
| Black strip or website text at the top of the picture | It's in the source video. In **Look**, choose *Keep only a band* and move the band past it |
| Old GPU (e.g. GTX 950/950M) | The app picks for you: NVENC for video, CPU int8 for transcription (faster-whisper's GPU code needs a GTX 10xx or newer), and whichever of CPU/GPU measured faster for face tracking. Driver branch 580 is the last for GTX 900 cards, and the System page warns about 590+ |

---

## What's new

**After 1.0.2** (on `main`)
- *Look at scenes* no longer runs out of memory with a local Ollama model
- Gemini: a request with no answer is sent again, and when a model is overloaded or its limit is used up, Auto uses the next one for 10 minutes
- Gemini narrator: every line now gets its own tone (the lines over the clips were read in a neutral tone)
- The AI introduces people on a card, no longer on a film frame, where it could name the wrong person

**1.0.2**
- **Story design:** the AI picks a look, overlay, camera move, start effect (with rewind) and title for each clip and card, with its reason. Off, subtle, medium or strong
- **Extra story lines** explain who, why, what was skipped and what it means, over animated cards, stock video (Pexels / Pixabay) or freeze frames
- **Review mode:** short clips and longer comments that judge the film instead of retelling it
- **Gemini narrator:** voice and tone of each line set from the story, editable
- When a voice is longer than its clip, stock video or a slowly moving frame fills the gap
- **`models.json`** decides which models are downloaded. `./build.sh --models` fetches only the missing ones; `./build-no-cache.sh` downloads and builds everything again. Ollama is installed if a model needs it
- Not yet tried with the real service: stock video downloads

**1.0.1**
- Two build commands with stages: `./build.sh` and `./build-no-cache.sh`, each with `--backend`, `--frontend`, `--models`. A fresh computer needs only `./recap.sh` (uv, Node 20 and ffmpeg are installed for you)
- Ollama starts and stops with `./recap.sh` and downloads the vision model once; local models describe scenes one picture at a time
- Each AI step shows the AI and model it uses
- Fixes: Gemini JSON errors in *Write narration* (structured output, retries on busy errors), int8 error on older NVIDIA GPUs, AC-3 audio mislabelled as AAC, export folder window on Ubuntu, face model missing on a new computer

**1.0.0**: first stable release for macOS and Ubuntu.

---

## Roadmap

- RVC voice conversion
- AI removal of burned-in subtitles
- Docker / AWS GPU workers

> **Note:** OpenAI plans to retire timestamps for `whisper-1` on 2027-02-26. Local Whisper is the primary engine; the cloud engine is a backup.
