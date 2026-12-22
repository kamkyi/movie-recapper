#!/usr/bin/env bash
# Movie Recapper: clean rebuild, like `docker compose build --no-cache`. For when something is broken,
# or after moving the drive between a Mac and Ubuntu.
#
#   ./build-no-cache.sh               all stages, from scratch
#   ./build-no-cache.sh --backend     delete the Python environment, download and install every package again
#   ./build-no-cache.sh --frontend    delete node_modules and the dashboard build, download and build again
#   ./build-no-cache.sh --models      download every model enabled in models.json again
#   (flags can be combined, e.g. ./build-no-cache.sh --backend --frontend)
#
# Everything comes from the internet again, not from the uv / npm caches.
# Never touches: your code, .env, data/ (projects). Models only with --models or no flag.
# For a quick update that keeps what works, use ./build.sh (same flags). Then start with ./recap.sh
set -euo pipefail
cd "$(dirname "$0")"
. scripts/recap-env.sh

say()  { printf '\033[1;34m[build]\033[0m %s\n' "$*"; }
die()  { printf '\033[1;31m[build]\033[0m %s\n' "$*" >&2; exit 1; }
usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; }

FRESH=1
. scripts/build-lib.sh
parse_stages "$@"
run_stages
say "Done. Start the app with: ./recap.sh"
