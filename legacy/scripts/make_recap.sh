#!/usr/bin/env bash
# Puts the narration over the clips and joins everything into recap_final.mp4.
#
# For each clip in vertical/ (or clips/ if vertical/ is empty), sorted by name:
#   clip 1 gets narration/01.mp3, clip 2 gets 02.mp3, ...
#   - trimmed to narration length + 0.5 s
#   - narration at full volume over the clip's own audio at 15 %
#   - libx264 crf 20 + aac -> recap_parts/NN.mp4
# Then all parts are joined in order into recap_final.mp4.
#
# A part is rebuilt only if it is missing or older than its clip or narration.
# Your previous version of this script is saved as make_recap.sh.bak.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"           # movie-recapper/
PROJ="$ROOT/data/projects/${PROJECT:-demo}"   # moved here from whisper/ (see docs/MOVED.md)
cd "$PROJ"

NARR="narration"
OUT="recap_parts"
FINAL="recap_final.mp4"
TAIL=0.5          # seconds kept after the narration ends
BG_VOL=0.15       # clip's original audio volume
CRF=20

# Pick the clip folder.
list_clips() { find "$1" -maxdepth 1 -type f \( -iname '*.mp4' -o -iname '*.mkv' \) ! -name '.*' 2>/dev/null | sort; }
SRC="vertical"
clips=()
while IFS= read -r f; do clips+=("$f"); done < <(list_clips "$SRC")
if [ ${#clips[@]} -eq 0 ]; then
  SRC="clips"
  while IFS= read -r f; do clips+=("$f"); done < <(list_clips "$SRC")
fi
total=${#clips[@]}
[ "$total" -gt 0 ] || { echo "No clips found in vertical/ or clips/" >&2; exit 1; }
echo "Using $total clips from $SRC/"
mkdir -p "$OUT"

duration() { ffprobe -v error -show_entries format=duration -of csv=p=0 "$1"; }
has_audio() { [ -n "$(ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 "$1")" ]; }

failed=(); warnings=(); parts=()
i=0
for clip in "${clips[@]}"; do
  i=$((i+1))
  n=$(printf "%02d" "$i")
  voice="$NARR/$n.mp3"
  part="$OUT/$n.mp4"
  name=$(basename "$clip")

  if [ ! -s "$voice" ]; then
    echo "$i/$total MISSING $voice for $name" >&2; failed+=("$n ($voice missing)"); continue
  fi

  vdur=$(duration "$voice"); cdur=$(duration "$clip")
  len=$(awk -v v="$vdur" -v t="$TAIL" 'BEGIN{printf "%.3f", v+t}')
  pad=$(awk -v l="$len" -v c="$cdur" 'BEGIN{p=l-c; printf "%.3f", (p>0?p:0)}')

  if awk -v v="$vdur" -v c="$cdur" 'BEGIN{exit !(v>c)}'; then
    msg="WARNING $n: narration (${vdur%.*}s) is longer than $name (${cdur%.*}s); the last frame is frozen to fit"
    echo "$msg" >&2; warnings+=("$msg")
  fi

  if [ -s "$part" ] && [ "$part" -nt "$voice" ] && [ "$part" -nt "$clip" ]; then
    echo "$i/$total skip $part (up to date)"; parts+=("$part"); continue
  fi
  echo "$i/$total $name + $voice -> $part (${len}s)"

  # Same frame rate, pixel format and audio format for every part, so they join cleanly.
  vf="[0:v]fps=25,setsar=1,format=yuv420p"
  awk -v p="$pad" 'BEGIN{exit !(p>0)}' && vf="$vf,tpad=stop_mode=clone:stop_duration=$pad"
  vf="$vf[v]"
  if has_audio "$clip"; then
    af="[0:a]aresample=48000,aformat=channel_layouts=stereo,volume=$BG_VOL[bg];[1:a]aresample=48000,aformat=channel_layouts=stereo[vo];[bg][vo]amix=inputs=2:duration=longest:normalize=0[a]"
  else
    af="[1:a]aresample=48000,aformat=channel_layouts=stereo,apad[a]"
  fi

  tmp="$OUT/.$n.partial.mp4"
  if ffmpeg -nostdin -hide_banner -loglevel error -stats -y \
       -i "$clip" -i "$voice" \
       -filter_complex "$vf;$af" -map "[v]" -map "[a]" -t "$len" \
       -c:v libx264 -preset medium -crf "$CRF" \
       -c:a aac -b:a 192k -ar 48000 -ac 2 -movflags +faststart "$tmp"; then
    mv -f "$tmp" "$part"; parts+=("$part")
  else
    rm -f "$tmp"; echo "  FAILED $name" >&2; failed+=("$n ($name)")
  fi
done

if [ ${#failed[@]} -gt 0 ]; then
  echo; echo "Not joining, because these parts failed:" >&2
  printf '  %s\n' "${failed[@]}" >&2
  exit 1
fi

echo "Joining ${#parts[@]} parts into $FINAL"
listfile="$OUT/.concat.txt"
: > "$listfile"
for p in "${parts[@]}"; do printf "file '%s'\n" "$PWD/$p" >> "$listfile"; done
tmp=".recap_final.partial.mp4"
if ffmpeg -nostdin -hide_banner -loglevel error -y -f concat -safe 0 -i "$listfile" \
     -c copy -movflags +faststart "$tmp"; then
  mv -f "$tmp" "$FINAL"; rm -f "$listfile"
else
  rm -f "$tmp" "$listfile"; echo "Joining failed" >&2; exit 1
fi

echo "Done: $FINAL ($(duration "$FINAL" | cut -d. -f1)s)"
if [ ${#warnings[@]} -gt 0 ]; then
  echo; echo "Warnings:"; printf '  %s\n' "${warnings[@]}"
fi
