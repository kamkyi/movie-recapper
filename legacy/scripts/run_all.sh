#!/usr/bin/env bash
# Makes the narration MP3s, then builds recap_final.mp4.
set -euo pipefail
cd "$(dirname "$0")"
./make_narration.sh
./make_recap.sh
