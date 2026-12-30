# Movie Recapper

StoryMaker project isolation: each project is stored under `data/storymaker/{projectId}`.
Each main-video render has a unique `renders/{renderId}` directory and a persisted
history record (`projectId`, `renderId`, `status`, `outputFileId`, `outputFileUrl`,
`createdAt`). `outputFileId` is a local relative file identifier, not a Google Drive ID.
`GET /api/story-maker/projects/{projectId}/renders` returns only that project's history;
the rendered-video endpoint accepts `?render_id=...`. Failed renders do not become
successful exports. Only one main render runs at a time to limit memory use.

Deletion requires UI confirmation (API: `DELETE /api/story-maker/projects/{projectId}?confirmed=true`).
It permanently removes local project files, retains the manifest on media-deletion
failure for retry, and refuses deletion during a main render. The project list is
authoritative on the server; deleted projects are removed from per-project browser caches.

Use a StoryMaker card's **⋯ → Delete project** menu to open the local deletion
confirmation dialog. Cancel leaves the project intact; errors remain in the dialog
with a retry option. The selected project's browser cache is removed on success.
Deletion concerns local storage only; no Google Drive API is involved.

Camera and microphone access is opt-in: **Enable camera preview** in Prepare, or
**Start recording** in Record. Both devices turn off after stopping a recording,
leaving the camera screen, hiding the browser tab, or saving and exiting. A late
permission response is released immediately if the camera session was cancelled.
Returning to the app does not automatically reopen the camera.
The application is single-user and local-first with host/origin checks; it has no
multi-user authentication or ownership model and must not be exposed as a shared service.

**Turn a feature film into a short, vertical, narrated recap video, on your own computer.**

The local **Media workspace** opens to a tablet-style app launcher. Use **Movie Recapper** for narrated film recaps, **Subtitle Editor** to edit SRT files in your browser, or **Lip Sync Studio** to make a talking video from a photo and dialogue.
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
| **Story** | Transcript quality report, LLM story check, outline, explainable three-option cold open, clip plan, and editable narration in the selected language |
| **Kind of video** | **Story** retells the film. **Review** judges it, with short clips and longer comments |
| **Extra story lines** | Short spoken lines between clips (who, why, what was skipped, what it means), each with an animated card, stock video or a freeze frame |
| **Story design** | The AI picks a look, overlay, camera move, start effect and title for every clip and card, with its reason. Plain is the normal choice, and you can change everything |
| **Weak transcripts** | Gaps shown on a timeline, your own plot summary, the movie title plus the AI's knowledge of the film, and an AI look at scene frames that runs by itself only where the subtitles have holes |
| **AI per job** | Settings by category (Story, Scenes, Voice, Transcription, Sound, Video). Story writing uses Gemini, then Claude; scene pictures use a local Ollama vision model, else Gemini. Each step shows the AI and model it uses |
| **Hardware** | Detects the GPU and picks the faster device: NVENC / VideoToolbox for video, GPU or CPU for MediaPipe face tracking (measured on your machine), the right compute type for Whisper |
| **Look** | 9:16 (1080×1920 by default), 1:1, 4:5 or 16:9. Face-tracking crop, or the full picture on a blur, dark blur, fog, zoom, mirror, black or colour background |
| **Branding** | Logo in a circle, star, heart, hexagon or rounded shape with a coloured border, animated GIF logos, and copyright text (Burmese supported, optional slow drift), all with a **live preview** |
| **Audio** | Narration in Burmese, English, Mandarin Chinese, or Thai with free edge-tts voices, or **Gemini**, where the AI picks the narrator and a tone for each line from the story. The film sound dips under the voice, and the voice starts in a gap in the dialogue |
| **Output** | Optional burned-in captions with configurable font, size, color, outline, shadow and position; a short hook overlay, GPU encoding, and export to any folder (it never overwrites) |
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

Press `Ctrl+C` to stop a foreground run. If the app is already running, `./recap.sh` shows its address and opens the browser when it is ready. If port 8765 is used by another program, Recapper picks a nearby free port. To choose a port yourself, set `RECAP_PORT` in `.env`.

### Compose-style commands

`./recap` and `bash recap.sh` accept the same commands. To type `recap` from any directory, add an alias such as `alias recap='bash /path/to/movie-recapper/recap.sh'` to your shell configuration.

