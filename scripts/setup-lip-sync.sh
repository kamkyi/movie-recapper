#!/usr/bin/env bash
# Prepare the optional local portrait engine in an isolated Python environment.
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/recap-env.sh
say() { printf '[studio] %s\n' "$*"; }
die() { say "$*" >&2; exit 1; }
ensure_uv
ensure_ffmpeg

TOOLCHAIN="$PWD/data/studio-toolchain"
mkdir -p "$TOOLCHAIN"
export UV_CACHE_DIR="$TOOLCHAIN/cache"
export UV_PYTHON_INSTALL_DIR="$TOOLCHAIN/python"
export HF_HOME="$TOOLCHAIN/hf" HF_HUB_DISABLE_TELEMETRY=1
export IMAGEIO_FFMPEG_EXE="$(command -v ffmpeg)"
SOURCE='ampixa-talkinghead @ git+https://github.com/Ampixa/talkinghead.git@887c7fc0581cd58ec68ab5f3951722befa861109'

if [ "$(uname -s)-$(uname -m)" = Darwin-arm64 ]; then
  REQUIREMENT="$SOURCE"
elif [ "$(uname -s)" = Linux ]; then
  REQUIREMENT="ampixa-talkinghead[torch] @ ${SOURCE#* @ }"
else
  die "The bundled setup supports Apple Silicon and Linux. Configure RECAP_LIP_SYNC_EXECUTABLE for another local installation."
fi
if [ ! -x "$TOOLCHAIN/.venv/bin/python" ]; then
  uv venv --python 3.11 "$TOOLCHAIN/.venv"
fi
if [ "$(uname -s)" = Linux ]; then
  uv pip install --python "$TOOLCHAIN/.venv/bin/python" --torch-backend cpu "$REQUIREMENT"
else
  uv pip install --python "$TOOLCHAIN/.venv/bin/python" "$REQUIREMENT"
fi

say "Downloading model weights and rendering the bundled test locally"
SMOKE="$(mktemp -d)"
trap 'rm -rf -- "$SMOKE"' EXIT
"$TOOLCHAIN/.venv/bin/talkinghead" --example -o "$SMOKE/online.mp4"
HF_HUB_OFFLINE=1 "$TOOLCHAIN/.venv/bin/talkinghead" --example -o "$SMOKE/offline.mp4"
test -s "$SMOKE/offline.mp4"
touch "$TOOLCHAIN/ready"
say "Local lip sync is ready"
if ! command -v espeak-ng >/dev/null; then
  say "For offline text-to-speech, install espeak-ng with Homebrew or your system package manager. Recordings already work."
fi
