#!/usr/bin/env bash
# Movie Recapper: clean rebuild, like `docker compose build --no-cache`.
#
#   ./build-no-cache.sh            delete installed packages and build them again for this computer
#   ./build-no-cache.sh --models   same, and download any of the 3 model files that are missing
#
# Deletes:      the Python environment of this computer, frontend/node_modules, frontend/dist,
#               __pycache__ folders, ._* files macOS leaves on exFAT drives, the old .venv on the drive
# Never touches: your code, .env, data/, models/
#
# Then start the app with ./recap.sh
set -euo pipefail
cd "$(dirname "$0")"
. scripts/recap-env.sh

MODELS=0
for a in "$@"; do
  case "$a" in
    --models) MODELS=1 ;;
    *) echo "usage: $0 [--models]" >&2; exit 2 ;;
  esac
done

say()  { printf '\033[1;34m[build]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[build]\033[0m %s\n' "$*" >&2; exit 1; }

ensure_uv
ensure_node

EXTRA=()
if [ "$(uname -s)" = Linux ] && command -v nvidia-smi >/dev/null && nvidia-smi >/dev/null 2>&1; then
  EXTRA=(--extra nvidia)
fi

# ---------------------------------------------------------------- clean
say "Cleaning"
rm -rf "$UV_PROJECT_ENVIRONMENT" .venv frontend/node_modules frontend/dist
find . \( -path ./data -o -path ./models \) -prune -o -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
find . \( -path ./data -o -path ./models \) -prune -o -name '._*' -type f -exec rm -f {} + 2>/dev/null || true

# ---------------------------------------------------------------- build
say "Python packages (uv sync ${EXTRA[*]:-}) into $UV_PROJECT_ENVIRONMENT"
uv sync --reinstall ${EXTRA[@]+"${EXTRA[@]}"}

say "Node packages"
install_node_modules

say "Building the dashboard"
( cd frontend && npm run build --silent )

# ---------------------------------------------------------------- models (optional)
if [ "$MODELS" -eq 1 ]; then
  command -v curl >/dev/null || die "missing: curl"
  get() {  # get <file> <url>
    if [ -s "$1" ]; then say "model already there: $1"; return; fi
    say "downloading $1"
    mkdir -p "$(dirname "$1")"
    curl -fL --progress-bar -o "$1.part" "$2" && mv "$1.part" "$1"
  }
  get models/whisper/ggml-large-v3-turbo.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
  get models/vad/ggml-silero-v5.1.2.bin      https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin
fi
# The face model is tiny (1 MB) and face tracking needs it: always fetch it.
FACE=models/face/blaze_face_full_range.tflite
if [ ! -s "$FACE" ] && command -v curl >/dev/null; then
  say "downloading $FACE"
  mkdir -p models/face
  curl -fsSL -o "$FACE.part" https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_full_range/float16/latest/blaze_face_full_range.tflite \
    && mv "$FACE.part" "$FACE" || say "face model download failed (the app retries on first use)"
fi

# ---------------------------------------------------------------- check
uv run --quiet python -c 'import fastapi, uvicorn, recapper' || die "Python packages did not install correctly"
say "Done. Start the app with: ./recap.sh"
