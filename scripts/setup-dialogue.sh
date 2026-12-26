#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
. scripts/recap-env.sh
say() { printf '[dialogue] %s\n' "$*"; }
die() { say "$*" >&2; exit 1; }
ensure_uv
ensure_ffmpeg

DIRECTORY="$PWD/data/dialogue-toolchain"
mkdir -p "$DIRECTORY"
export UV_CACHE_DIR="$DIRECTORY/cache"
export UV_PYTHON_INSTALL_DIR="$DIRECTORY/python"
if [ ! -x "$DIRECTORY/.venv/bin/python" ]; then
  uv venv --python 3.12 "$DIRECTORY/.venv"
fi
uv pip install --python "$DIRECTORY/.venv/bin/python" 'onnxruntime>=1.20,<2' 'numpy>=1.26,<3'

MODEL="$DIRECTORY/bandit_v2_speech.onnx"
verify() {
  "$DIRECTORY/.venv/bin/python" -c 'import hashlib, sys
with open(sys.argv[1], "rb") as src:
    sys.exit(hashlib.file_digest(src, "sha256").hexdigest() != "33a0c717281c33d582a6d958da12c7e50aa2a91281f0e8e525784b236bf509fb")' "$1"
}
if [ ! -f "$MODEL" ] || ! verify "$MODEL"; then
  PART="$(mktemp "$DIRECTORY/partial.XXXXXX")"
  trap 'rm -f -- "$PART"' EXIT
  curl -fLsS --retry 2 'https://huggingface.co/rostrumstudios/bandit-v2/resolve/main/bandit_v2_speech.onnx' -o "$PART"
  verify "$PART" || die "The download did not match the published model checksum."
  mv "$PART" "$MODEL"
fi
say "Bandit dialogue isolation is ready"
