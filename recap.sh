#!/usr/bin/env bash
# Movie Recapper: one command to start the local dashboard.
#
#   ./recap.sh              check tools, install packages, build the UI if needed, start, open the browser
#   ./recap.sh --no-open    same, without opening the browser
#   ./recap.sh --check      only print what this machine has
#
# Install or update without starting: ./build.sh. Something broken, or moved the drive to another
# computer? ./build-no-cache.sh (both take --backend / --frontend / --models).
#
# GPU use is native (no Docker): Metal/VideoToolbox on a Mac, CUDA/NVENC on Ubuntu.
#
# Local AI: if Ollama is installed, it is started with the app (and stopped again on Ctrl+C if this
# script started it), and the Ollama models enabled in models.json are downloaded once. In .env:
#   RECAP_OLLAMA=off                 do not start Ollama
#   RECAP_VISION_MODEL=moondream     the local vision model to fetch (e.g. qwen2.5vl:3b)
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
    else
      warn "No NVIDIA GPU found: transcription will use the CPU"
    fi
    ;;
  *) die "Unsupported OS: $OS (macOS or Ubuntu)" ;;
esac

# ---------------------------------------------------------------- tools
ensure_uv
ensure_node
ensure_ffmpeg
missing=0
need() { command -v "$1" >/dev/null || { warn "missing: $1 ($2)"; missing=1; }; }
need ffmpeg  "brew install ffmpeg  |  sudo apt install ffmpeg"
need ffprobe "comes with ffmpeg"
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
python_extras
say "Python packages (uv sync ${EXTRA[*]:-}) in $UV_PROJECT_ENVIRONMENT"
uv sync --quiet ${EXTRA[@]+"${EXTRA[@]}"}

if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html frontend/package.json -newer frontend/dist/index.html 2>/dev/null | head -1)" ]; then
  say "Building the dashboard"
  node_modules_ok || { say "Node packages are missing or from another system: reinstalling"; install_node_modules; }
  ( cd frontend && npm run build --silent )
fi

# ---------------------------------------------------------------- start
PORT="${RECAP_PORT:-$({ grep -E '^RECAP_PORT=' .env 2>/dev/null || true; } | cut -d= -f2 | tr -d '[:space:]')}"   # shell wins over .env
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

# ---------------------------------------------------------------- local AI (Ollama)
envval() { { grep -E "^$1=" .env 2>/dev/null || true; } | tail -1 | cut -d= -f2- | tr -d '[:space:]"'"'"; }
OLLAMA_PID=""
has_model() {  # has_model <host> <model>: is the model in that Ollama?
  OLLAMA_HOST="$1" ollama list 2>/dev/null | awk 'NR>1{print $1}' | grep -qE "^${2}(:latest)?$"
}
has_models() {  # has_models <host> <model>...: are they all there?
  local host="$1" m; shift
  for m in "$@"; do has_model "$host" "$m" || return 1; done
}
own_has_model() {  # is the model in this user's own store (~/.ollama)?
  local name="${1%%:*}" tag="${1#*:}"; [ "$tag" = "$1" ] && tag=latest
  [ -f "${OLLAMA_MODELS:-$HOME/.ollama/models}/manifests/registry.ollama.ai/library/$name/$tag" ]
}
serve_ollama() {  # serve_ollama <host>: start our own Ollama there, wait until it answers
  mkdir -p data/logs
  OLLAMA_HOST="$1" ollama serve >>data/logs/ollama.log 2>&1 &
  OLLAMA_PID=$!
  for _ in $(seq 1 40); do curl -fs "http://$1/api/tags" >/dev/null 2>&1 && return 0; sleep 0.5; done
  warn "Ollama did not start (see data/logs/ollama.log); continuing without it"
  kill "$OLLAMA_PID" 2>/dev/null; OLLAMA_PID=""; return 1
}
start_ollama() {
  local mode models m host p
  mode="$(envval RECAP_OLLAMA)"; mode="${mode:-auto}"
  [ "$mode" = off ] && { say "Ollama: off (RECAP_OLLAMA=off)"; return 0; }
  command -v ollama >/dev/null || { say "Ollama not installed: scene pictures go to the cloud AI (optional: https://ollama.com)"; return 0; }
  host="$(envval OLLAMA_HOST)"; host="${host:-http://127.0.0.1:11434}"; host="${host#http://}"; host="${host%/}"
  models="$(model_file ollama)" || die "could not read models.json (see above)"   # names have no spaces

  if curl -fs "http://$host/api/tags" >/dev/null 2>&1; then
    if has_models "$host" $models; then
      say "Ollama: using the one already running at $host"; return 0
    fi
    p=1; for m in $models; do own_has_model "$m" || p=0; done
    if [ "$p" -eq 1 ]; then
      # Another Ollama (e.g. the system service, with its own empty model store) holds the port, but this
      # user already downloaded the models: run our own on a free port instead of downloading it again.
      for p in $(seq 11435 11460); do port_busy "$p" || break; done
      say "Ollama at $host does not have your models; starting our own on port $p with your models (stops when you quit)"
      serve_ollama "127.0.0.1:$p" || return 0
      export OLLAMA_HOST="http://127.0.0.1:$p"     # the app talks to this one (overrides .env)
      return 0
    fi
    say "Ollama: using the one already running at $host"
  else
    say "Ollama: starting the local AI server (stops when you quit)"
    serve_ollama "$host" || return 0
  fi
  for m in $models; do
    if has_model "$host" "$m"; then say "Ollama: $m ready"; continue; fi
    say "Ollama: downloading $m (once; if stopped, it resumes next time; turn it off in models.json)"
    OLLAMA_HOST="$host" ollama pull "$m" || warn "could not download $m; the cloud AI is used instead"
  done
}
stop_ollama() {
  [ -n "$OLLAMA_PID" ] || return 0
  kill "$OLLAMA_PID" 2>/dev/null && say "Ollama: stopped"
  wait "$OLLAMA_PID" 2>/dev/null || true
}
start_ollama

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
if [ -n "$OLLAMA_PID" ]; then
  trap stop_ollama EXIT          # we started Ollama: stop it with the app
  uv run recapper serve --port "$PORT"
else
  exec uv run recapper serve --port "$PORT"
fi
