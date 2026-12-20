#!/usr/bin/env bash
# Movie Recapper: one command to start the local dashboard.
#
#   ./recap.sh              check tools, install packages, build the UI if needed, start, open the browser
#   ./recap.sh --no-open    same, without opening the browser
#   ./recap.sh --check      only print what this machine has
#
# GPU use is native (no Docker): Metal/VideoToolbox on a Mac, CUDA/NVENC on Ubuntu.
set -euo pipefail
cd "$(dirname "$0")"

OPEN=1; CHECK=0
for a in "$@"; do
  case "$a" in
    --no-open) OPEN=0 ;;
    --check) CHECK=1 ;;
    *) echo "usage: $0 [--no-open|--check]" >&2; exit 2 ;;
  esac
done

say()  { printf '\033[1;34m[recap]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[recap]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[recap]\033[0m %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------- machine
OS="$(uname -s)"; ARCH="$(uname -m)"; EXTRA=()
case "$OS" in
  Darwin)
    say "macOS $(sw_vers -productVersion) on $(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo "$ARCH"), $(( $(sysctl -n hw.memsize) / 1073741824 )) GB RAM"
    [ "$ARCH" = arm64 ] && say "GPU: Apple Silicon (Metal for whisper.cpp, VideoToolbox for video)"
    ;;
  Linux)
    say "$(. /etc/os-release 2>/dev/null && echo "$PRETTY_NAME" || echo Linux) on $ARCH"
    if command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
      say "GPU: $(nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader | head -1)"
      EXTRA=(--extra nvidia)
    else
      warn "No NVIDIA GPU found: transcription will use the CPU"
    fi
    ;;
  *) die "Unsupported OS: $OS (macOS or Ubuntu)" ;;
esac

# ---------------------------------------------------------------- tools
missing=0
need() { command -v "$1" >/dev/null || { warn "missing: $1 ($2)"; missing=1; }; }
need ffmpeg  "brew install ffmpeg  |  sudo apt install ffmpeg"
need ffprobe "comes with ffmpeg"
need uv      "curl -LsSf https://astral.sh/uv/install.sh | sh"
need node    "https://nodejs.org (20 or newer)"
command -v whisper-cli >/dev/null || warn "whisper-cli not found: local whisper.cpp transcription is off (brew install whisper-cpp)"
[ -n "$(ls models/whisper/ggml-*.bin 2>/dev/null)" ] && say "whisper model: $(ls models/whisper/ggml-*.bin | head -1 | xargs basename)" \
  || warn "no whisper.cpp model in models/whisper/ (see README.md)"
[ -f .env ] || { cp .env.example .env; say "created .env from .env.example (add API keys there)"; }
[ "$missing" -eq 0 ] || die "install the missing tools above, then run ./recap.sh again"

if [ "$CHECK" -eq 1 ]; then
  uv run --quiet python -c 'import json; from recapper.services import hardware, models; print(json.dumps({"hardware": hardware.info(), "models": models.inventory()}, indent=2))'
  exit 0
fi

# ---------------------------------------------------------------- install
say "Python packages (uv sync ${EXTRA[*]:-})"
uv sync --quiet ${EXTRA[@]+"${EXTRA[@]}"}

if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html frontend/package.json -newer frontend/dist/index.html 2>/dev/null | head -1)" ]; then
  say "Building the dashboard"
  ( cd frontend && { [ -d node_modules ] || npm install --no-fund --no-audit; } && npm run build --silent )
fi

# ---------------------------------------------------------------- start
PORT="$(grep -E '^RECAP_PORT=' .env 2>/dev/null | cut -d= -f2 | tr -d '[:space:]')"
PORT="${PORT:-8765}"
URL="http://127.0.0.1:$PORT"
if curl -fs "$URL/api/health" >/dev/null 2>&1; then
  say "Already running at $URL"
else
  if [ "$OPEN" -eq 1 ]; then
    ( for _ in $(seq 1 60); do curl -fs "$URL/api/health" >/dev/null 2>&1 && break; sleep 0.5; done
      if [ "$OS" = Darwin ]; then open "$URL"; else xdg-open "$URL" >/dev/null 2>&1 || true; fi ) &
  fi
  say "Starting at $URL (Ctrl+C to stop)"
  exec uv run recapper serve --port "$PORT"
fi
[ "$OPEN" -eq 1 ] && { if [ "$OS" = Darwin ]; then open "$URL"; else xdg-open "$URL" >/dev/null 2>&1 || true; fi; }