| Command | Purpose |
|---|---|
| `./recap` or `./recap up` | Start in the foreground and open the browser |
| `./recap up -d` or `./recap start` | Start in the background without opening a browser |
| `./recap up --no-open` | Start in the foreground without opening the browser |
| `./recap build` | Build the backend and frontend and pull missing models |
| `./recap build --no-cache` | Clean rebuild of the backend, frontend, and enabled models |
| `./recap build frontend` | Build only the frontend. `backend` and `models` are also valid stages |
| `./recap pull` | Pull missing models enabled in `models.json` |
| `./recap setup lip-sync` | Set up and verify the offline portrait renderer |
| `./recap setup dialogue` | Set up local Bandit dialogue isolation |
| `./recap ps` | Show the dashboard URL and the status of the app and Ollama |
| `./recap logs -f` | Follow the dashboard log. Use `./recap logs ollama` for Ollama started by Recapper |
| `./recap stop` or `./recap down` | Stop the stack. External Ollama services continue running |
| `./recap restart` | Stop the stack and start it again in the background |
| `./recap --check` | Print hardware, encoders and models found, then exit |
| `GEMINI_API_KEY= ./recap.sh` | Start with a key from your shell switched off (useful for testing without spending credit) |

These commands manage the native FastAPI and optional Ollama services. Native execution keeps VideoToolbox and Metal available on macOS, and CUDA and NVENC available on supported Ubuntu machines. The repository's `compose.yaml` belongs to an earlier RecapForge stack.

On a fresh machine, run `./recap build` in a terminal before starting in the background so the package manager can prompt if needed. Dashboard and Ollama logs live in `data/logs/`.

**First run checklist**
1. **Settings**: paste at least one API key (Claude, OpenAI or Gemini), or leave them empty to use *Algorithm only*.
2. Open **Movie Recapper** from Home and use **New project** to add a short test clip.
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

Use `./recap build` or `./recap build --no-cache`. Both run all three stages by default. The equivalent `build.sh` and `build-no-cache.sh` entry points still accept `--backend`, `--frontend`, and `--models`.

| Stage | `./build.sh` (keeps what works, fast) | `./build-no-cache.sh` (from scratch) |
|---|---|---|
| `--backend` | Installs missing Python packages (and ffmpeg) | Recreates the selected Python environment, clears backend and test bytecode caches, and reinstalls the packages |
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
Open **Settings → AI keys & models**, paste a Claude, OpenAI or Gemini key, and click **Save**. The app sends a small test request to check the key.
Without a key the app still works in *Algorithm only* mode: it picks highlight clips but writes no story or narration.

### 3. Create a project
From Home, open **Movie Recapper** and use the **New project** card:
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

### Home

| App | Use it to |
|---|---|
| **Movie Recapper** | Open projects, analyze a film, review the story, and render a recap. The project list is at `/projects`, and existing `/p/<slug>` links still open directly. |
| **Subtitle Editor** | Open or paste SRT text, edit cues, apply a positive or negative timing shift, and download the revised file. The editor works in the browser and doesn't upload your subtitles. |
| **Lip Sync Studio** | Animate a portrait from dialogue or a recording. Add captions, a cutaway, motion, and an overlay, then download an MP4. |
| **Settings** | Search for controls and manage recap workflow defaults, output settings, and provider connections. |
| **System** | Check your hardware, encoders, and installed models. |

Use **Home** in the workspace navigation to return to the launcher.

### Lip Sync Studio

