#!/usr/bin/env bash
# Movie Recapper: one command to start the local dashboard.
#
#   ./recap.sh              check tools, install packages, build the UI if needed, start, open the browser
#   ./recap.sh --no-open    same, without opening the browser
#   ./recap.sh --check      only print what this machine has
#
# Moved the drive to another computer, or something is broken? Run ./build-no-cache.sh first.
#
# GPU use is native (no Docker): Metal/VideoToolbox on a Mac, CUDA/NVENC on Ubuntu.
set -euo pipefail
cd "$(dirname "$0")"
. scripts/recap-env.sh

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
say "Python packages (uv sync ${EXTRA[*]:-}) in $UV_PROJECT_ENVIRONMENT"
uv sync --quiet ${EXTRA[@]+"${EXTRA[@]}"}

if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html frontend/package.json -newer frontend/dist/index.html 2>/dev/null | head -1)" ]; then
  say "Building the dashboard"
  node_modules_ok || { say "Node packages are missing or from another system: reinstalling"; install_node_modules; }
  ( cd frontend && npm run build --silent )
fi

# ---------------------------------------------------------------- start
PORT="$(grep -E '^RECAP_PORT=' .env 2>/dev/null | cut -d= -f2 | tr -d '[:space:]')"
PORT="${PORT:-8765}"
case "$PORT" in ''|*[!0-9]*) warn "RECAP_PORT='$PORT' is not a number, using 8765"; PORT=8765 ;; esac

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
banner() {
  printf '\n\033[1;32m  ==================================================\033[0m\n'
  printf '\033[1;32m   Movie Recapper dashboard is running\033[0m\n'
  printf '\033[1;32m   Open in your browser:  \033[1;4m%s\033[0m\n' "$1"
  printf '\033[1;32m   Port: %s   (Ctrl+C to stop)\033[0m\n' "${1##*:}"
  printf '\033[1;32m  ==================================================\033[0m\n\n'
}
open_url() { if [ "$OS" = Darwin ]; then open "$1"; else xdg-open "$1" >/dev/null 2>&1 || true; fi; }

URL="http://127.0.0.1:$PORT"
if curl -fs "$URL/api/health" >/dev/null 2>&1; then
  banner "$URL"
  say "(it was already running)"
  [ "$OPEN" -eq 1 ] && open_url "$URL"
  exit 0
fi

# The port is taken by some other program: find the next free one.
if port_busy "$PORT"; then
  start=$PORT
  for p in $(seq $((PORT + 1)) $((PORT + 50))); do port_busy "$p" || { PORT=$p; break; }; done
  [ "$PORT" = "$start" ] && die "port $start and the 50 after it are in use; set RECAP_PORT in .env"
  warn "port $start is in use by another program, using $PORT instead"
  URL="http://127.0.0.1:$PORT"
fi

say "Starting on port $PORT ..."
# Once the server answers, print the URL below the startup logs (and open the browser).
( for _ in $(seq 1 120); do
    if curl -fs "$URL/api/health" >/dev/null 2>&1; then
      banner "$URL"
      [ "$OPEN" -eq 1 ] && open_url "$URL"
      exit 0
    fi
    sleep 0.5
  done
  warn "server did not answer at $URL within 60 s; check the log above" ) &
exec uv run recapper serve --port "$PORT"
