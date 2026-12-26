#!/usr/bin/env bash
# Movie Recapper native service launcher. Run ./recap.sh --help for commands.
set -euo pipefail
cd "$(dirname "$0")"
. scripts/recap-env.sh

say()  { printf '\033[1;34m[recap]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[recap]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[recap]\033[0m %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<'EOF'
Usage: recap [COMMAND] [OPTIONS]
  recap, recap up              Start in the foreground and open the dashboard
  recap up -d                  Start in the background (also: recap start)
  recap up --no-open           Start in the foreground without opening a browser
  recap build [--no-cache] [backend|frontend|models ...]
                               Build the selected stages, or all three by default
  recap pull                   Download missing models enabled in models.json
  recap setup lip-sync         Install and verify the optional local portrait engine
  recap setup dialogue         Install the optional local dialogue separation engine
  recap ps                     Show the app and Ollama status
  recap logs [-f] [app|ollama]  Read service logs (-f follows new output)
  recap stop, recap down       Stop the app and its managed Ollama instance
  recap restart                Restart in the background
  recap --check                Print hardware and model inventory
EOF
}

case "${1:-}" in
  -h|--help|help) usage; exit 0 ;;
  build)
    shift
    FRESH=0; STAGES=()
    for arg in "$@"; do
      case "$arg" in
        --no-cache) FRESH=1 ;;
        backend|frontend|models) STAGES+=("--$arg") ;;
        --backend|--frontend|--models) STAGES+=("$arg") ;;
        -h|--help) usage; exit 0 ;;
        *) warn "unknown build option or stage: $arg"; exit 2 ;;
      esac
    done
    if [ "$FRESH" -eq 1 ]; then
      exec bash ./build-no-cache.sh ${STAGES[@]+"${STAGES[@]}"}
    fi
    exec bash ./build.sh ${STAGES[@]+"${STAGES[@]}"}
    ;;
  pull)
    if [ "$#" -gt 2 ] || { [ "$#" -eq 2 ] && [ "$2" != models ]; }; then usage >&2; exit 2; fi
    exec bash ./build.sh --models
    ;;
  setup)
    if [ "$#" -ne 2 ]; then usage >&2; exit 2; fi
    case "$2" in
      lip-sync) exec bash scripts/setup-lip-sync.sh ;;
      dialogue) exec bash scripts/setup-dialogue.sh ;;
      *) usage >&2; exit 2 ;;
    esac
    ;;
  __serve|--prepare|--check)
    [ "$#" -eq 1 ] || { usage >&2; exit 2; }
    ;;
  up|start|ps|status|logs|stop|down|restart|--no-open|'')
    ensure_uv
    if ! PYTHON="$(uv python find --no-cache --no-project 3.12)"; then
      uv python install 3.12
      PYTHON="$(uv python find --no-cache --no-project 3.12)"
    fi
    exec "$PYTHON" scripts/recap-runtime.py "$@"
    ;;
  *) usage >&2; exit 2 ;;
esac

OPEN="${RECAP_OPEN_BROWSER:-0}"

# Install system tools in the invoking terminal so package managers can prompt if needed.
if [ "$1" = --prepare ]; then
  ensure_uv
  ensure_node
  ensure_ffmpeg
  exit 0
fi
if [ "$1" = __serve ]; then
  : "${RECAP_RUN_STATE:?Use recap up to start the app}" "${RECAP_LOG_DIR:?Use recap up to start the app}"
fi

# ---------------------------------------------------------------- machine
OS="$(uname -s)"; ARCH="$(uname -m)"; EXTRA=()
case "$OS" in
  Darwin)
    RAM="$(sysctl -n hw.memsize 2>/dev/null || true)"
    say "macOS $(sw_vers -productVersion) on $(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo "$ARCH")${RAM:+, $((RAM / 1073741824)) GB RAM}"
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

if [ "$1" = --check ]; then
  uv run --quiet python -c 'import json; from recapper.services import hardware, models; print(json.dumps({"hardware": hardware.info(), "models": models.inventory()}, indent=2))'
  exit 0
fi

# ---------------------------------------------------------------- install
python_extras
say "Python packages (uv sync ${EXTRA[*]:-}) in $UV_PROJECT_ENVIRONMENT"
uv sync --quiet ${EXTRA[@]+"${EXTRA[@]}"}

if [ ! -f frontend/dist/index.html ] || [ -n "$(find frontend/src frontend/index.html frontend/package.json frontend/package-lock.json frontend/vite.config.ts frontend/tsconfig.json -newer frontend/dist/index.html -print -quit 2>/dev/null)" ]; then
  say "Building the dashboard"
  node_modules_ok || { say "Node packages are missing or from another system: reinstalling"; install_node_modules; }
  ( cd frontend && npm run build --silent )
fi

# ---------------------------------------------------------------- start
# Read only the requested setting; never source .env as shell code.
envval() { { grep -E "^$1=" .env 2>/dev/null || true; } | tail -1 | cut -d= -f2- | tr -d '[:space:]"'"'"; }
PORT="${RECAP_PORT:-$(envval RECAP_PORT)}"
PORT="${PORT:-8765}"
case "$PORT" in ''|*[!0-9]*) PORT=0 ;; esac
if [ "${#PORT}" -gt 5 ] || [ "$((10#$PORT))" -lt 1 ] || [ "$((10#$PORT))" -gt 65535 ]; then
  warn "Invalid RECAP_PORT, using 8765"
  PORT=8765