Set up [TalkingHead](https://github.com/Ampixa/talkinghead) once. The installer puts the engine in an isolated environment under `data/studio-toolchain/`, downloads its weights, and checks that it can render offline.

```bash
./recap setup lip-sync
brew install espeak-ng                  # optional offline speech on macOS
# Ubuntu: sudo apt install espeak-ng
```

1. From Home, open **Lip Sync Studio** and choose a front-facing portrait. Paste **Dialogue**, or draft it from a title or brief with Ollama, Gemini, Claude, or GPT. The platform and target length guide the draft, which you can edit.
2. Choose **Local voice** for eSpeak NG, **Voice recording** to use your own audio, or **Gemini TTS** for cloud speech. Burmese is the default language. With a recording, you can paste the transcript for captions or use an installed local Whisper engine.
3. Under **Cutaways & animation**, pick a filter and camera move or ask the selected writing model for an edit plan. Ollama can also use the portrait's lighting and framing when a local vision model is available. Use the suggested animated text card, upload your own B-roll to replace it, and choose an overlay preset or upload an animated GIF. The render keeps the speech track while B-roll is playing.
4. Select `9:16`, `1:1`, `4:5`, or `16:9` and choose **Render video**. Download the MP4 and its SRT. Finished files are kept under `data/studio/renders/` by default.

**Local** is selected by default for lip sync. To use D-ID, add a key under **Settings → AI keys & models** and explicitly confirm the portrait and speech upload in Studio. Selecting a cloud writer sends your brief or dialogue, and selecting Gemini TTS sends the dialogue text. The local portrait engine accepts speech in tested inputs including a short Burmese clip on an 8 GB M2 Mac. The eSpeak NG voice is synthetic, and a recording lets you use your own delivery. Render time depends on the computer and clip length.

Local script drafting uses the Ollama model you pin in **AI keys & models**. With Ollama on Auto, Studio prefers [Qwen3 0.6B](https://ollama.com/library/qwen3:0.6b) for Burmese if it is installed. Studio limits the context and draft length and releases its Ollama models after inference to free memory for rendering. Run `ollama pull qwen3:0.6b` for the Burmese option or `ollama pull llama3.2:3b` for the general default. If `./recap ps` shows a different Ollama port, use that address in `OLLAMA_HOST` for the pull.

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

### Cold open and opening-minute pacing

During planning, the configured Story model proposes three timestamped hooks: mystery/curiosity, emotional/shocking,
and conflict/stakes. It scores curiosity, emotion, clarity, originality, accuracy, first-three-second strength,
first-minute retention, spoiler safety, visual fit, and spoken-language quality. The model makes an editorial
recommendation after comparing the candidates; the app does not pick a random scene or simply sort by score.

Before a hook is used, the app checks that its short scene is inside the source video and a detected scene, that it
overlaps subtitle dialogue, and that its cited supporting phrase appears in those timestamped subtitles. Weak
accuracy, language, or spoiler scores also disqualify it. If generation or validation fails, planning continues with
the normal first story clip and records the reason in the plan. A selected hook is rendered as the first clip, with
its overlay text on screen briefly; the scene may appear again later in story order. No live trend feed is configured,
so the prompt uses a stable editorial guide: immediate curiosity, clear stakes, short spoken lines, useful visuals,
and an unanswered question, without copying a creator's identifiable style.

The hook strategy defaults to **Auto** and can be set to mystery, emotional, shocking, conflict, character-focused,
or twist-focused under **Settings → Story & narration** or a project's **Settings** tab. Ending-spoiler avoidance is
enabled by default. For English narration, set **Narration language** to English and choose an English voice in
**Settings → Voice**; Gemini voice supports multilingual narration too. The first-minute pace estimate and the three
hook options appear in the project's **Story** tab.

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
| `RECAP_RVC_CLI` | unset | Optional local RVC command-line executable; local FFmpeg voice shaping remains the default |
| `RECAP_RVC_MODEL` | unset | Optional local RVC model path used with `RECAP_RVC_CLI` |
| `RECAP_VOICE_ENHANCER_URL` | unset | Optional cloud voice-enhancement endpoint accepting multipart `audio`, `preset`, and `volume` |
| `RECAP_VOICE_ENHANCER_TOKEN` | unset | Optional bearer token for the configured cloud voice-enhancement endpoint; never committed |

Hook strategy and ending-spoiler preference are app-wide or project-level settings, not environment variables.
| `RECAP_OLLAMA` | `auto` | `off`: `recap.sh` never starts Ollama |
| `RECAP_VISION_MODEL` | `moondream` | Local vision model for *Look at scenes* (e.g. `qwen2.5vl:3b`). Used by the `ollama-vision` entry in `models.json` |

The main **Settings** page has a single list of tabs. Use **Search settings** to find a section or a field such as *narration speed* or *encoder*. Less frequently used defaults are under **Advanced options**. **Save defaults** applies the current section's changes, and **Reset** restores a field's built-in value. You can switch sections and return to your unsaved changes while Settings is open.

Under **Story & narration**, choose the writing provider and model, then select the narration language. Burmese, English, Mandarin Chinese, and Thai are available alongside Spanish, French, Hindi, Indonesian, Japanese, and Korean. The selected language is used for the recap script and voice-over. With edge-tts, a matching voice is chosen automatically; you can pick another voice for that language under **Voice**. Each project can override the defaults in its own **Settings** tab and control crop and branding in **Look**.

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
| Look | clean, cinema grain, old film, noir, cold, warm, dream, teal and orange, bleach bypass, pastel |
| Overlay | none, light leak, bokeh, dust, embers, rain, snow, or your own files |
| Camera | still, slow zoom in, slow zoom out, shake, pan left or right, tilt up |
| Start | plain cut, from black, white flash, glitch, blue fade, rewind (the scene runs backwards for a second first) |
| Title | a few animated words, such as a new time or place |

Plain is the normal choice. **Settings → Video → Effects** sets how much the AI may use. In **Story → Design of the film clips**, change the effects, preview a short silent sample, or apply the style across the recap. Your own overlays go in `data/overlays/`: `.mp4` or `.mov` on a black background, or a transparent `.gif`.

### Movie audio

Under **Sound & captions → Movie audio**, choose **Original mix**, **Dialogue only (local)**, or **Mute movie audio**. Run `./recap setup dialogue` once to use **Dialogue only**. Recapper runs [the Bandit v2 speech model](https://huggingface.co/rostrumstudios/bandit-v2) on the selected clips and caches their dialogue tracks. Results depend on how strongly music and effects overlap the speech. The narration is mixed separately.

### Review mode

Settings → Story → **Kind of video: Review** makes a review instead of a retelling: clips of 5-12 seconds, film footage limited to about a third of the target length, narration that judges what is on screen, and longer comments over cards and B-roll. After switching, run **Scan & analyze** again with *redo*. It uses less of the film, but it does not guarantee that a video is fair use: that depends on the content and on the law where you publish. The same goes for effects, grain and overlays: they are style only.

### Narrator voice

Settings → Voice → **Narrator engine**:

| Engine | Sound | Cost |
|---|---|---|
| **edge-tts** (default) | Microsoft Burmese, English, Mandarin Chinese, and Thai voices, one tone for every line. You set rate, pitch and effects | Free, online |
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
recap, recap.sh               Build and manage the native app and optional Ollama service
build.sh                     Build or update: --backend --frontend --models (keeps what works)
build-no-cache.sh            Clean rebuild, same stages (deletes and rebuilds / re-downloads)
models.json                  Which models to download (true / false / auto)
scripts/recap-env.sh         Shared setup: per-computer venv, installs uv / Node 20 / ffmpeg if missing
scripts/build-lib.sh         The build stages used by both build scripts
scripts/recap-runtime.py     Foreground and detached service management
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
  e2e/                       Chromium tests against the built dashboard and FastAPI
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

Run the browser end-to-end suite after installing the Python dependencies with `uv sync`. It requires Node.js 20+, FFmpeg and FFprobe on `PATH`, and Playwright Chromium.

```bash
cd frontend
npm ci
npx playwright install chromium
npm run test:e2e
```

The browser suite builds the dashboard and starts FastAPI on a free local port. It covers launcher navigation, settings, SRT editing, scene styling, an offline recap, and Studio MP4 and SRT downloads. It uses generated fixtures with deterministic transcription and portrait inference while exercising the real FFmpeg composition and download paths. Set `RECAP_E2E_PYTHON` to the absolute path of an existing project Python interpreter if you use a custom virtual environment.

Both test suites use temporary data folders and an in-memory key store.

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

StoryMaker refinement is optional: enter a draft and continue directly to camera setup, or explicitly refine with Ollama or Gemini. Refinement errors preserve the original draft; leaving the editor ignores late refinement replies.

**2.0.12** (`v2.0.12`)

- Added StoryMaker project deletion from the project cards and made the eye-contact correction control prominent in the Render step with Off, Low, Medium, and High choices.
- Standardized StoryMaker card actions and shared launcher alignment.

**2.0.11** (`v2.0.11`)

- Fixed StoryMaker camera and microphone tracks staying open after leaving preparation or recording; all media tracks are now stopped on unmount.
- Made StoryMaker follow a step-by-step flow, added clear Final MP4 and Original Recording downloads, and blocked rendering until a recording is saved.
- Simplified the home launcher into a compact, aligned iPad-style icon grid.

**2.0.10** (`v2.0.10`)

- Added dynamic Gemini API-key rotation. Multiple keys are encrypted/keychain-backed, masked in Settings, tried automatically on quota or authentication errors, and then fall back to the next configured provider.
- Added persistent dark/light theme and English, Burmese, Thai, and Chinese shell controls, plus lightweight inline SVG launcher icons and refreshed creator-studio styling.

Gemini keys can be added one at a time or in batches under **Settings → AI keys & models**. For headless setups, `GEMINI_API_KEYS` accepts a comma-separated or JSON list; `GEMINI_API_KEY` remains supported for one key.

**2.0.9** (`v2.0.9`)

- Added a low-memory StoryMaker voice mixer with Natural, Warm, Cold, Deep, and Bright presets, volume control, optional local RVC CLI/model integration, and an optional generic cloud voice-enhancer adapter. Local FFmpeg processing is the default on Apple Silicon and always writes a new track without replacing the raw recording.
- Refined the iPad-inspired launcher with a creator-studio header, ready status, responsive dock, and persistent custom wallpaper upload.

**2.0.8** (`v2.0.8`)

- Bloopers clip ordering and effect choices now persist; local export renders zoom, fades, generated sound effects, and background music without modifying the raw recording.

**2.0.7** (`v2.0.7`)

- Bloopers exports now burn approved captions and apply approved per-clip zoom effects while preserving all raw footage.

**2.0.6** (`v2.0.6`)

- Added Bloopers & Outtakes with approval-required detection, category/confidence timeline, editable clip ranges and titles, captions/effects controls, raw recording preservation, standard compilation export, and vertical short-form export.

**2.0.5** (`v2.0.5`)

- Added conservative post-recording eye-contact correction with Off/Low/Medium/High strengths, face/eye confidence gating, and original-source preservation.

**2.0.4** (`v2.0.4`)

- Replaced StoryMaker's render placeholder with actual FFmpeg output generation from preserved recordings, optional burned-in captions, and accepted cut/pause concatenation.
- StoryMaker now invokes the repository's configured Whisper engine when available and records a clear local fallback warning when it is not.

**2.0.3** (`v2.0.3`)

- Completed StoryMaker Phases 2–4 with persistent local recording storage, transcript diagnostics, Ollama/local script generation, review decisions, non-destructive edit plans, and render review controls.

**2.0.2** (`v2.0.2`)

- Added StoryMaker, a local-first YouTube storytelling studio with project cards, script sections, teleprompter preparation, camera/microphone preview, and browser recording.
- Added an iPad-inspired launcher wallpaper picker with local persistence.

**2.0.1** (`v2.0.1`)

- **Short-form cold opens:** the Story model compares mystery, emotional, and conflict hooks, checks each against timestamped subtitles and scene boundaries, and recommends an opening with an overlay. Strategy and ending-spoiler avoidance are configurable; the Story tab shows alternatives and first-minute pacing.
- **More polished recaps:** narration prompts emphasize natural, concise spoken language; captions gain configurable styling and timeline checks; the render plan includes the opening overlay and validates caption timing.
- **More narration languages:** select Burmese, English, Mandarin Chinese, or Thai (plus Spanish, French, Hindi, Indonesian, Japanese, and Korean) in Settings. edge-tts chooses a voice matching the selected language, with voice choices available per language.
- **Coverage:** hook scoring and validation, planning/narration integration, overlay rendering, and end-to-end settings coverage were added or updated.

**2.0.0** (`v2.0.0`)

- Home is now the workspace launcher. Movie Recapper's project list moved to `/projects`, and existing `/p/<slug>` links still resolve.
- Lip Sync Studio adds local portrait animation, speech, script drafting, cutaways, overlays, captions, and MP4 export.
- Movie Recapper adds local dialogue isolation, scene-style previews, and more filters and camera moves.
- The native launcher adds Compose-style build and lifecycle commands. `bash recap.sh` still starts the app.

**After 1.0.2**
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
