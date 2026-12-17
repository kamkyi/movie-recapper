# RecapForge

**Self-hosted pipeline that turns a feature film into short, vertical, Burmese-narrated recap and commentary clips.**

RecapForge takes a long video as input and produces 1080×1920 clips of 58 seconds or less. Each clip has Burmese narration and burned-in Burmese captions. A person reviews every clip before it is published. Everything runs on your own machine. No managed cloud services are required.

> **Project status: pre-alpha (bootstrap stage).**
> So far the repository holds only the host bootstrap script and the font setup. The application code comes in the milestones listed [below](#roadmap). Sections marked *(planned)* describe work that hasn't been built yet.

---

## Contents

- [How it works](#how-it-works)
- [Product rules](#product-rules)
- [Requirements](#requirements)
- [Setup (Ubuntu)](#setup-ubuntu)
- [What the bootstrap script checks](#what-the-bootstrap-script-checks)
- [macOS](#macos)
- [GPU notes](#gpu-notes)
- [Fonts](#fonts)
- [Troubleshooting](#troubleshooting)
- [Tech stack](#tech-stack)
- [Repository layout](#repository-layout)
- [Roadmap](#roadmap)
- [Development standards](#development-standards)

---

## How it works

Each stage is an idempotent, resumable Celery task. Every stage saves its outputs through a storage layer.

| # | Stage | Queue | What it does |
|---|---|---|---|
| S1 | Ingest | `cpu` | Resumable upload; `ffprobe` metadata; rejects files with no video stream |
| S2 | Normalize | `cpu` | 480p H.264 proxy + 16 kHz mono WAV for analysis |
| S3 | Shot detection | `cpu` | PySceneDetect on the proxy; one keyframe per shot |
| S4 | ASR | `gpu` / CPU | `faster-whisper` large-v3 with word timestamps |
| S5 | Scene grouping | `cpu` | Groups shots into 40–80 scenes using cuts, audio and pauses in dialogue |
| S6 | Moment mining | `cpu` | One LLM call per film; ranks standalone "hook" moments |
| S7 | Short planning | `cpu` | Burmese hook, thesis, narration and clip in/out points (each with a reason) |
| S8 | Script fit | `cpu` | Estimates narration length; asks the planner to cut until the clip fits 58 s |
| S9 | TTS | `cpu` | Azure Neural voices (finals) or `facebook/mms-tts-mya` (drafts) |
| S10 | Subtitles | `cpu` | Zawgyi→Unicode, syllable-aware line breaks, ASS + SRT |
| S11 | Vertical reframe | `cpu` | `blur_pad`, then smoothed `smart_crop` |
| S12 | Render | `render` | One `ffmpeg -filter_complex` pass; ducks the film audio under the narration; burns in captions |
| S13 | Review UI | — | React app: edit the script, re-synthesize, re-render |
| S14 | Publish | `cpu` | YouTube / TikTok / Facebook / Instagram; tracks copyright claims |

## Product rules

The system enforces these rules. Each one is a validator that blocks export, and each has a test.

1. **58-second hard cap.** `ffprobe` measures the final rendered file. Anything over 58.0 s is rejected.
2. **Rights Mode gate.** Every project has a `rights_mode` of `CLEAN`, `COMMENTARY` or `ZERO_FOOTAGE`. `CLEAN` requires a rights evidence record. No export runs without a rights mode.
3. **Footage ratio.** In `COMMENTARY` mode, source footage must be less than 40% of the output runtime by default. The limit is configurable.
4. **No "copyright-safe" claims.** The UI shows the rights mode and claim history. It never shows a safety badge, score or similar wording.
5. **Deterministic renders.** Plans can't be changed once saved, and they are versioned. The same plan produces the same render on the same machine.

## Requirements

| | Minimum |
|---|---|
| OS | Ubuntu 22.04 or 24.04 LTS, x86_64; or macOS with Homebrew for development (see [macOS](#macos)) |
| Python | 3.12 |
| Node.js | 22 |
| Media | FFmpeg built with libass and libx264 |
| Database | PostgreSQL |
| Queue | Redis |
| GPU | Optional: NVIDIA with CUDA 12 support. Without one, speech recognition runs on the CPU |
| Disk | Allow about 3× the size of the source film for proxies, audio and renders |

## Setup (Ubuntu)

### 1. Clone the repository

```bash
git clone <repository-url> movie-recapper
cd movie-recapper
```

### 2. Run the bootstrap script

```bash
scripts/bootstrap.sh
```

The script asks for your `sudo` password, then does the following:

1. Installs the system packages: build tools, Python 3.12, FFmpeg, PostgreSQL, Redis, libpq, and the Padauk and Noto fonts.
2. Enables and starts `postgresql` and `redis-server` with systemd.
3. Installs Node 22 with [nvm](https://github.com/nvm-sh/nvm), if nvm is present.
4. Downloads the Pyidaungsu font into `assets/fonts/`, checks its SHA-256, and registers the folder with fontconfig.
5. Runs every verification check and exits with an error if any check fails.

You can run the script again at any time. It skips work that is already done.

### 3. Activate Node 22

nvm can't change the Node version of the shell you're already in. Run:

```bash
nvm alias default 22
nvm use 22
```

### 4. Verify

```bash
scripts/bootstrap.sh --check-only
```

This mode doesn't use `sudo` and changes nothing. A healthy machine ends with:

```
[bootstrap] All checks passed
```

### 5. Application setup *(planned — milestone M1)*

The steps below show the intended workflow. They will work once M1 is delivered.

```bash
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env            # then fill in values
python backend/manage.py migrate
python backend/manage.py runserver

# workers, one terminal each
celery -A recapforge worker -Q cpu    -n cpu@%h
celery -A recapforge worker -Q gpu    -n gpu@%h --concurrency 1
celery -A recapforge worker -Q render -n render@%h --concurrency 1

# frontend
cd frontend && npm install && npm run dev
```

## What the bootstrap script checks

| Check | Why it matters |
|---|---|
| `python3.12` with `venv` | Backend runtime |
| FFmpeg `subtitles` filter | Burned-in captions need libass |
| FFmpeg `libx264` encoder | H.264 output for every platform |
| `ffprobe` | Enforces the 58 s cap on the output file |
| `fc-list :lang=my` lists at least one font | Myanmar script coverage on the system |
| The selected subtitle font covers Myanmar | Prevents rendering empty boxes in place of text |
| `pg_config` | Needed to build the Postgres driver |
| Postgres accepts connections | Database |
| Redis answers `PING` | Celery broker |
| Node 22 is active | Frontend toolchain |
| NVIDIA GPU *(info only)* | Reports the GPU model, compute capability and memory. Never fails the run |

## macOS

**Supported for development.** On macOS, `scripts/bootstrap.sh` uses [Homebrew](https://brew.sh) in place of `apt`, and `brew services` in place of `systemd`. It needs no `sudo` and works with macOS's built-in bash 3.2.

```bash
scripts/bootstrap.sh              # installs python@3.12, ffmpeg-full, postgresql@17, redis, icu4c, font-padauk
nvm alias default 22 && nvm use 22
```

- The plain Homebrew `ffmpeg` formula has no libass, so the script installs `ffmpeg-full`. That formula and `postgresql@17` are keg-only, which means Homebrew doesn't put them on your `PATH`. The script uses them directly. To use them in your own shell, add this line to `~/.zshrc`:

  ```bash
  export PATH="$(brew --prefix)/opt/ffmpeg-full/bin:$(brew --prefix)/opt/postgresql@17/bin:$PATH"
  ```

- On macOS, libass may look fonts up through CoreText instead of fontconfig. The renderer should pass `fontsdir=assets/fonts` to the `subtitles` filter so that Pyidaungsu is always found.
- Speech recognition runs on the CPU. An Apple-GPU backend (`mlx-whisper` or `whisper.cpp`) is planned as an alternative to faster-whisper, which has no GPU support on macOS.
- Celery workers will need `OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES`.

Renders and reference subtitle images will differ slightly between Ubuntu and macOS, because each uses different versions of FFmpeg and the font rendering libraries. Use one platform for final renders.

## GPU notes

- CUDA libraries for CTranslate2 are installed with pip (`nvidia-cublas-cu12`, `nvidia-cudnn-cu12`). Don't install system CUDA packages for this.
- The pipeline detects the GPU when it runs and falls back to the CPU automatically.
- **Older or small GPUs:** `large-v3` needs a GPU with good float16 or int8 support and at least about 6 GB of memory. On older cards such as Maxwell-series laptop GPUs (compute capability 5.x, 4 GB), expect speech recognition to run on the CPU. A long film then takes several hours to transcribe.

## Fonts

Burmese captions are drawn with **Pyidaungsu 2.5.3** (SIL Open Font License 1.1). The fallback is **Padauk** (OFL). The chosen font is written to `assets/fonts/selected-font.txt`. Using the fallback always prints a warning, so it never happens unnoticed. See [`assets/fonts/README.md`](assets/fonts/README.md) for sources, checksums and licence details.

## Troubleshooting

| Problem | Fix |
|---|---|
| `node 22 active (found: 16)` | Run `nvm use 22` and `nvm alias default 22`, then open a new terminal |
| `Postgres accepts connections` fails | `sudo systemctl status postgresql`. Check that nothing else is using port 5432 |
| `Redis accepts connections` fails | `sudo systemctl status redis-server`. Check port 6379 |
| Font check fails or warns `FONT SUBSTITUTION` | Check network access to `raw.githubusercontent.com`, then re-run `scripts/bootstrap.sh` |
| `ffmpeg subtitles filter` fails | Your FFmpeg lacks libass. Use Ubuntu's `ffmpeg` package, not a static build without libass |
| Docker errors about `docker.sock` | Docker isn't needed for this setup. Postgres and Redis run as system services |

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Django 5, Django REST Framework |
| Workers | Celery + Redis (queues: `cpu`, `gpu`, `render`) |
| Database | PostgreSQL |
| Storage | Local filesystem behind a storage interface; S3/MinIO can be swapped in |
| Media | FFmpeg / ffprobe, called as subprocesses. Every command line is logged |
| ASR | faster-whisper (CTranslate2) |
| Shot detection | PySceneDetect |
| TTS | Azure Neural TTS, Meta MMS-TTS |
| Burmese text | myanmar-tools (Zawgyi detection), PyICU (line breaking), libass |
| Frontend | React 19, TypeScript, Vite |

## Repository layout

Current files:

```
movie-recapper/
├── README.md
├── scripts/
│   └── bootstrap.sh            # host setup and verification
└── assets/
    └── fonts/
        └── README.md           # font sources, checksums, licence
```

Planned layout *(pending approval)*:

```
backend/
├── recapforge/                 # Django project: settings, Celery app, URLs
├── core/                       # models, migrations, API, export validators
├── pipeline/                   # Django-independent pipeline code (mypy --strict)
│   ├── media/  llm/  plan/  tts/  subtitles/  reframe/  publish/  storage/
├── tasks/                      # Celery task wrappers for S1–S14
└── tests/                      # fixtures (20 s clip), golden subtitle images
frontend/                       # React review UI
```

## Roadmap

| Milestone | Scope | Status |
|---|---|---|
| — | Bootstrap script and host verification | ✅ Done |
| M1 | Django + Celery + Postgres + Redis; upload; S1–S3 output a JSON shot list | ⏳ Next |
| M2 | S4–S5: readable scene list with dialogue | — |
| M3 | S10 subtitle CLI with golden-file tests | — |
| M4 | S6–S9: plan + narration audio for one moment, duration-checked | — |
| M5 | S11–S12: first complete vertical Short | — |
| M6 | S13: review UI | — |
| M7 | S14: publishing and claim tracking | — |

Each milestone runs end to end before the next one starts.

## Development standards

- Type hints everywhere; `mypy --strict` on the `pipeline` package.
- `ruff` + `black` (Python); ESLint + Prettier (frontend).
- `pytest` with no network access. LLM and TTS adapters are mocked.
- Structured JSON logs with `project_id` and `stage` on every record.
- Configuration comes from environment variables with a typed settings object. No secrets in the repo; see `.env.example`.
- Migrations are committed and reviewed.