fi
PORT="$((10#$PORT))"

port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
http_ready() { curl --connect-timeout 1 --max-time 2 -fs "$1" >/dev/null 2>&1; }
banner() {
  local stop_hint="recap down to stop"
  [ "${RECAP_ATTACHED:-0}" -eq 0 ] || stop_hint="Ctrl+C to stop"
  printf '\n\033[1;32m  ==================================================\033[0m\n'
  printf '\033[1;32m   Movie Recapper dashboard is running\033[0m\n'
  printf '\033[1;32m   Open in your browser:  \033[1;4m%s\033[0m\n' "$1"
  printf '\033[1;32m   Port: %s   (%s)\033[0m\n' "${1##*:}" "$stop_hint"
  printf '\033[1;32m  ==================================================\033[0m\n\n'
}
open_url() { if [ "$OS" = Darwin ]; then open "$1" || true; else xdg-open "$1" >/dev/null 2>&1 || true; fi; }

URL="http://127.0.0.1:$PORT"
# The port is taken by some other program: find the next free one.
if port_busy "$PORT"; then
  start=$PORT
  for ((p = PORT + 1; p <= start + 50 && p <= 65535; p++)); do port_busy "$p" || { PORT=$p; break; }; done
  [ "$PORT" = "$start" ] && die "no nearby port is available after $start; set RECAP_PORT in .env"
  warn "port $start is in use by another program, using $PORT instead"
  URL="http://127.0.0.1:$PORT"
fi

# ---------------------------------------------------------------- local AI (Ollama)
OLLAMA_PID=""
READY_PID=""
record_ollama() { printf '%s\n' "$*" > "$RECAP_RUN_STATE/ollama"; }
has_model() {  # has_model <host> <model>: is the model in that Ollama?
  OLLAMA_HOST="$1" ollama list 2>/dev/null | awk -v model="$2" 'NR>1 && ($1 == model || $1 == model ":latest") { found = 1 } END { exit !found }'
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
  OLLAMA_HOST="$1" ollama serve >>"$RECAP_LOG_DIR/ollama.log" 2>&1 &
  OLLAMA_PID=$!
  for _ in $(seq 1 40); do
    if http_ready "http://$1/api/tags"; then record_ollama "Managed · http://$1"; return 0; fi
    kill -0 "$OLLAMA_PID" 2>/dev/null || break
    sleep 0.5
  done
  warn "Ollama did not start (see recap logs ollama); continuing without it"
  stop_ollama
  record_ollama "Unavailable"
  return 1
}
start_ollama() {
  local mode models m host p
  mode="${RECAP_OLLAMA:-$(envval RECAP_OLLAMA)}"
  [ "$mode" = off ] && { record_ollama "Off"; say "Ollama: off (RECAP_OLLAMA=off)"; return 0; }
  command -v ollama >/dev/null || { record_ollama "CLI unavailable"; say "Ollama CLI is unavailable (optional: https://ollama.com)"; return 0; }
  host="${OLLAMA_HOST:-$(envval OLLAMA_HOST)}"; host="${host:-http://127.0.0.1:11434}"; host="${host#http://}"; host="${host%/}"
  models="$(model_file ollama)" || die "could not read models.json (see above)"   # names have no spaces

  if http_ready "http://$host/api/tags"; then
    record_ollama "External · http://$host"
    if has_models "$host" $models; then
      say "Ollama: using the one already running at $host"; return 0
    fi
    p=1; for m in $models; do own_has_model "$m" || p=0; done
    if [ "$p" -eq 1 ]; then
      # Another Ollama (e.g. the system service, with its own empty model store) holds the port, but this
      # user already downloaded the models: run our own on a free port instead of downloading it again.
      for p in $(seq 11435 11460); do
        port_busy "$p" && continue
        say "Ollama at $host does not have your models; starting our own on port $p with your models"
        if serve_ollama "127.0.0.1:$p"; then
          export OLLAMA_HOST="http://127.0.0.1:$p"
          return 0
        fi
        record_ollama "External · http://$host"
        break
      done
    fi
    say "Ollama: using the one already running at $host"
  else
    case "$host" in
      127.0.0.1:*|localhost:*) say "Ollama: starting the local AI server"; serve_ollama "$host" || return 0 ;;
      *) record_ollama "Unavailable · http://$host"; return 0 ;;
    esac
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
  OLLAMA_PID=""
}
cleanup() {
  if [ -n "$READY_PID" ]; then kill "$READY_PID" 2>/dev/null || true; fi
  stop_ollama
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
start_ollama

say "Starting on port $PORT ..."
# Once the server answers, print the URL below the startup logs (and open the browser).
( for _ in $(seq 1 120); do
    if http_ready "$URL/api/health"; then
      printf '%s\n' "$URL" > "$RECAP_RUN_STATE/url.tmp"
      mv "$RECAP_RUN_STATE/url.tmp" "$RECAP_RUN_STATE/url"
      banner "$URL"
      [ "$OPEN" -eq 1 ] && open_url "$URL"
      exit 0
    fi
    sleep 0.5
  done
  warn "server did not answer at $URL within 60 s; check the log above" ) &
READY_PID=$!
"$UV_PROJECT_ENVIRONMENT/bin/recapper" serve --port "$PORT" &
wait "$!"
