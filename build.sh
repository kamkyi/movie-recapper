#!/usr/bin/env bash
# Movie Recapper: build / update, keeping what already works (fast). Like `docker compose build`.
#
#   ./build.sh                  all stages
#   ./build.sh --backend        Python packages (and ffmpeg)
#   ./build.sh --frontend       Node packages if needed, then the dashboard
#   ./build.sh --models         download the models enabled in models.json that are MISSING (never re-downloads)
#   (flags can be combined, e.g. ./build.sh --backend --frontend)
#
# Something broken, or moved the drive to another computer? Use ./build-no-cache.sh (same flags).
# Then start the app with ./recap.sh (it also runs the missing parts of this by itself).
set -euo pipefail
cd "$(dirname "$0")"
. scripts/recap-env.sh

say()  { printf '\033[1;34m[build]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[build]\033[0m %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; }

FRESH=0
. scripts/build-lib.sh
parse_stages "$@"
run_stages
say "Done. Start the app with: ./recap.sh"
