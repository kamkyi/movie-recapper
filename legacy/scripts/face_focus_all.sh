#!/bin/bash
# Turn every .mp4/.mkv in clips/ into a 9:16 face-following clip in vertical/.
# usage: ./face_focus_all.sh
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"           # movie-recapper/
PROJ="$ROOT/data/projects/${PROJECT:-demo}"   # moved here from whisper/ (see docs/MOVED.md)
DIR="$PROJ"
IN_DIR="$DIR/clips"
OUT_DIR="$DIR/vertical"
VENV="$ROOT/.venv"

[ -f "$VENV/bin/activate" ] || { echo "venv not found: $VENV (see README.md)"; exit 1; }
# shellcheck disable=SC1091
source "$VENV/bin/activate"
[ -d "$IN_DIR" ] || { echo "No clips/ folder: $IN_DIR"; exit 1; }
mkdir -p "$OUT_DIR"

clips=()
while IFS= read -r -d '' f; do clips+=("$f"); done < <(
  find "$IN_DIR" -maxdepth 1 -type f \( -iname '*.mp4' -o -iname '*.mkv' \) ! -name '._*' -print0 | sort -z)

total=${#clips[@]}
[ "$total" -eq 0 ] && { echo "No .mp4/.mkv files in $IN_DIR"; exit 0; }

failed=()
done_n=0
skipped=0
i=0
for f in "${clips[@]}"; do
  i=$((i + 1))
  name="$(basename "$f")"
  out="$OUT_DIR/$name"
  if [ -f "$out" ]; then
    echo "$i/$total skip $name (already in vertical/)"
    skipped=$((skipped + 1))
    continue
  fi
  echo "$i/$total processing $name"
  if python "$HERE/face_focus.py" "$f" "$out"; then
    done_n=$((done_n + 1))
  else
    echo "    FAILED: $name"
    failed+=("$name")
  fi
done

echo
echo "Done: $done_n made, $skipped skipped, ${#failed[@]} failed (of $total)."
if [ ${#failed[@]} -gt 0 ]; then
  echo "Failed clips:"
  printf '  %s\n' "${failed[@]}"
  exit 1
fi
