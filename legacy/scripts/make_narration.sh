#!/usr/bin/env bash
# Reads narration.txt (one paragraph per line) and makes narration/01.mp3, 02.mp3, ...
# with edge-tts (slower, deeper voice), then adds bass, a light echo and
# loudness normalization with ffmpeg. Files that already exist are skipped; delete one to redo it.
#
#   ./make_narration.sh            all lines
#   ./make_narration.sh 1          only line 1 (any list of line numbers works: 1 5 16)
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"           # movie-recapper/
PROJ="$ROOT/data/projects/${PROJECT:-demo}"   # moved here from whisper/ (see docs/MOVED.md)
cd "$PROJ"

VOICE="my-MM-ThihaNeural"
RATE="-15%"        # slower speech
PITCH="-8Hz"       # deeper voice
# After edge-tts: more bass, a light echo, then even loudness.
FX="bass=g=4:f=110,aecho=0.8:0.7:40:0.15,loudnorm"
TEXT="narration.txt"
OUT="narration"

EDGE_TTS="$ROOT/.venv/bin/edge-tts"
[ -x "$EDGE_TTS" ] || EDGE_TTS="$(command -v edge-tts || true)"
if [ -z "$EDGE_TTS" ]; then
  echo "edge-tts not found. Install it with: uv sync (in movie-recapper/)" >&2
  exit 1
fi
[ -f "$TEXT" ] || { echo "$TEXT not found" >&2; exit 1; }
mkdir -p "$OUT"

# Read all non-empty lines (strip Windows line endings).
lines=()
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  [ -n "${line// /}" ] && lines+=("$line")
done < "$TEXT"
total=${#lines[@]}

if [ $# -gt 0 ]; then picks=("$@"); else picks=($(seq 1 "$total")); fi

failed=()
for i in "${picks[@]}"; do
  if ! [[ "$i" =~ ^[0-9]+$ ]] || [ "$i" -lt 1 ] || [ "$i" -gt "$total" ]; then
    echo "Line $i does not exist ($TEXT has $total lines)" >&2; failed+=("$i"); continue
  fi
  n=$(printf "%02d" "$i")
  mp3="$OUT/$n.mp3"
  if [ -s "$mp3" ]; then
    echo "$i/$total skip $mp3 (exists)"; continue
  fi
  echo "$i/$total making $mp3"
  tmp="$OUT/.$n.partial.mp3"
  errlog="$OUT/.$n.error.log"
  ok=0
  for attempt in 1 2 3; do      # edge-tts is an online service; retry short network hiccups
    if "$EDGE_TTS" --voice "$VOICE" --rate="$RATE" --pitch="$PITCH" --text "${lines[$((i-1))]}" --write-media "$tmp" 2>"$errlog" && [ -s "$tmp" ]; then
      ok=1; break
    fi
    [ "$attempt" -lt 3 ] && { echo "  attempt $attempt failed, retrying..."; sleep 3; }
  done
  if [ "$ok" -eq 1 ]; then
    fxtmp="$OUT/.$n.fx.mp3"
    if ffmpeg -nostdin -hide_banner -loglevel error -y -i "$tmp" -af "$FX" \
         -ar 48000 -c:a libmp3lame -b:a 192k "$fxtmp" 2>"$errlog" && [ -s "$fxtmp" ]; then
      mv -f "$fxtmp" "$mp3"; rm -f "$tmp"
    else
      rm -f "$tmp" "$fxtmp"; echo "  FAILED $mp3 (ffmpeg effects):" >&2; tail -3 "$errlog" | sed 's/^/    /' >&2; failed+=("$n")
    fi
  else
    rm -f "$tmp"; echo "  FAILED $mp3:" >&2; tail -3 "$errlog" | sed 's/^/    /' >&2; failed+=("$n")
  fi
  rm -f "$errlog"
done

if [ ${#failed[@]} -gt 0 ]; then
  echo "Failed: ${failed[*]}" >&2; exit 1
fi
echo "Narration done: $OUT/"
