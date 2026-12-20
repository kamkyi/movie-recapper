#!/bin/bash
# vertical/*.mp4|mkv  ->  final/<same name>
# Cuts the black bars, the burned-in subtitles and the watermark off the top and
# bottom of each vertical clip. The clean picture stays in the middle, and a
# mirrored (flipped, blurred, darkened) copy of it fills the space above and below.
# usage: ./mirror_bg_all.sh
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"           # movie-recapper/
PROJ="$ROOT/data/projects/${PROJECT:-demo}"   # moved here from whisper/ (see docs/MOVED.md)
DIR="$PROJ"
IN_DIR="$DIR/vertical"
OUT_DIR="$DIR/final"

# The clean picture band inside the 1080x1920 vertical clip, in pixels from the top.
# Measured on these clips: the picture starts at y=232 and the subtitles begin at y=1488.
# If any subtitle still shows, lower KEEP_BOTTOM; if you see black at the top, raise KEEP_TOP.
KEEP_TOP=240
KEEP_BOTTOM=1456
BLUR=12          # blur of the mirrored background (0 = sharp mirror)
DARKEN=0.15      # 0 = same brightness as the video, 0.3 = much darker
CRF=20

W=1080; H=1920
BAND=$((KEEP_BOTTOM - KEEP_TOP))
PAD_TOP=$(((H - BAND) / 2))
PAD_BOT=$((H - BAND - PAD_TOP))
if [ "$BAND" -le 0 ] || [ "$PAD_TOP" -gt "$BAND" ] || [ "$PAD_BOT" -gt "$BAND" ]; then
  echo "KEEP_TOP/KEEP_BOTTOM leave a band of $BAND px; it must be between $((H / 3)) and $H"; exit 1
fi

bg="vflip"
[ "$BLUR" -gt 0 ] && bg="$bg,boxblur=$BLUR:1"
bg="$bg,eq=brightness=-$DARKEN"
FILTER="[0:v]crop=$W:$BAND:0:$KEEP_TOP,split=3[fg][t][b];\
[t]crop=$W:$PAD_TOP:0:0,$bg[top];\
[b]crop=$W:$PAD_BOT:0:$((BAND - PAD_BOT)),$bg[bot];\
[top][fg][bot]vstack=inputs=3,format=yuv420p[v]"

[ -d "$IN_DIR" ] || { echo "No vertical/ folder: $IN_DIR (run ./face_focus_all.sh first)"; exit 1; }
mkdir -p "$OUT_DIR"

clips=()
while IFS= read -r -d '' f; do clips+=("$f"); done < <(
  find "$IN_DIR" -maxdepth 1 -type f \( -iname '*.mp4' -o -iname '*.mkv' \) ! -name '.*' -print0 | sort -z)
total=${#clips[@]}
[ "$total" -eq 0 ] && { echo "No .mp4/.mkv files in $IN_DIR"; exit 0; }

failed=(); made=0; skipped=0; i=0
for f in "${clips[@]}"; do
  i=$((i + 1))
  name="$(basename "$f")"
  out="$OUT_DIR/$name"
  if [ -f "$out" ]; then
    echo "$i/$total skip $name (already in final/)"
    skipped=$((skipped + 1)); continue
  fi
  echo "$i/$total processing $name"
  part="$OUT_DIR/.${name%.*}.partial.${name##*.}"
  # -sn/-dn drop any subtitle or data streams; only the picture and the original audio are kept.
  if ffmpeg -nostdin -hide_banner -loglevel error -stats -y -i "$f" \
       -filter_complex "$FILTER" -map "[v]" -map "0:a?" \
       -c:v libx264 -preset medium -crf "$CRF" -c:a copy -sn -dn \
       -movflags +faststart "$part"; then
    mv "$part" "$out"; made=$((made + 1))
  else
    rm -f "$part"; echo "    FAILED: $name"; failed+=("$name")
  fi
done

echo
echo "Done: $made made, $skipped skipped, ${#failed[@]} failed (of $total)."
if [ ${#failed[@]} -gt 0 ]; then
  echo "Failed clips:"; printf '  %s\n' "${failed[@]}"; exit 1
fi
