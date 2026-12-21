# Build stages shared by build.sh (FRESH=0: keep what works) and build-no-cache.sh (FRESH=1: start over).
# Sourced after scripts/recap-env.sh and after say/die are defined.
#
#   stage_backend    Python packages (uv), ffmpeg
#   stage_frontend   Node packages, then the dashboard build
#   stage_models     the model files this computer uses
#
# FRESH=1 deletes what a stage owns first (for models: deletes and downloads them again).

FRESH="${FRESH:-0}"

parse_stages() {  # parse_stages "$@": sets DO_BACKEND / DO_FRONTEND / DO_MODELS (none given = all)
  DO_BACKEND=0; DO_FRONTEND=0; DO_MODELS=0
  local any=0
  for a in "$@"; do
    case "$a" in
      --backend) DO_BACKEND=1; any=1 ;;
      --frontend) DO_FRONTEND=1; any=1 ;;
      --models) DO_MODELS=1; any=1 ;;
      -h|--help) usage; exit 0 ;;
      *) echo "unknown option: $a" >&2; usage >&2; exit 2 ;;
    esac
  done
  [ "$any" -eq 1 ] || { DO_BACKEND=1; DO_FRONTEND=1; DO_MODELS=1; }
}

nvidia_extra() {
  EXTRA=()
  if [ "$(uname -s)" = Linux ] && command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
    EXTRA=(--extra nvidia)
  fi
}

# ---------------------------------------------------------------- backend
stage_backend() {
  ensure_uv
  ensure_ffmpeg
  nvidia_extra
  if [ "$FRESH" -eq 1 ]; then
    say "backend: deleting the Python environment and caches"
    rm -rf "$UV_PROJECT_ENVIRONMENT" .venv
    find . \( -path ./data -o -path ./models -o -path ./frontend/node_modules \) -prune -o \
      -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
    find . \( -path ./data -o -path ./models -o -path ./frontend/node_modules \) -prune -o \
      -name '._*' -type f -exec rm -f {} + 2>/dev/null || true
    say "backend: Python packages (uv sync ${EXTRA[*]:-}, reinstall) into $UV_PROJECT_ENVIRONMENT"
    uv sync --reinstall ${EXTRA[@]+"${EXTRA[@]}"}
  else
    say "backend: Python packages (uv sync ${EXTRA[*]:-}) into $UV_PROJECT_ENVIRONMENT"
    uv sync ${EXTRA[@]+"${EXTRA[@]}"}
  fi
  uv run --quiet python -c 'import fastapi, uvicorn, recapper' || die "Python packages did not install correctly"
  say "backend: ready"
}

# ---------------------------------------------------------------- frontend
stage_frontend() {
  ensure_node
  if [ "$FRESH" -eq 1 ]; then
    say "frontend: deleting node_modules and the old build"
    rm -rf frontend/node_modules frontend/dist
    install_node_modules
  elif ! node_modules_ok; then
    say "frontend: Node packages missing or from another system: installing"
    install_node_modules
  fi
  say "frontend: building the dashboard"
  ( cd frontend && npm run build --silent ) || die "dashboard build failed"
  say "frontend: ready"
}

# ---------------------------------------------------------------- models
_envval() { { grep -E "^$1=" .env 2>/dev/null || true; } | tail -1 | cut -d= -f2- | tr -d '[:space:]"'"'"; }
_port_busy() { (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }

_get() {  # _get <file> <url>: (FRESH: delete first) download unless already there
  [ "$FRESH" -eq 1 ] && rm -f "$1"
  if [ -s "$1" ]; then say "models: already there: $1"; return 0; fi
  command -v curl >/dev/null || sys_install curl
  say "models: downloading $1"
  mkdir -p "$(dirname "$1")"
  curl -fL --progress-bar -o "$1.part" "$2" && mv "$1.part" "$1" || say "models: download failed: $1 (try again later)"
}

_faster_whisper() {
  uv run --quiet python -c 'import faster_whisper' 2>/dev/null || return 0     # not this computer's engine
  local hub="${HF_HOME:-$HOME/.cache/huggingface}/hub/models--Systran--faster-whisper-medium"
  if [ "$FRESH" -eq 1 ] && [ -d "$hub" ]; then
    say "models: deleting faster-whisper medium"
    rm -rf "$hub"
  fi
  say "models: faster-whisper medium for transcription (1.5 GB; skipped if already complete)"
  uv run --quiet python -c 'from faster_whisper.utils import download_model; download_model("medium")' \
    && say "models: faster-whisper medium ready" || say "models: faster-whisper download failed (the app retries on first use)"
}

_ollama_vision() {
  local model name tag p opid
  [ "$(_envval RECAP_OLLAMA)" = off ] && { say "models: Ollama is off in .env (RECAP_OLLAMA=off)"; return 0; }
  command -v ollama >/dev/null || { say "models: Ollama not installed: Look at scenes uses the cloud AI (optional: https://ollama.com)"; return 0; }
  model="$(_envval RECAP_VISION_MODEL)"; model="${model:-moondream}"
  name="${model%%:*}"; tag="${model#*:}"; [ "$tag" = "$model" ] && tag=latest
  if [ "$FRESH" -eq 0 ] && [ -f "${OLLAMA_MODELS:-$HOME/.ollama/models}/manifests/registry.ollama.ai/library/$name/$tag" ]; then
    say "models: already there: $model (Ollama)"; return 0
  fi
  # A private Ollama on a free port, so the model lands in ~/.ollama (the store recap.sh uses) even if a
  # system service holds the normal port.
  for p in $(seq 11435 11460); do _port_busy "$p" || break; done
  OLLAMA_HOST="127.0.0.1:$p" ollama serve >/dev/null 2>&1 & opid=$!
  for _ in $(seq 1 40); do curl -fs "http://127.0.0.1:$p/api/tags" >/dev/null 2>&1 && break; sleep 0.5; done
  if [ "$FRESH" -eq 1 ]; then
    say "models: deleting $model (Ollama)"
    OLLAMA_HOST="127.0.0.1:$p" ollama rm "$model" >/dev/null 2>&1 || true
  fi
  say "models: downloading $model for Look at scenes (Ollama)"
  OLLAMA_HOST="127.0.0.1:$p" ollama pull "$model" || say "models: $model download failed (recap.sh tries again)"
  kill "$opid" 2>/dev/null; wait "$opid" 2>/dev/null || true
}

stage_models() {
  ensure_uv
  # Face tracking: tiny, always needed.
  _get models/face/blaze_face_full_range.tflite \
    https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_full_range/float16/latest/blaze_face_full_range.tflite
  # Transcription on Linux (NVIDIA extra): faster-whisper, in the Hugging Face cache.
  _faster_whisper
  # Transcription on macOS: whisper.cpp files (only useful with whisper-cli installed).
  if command -v whisper-cli >/dev/null; then
    _get models/whisper/ggml-large-v3-turbo.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
    _get models/vad/ggml-silero-v5.1.2.bin      https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin
  fi
  # Look at scenes: the local vision model.
  _ollama_vision
  say "models: done"
}

run_stages() {
  [ "$DO_BACKEND" -eq 1 ] && stage_backend
  [ "$DO_FRONTEND" -eq 1 ] && stage_frontend
  [ "$DO_MODELS" -eq 1 ] && stage_models
  return 0
}
