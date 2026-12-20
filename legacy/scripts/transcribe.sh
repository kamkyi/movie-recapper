#!/usr/bin/env bash
# Make .srt subtitles (and .txt transcripts) with whisper.cpp for every .wav
# in audios/, written next to each .wav.
#
# Step 1 (see README.md): extract audio from movies/ into audios/ with ffmpeg.
# Step 2: run this script.
#
# Usage:
#   ./transcribe.sh            # auto-detect language per file
#   ./transcribe.sh zh         # force a language (zh, en, my, ja, ...)
#   ./transcribe.sh en -tr     # anything after the language is passed to whisper-cli
#                              # (-tr = translate to English)
#
# WAVs that already have a .srt are skipped. Delete the .srt to redo one.

set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"           # movie-recapper/
PROJ="$ROOT/data/projects/${PROJECT:-demo}"   # moved here from whisper/ (see docs/MOVED.md)
AUDIO_DIR="$PROJ/audio"
MODEL="$ROOT/models/whisper/ggml-large-v3-turbo.bin"
VAD_MODEL="$ROOT/models/vad/ggml-silero-v5.1.2.bin"   # Silero VAD: skips silence/music so whisper doesn't drift or drop lines
MAX_LEN=42                                  # max characters per subtitle cue (raise to ~80 for zh/my if cues are too short)
LANG_OPT="${1:-auto}"
shift 2>/dev/null || true
EXTRA_ARGS=("$@")

command -v whisper-cli >/dev/null || { echo "whisper-cli not found (brew install whisper-cpp)"; exit 1; }
command -v ffmpeg      >/dev/null || { echo "ffmpeg not found (brew install ffmpeg)"; exit 1; }
[ -f "$MODEL" ]     || { echo "Model not found: $MODEL (see README.md)"; exit 1; }
[ -f "$VAD_MODEL" ] || { echo "VAD model not found: $VAD_MODEL (see README.md)"; exit 1; }
[ -d "$AUDIO_DIR" ] || { echo "Folder not found: $AUDIO_DIR (see README.md)"; exit 1; }

TMP="$(mktemp -d "${TMPDIR:-/tmp}/transcribe.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

# Whisper's auto-detect only listens to the first 30 s, which is often music or
# silence in a film. So detect from a 30 s clip taken from the middle instead.
detect_language() {
  local wav="$1" dur mid lang
  dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$wav" 2>/dev/null)
  mid=$(awk -v d="${dur:-0}" 'BEGIN { m = d/2 - 15; if (m < 0) m = 0; printf "%d", m }')
  ffmpeg -nostdin -hide_banner -loglevel error -y -ss "$mid" -t 30 -i "$wav" -ar 16000 -ac 1 "$TMP/probe.wav" || return 1
  lang=$(whisper-cli -m "$MODEL" -f "$TMP/probe.wav" -l auto -dl 2>&1 \
         | sed -n 's/.*auto-detected language: \([a-z]*\).*/\1/p' | head -1)
  echo "${lang:-auto}"
}

fmt_time() { printf '%02d:%02d:%02d' $(($1/3600)) $(($1%3600/60)) $(($1%60)); }

# Show whisper's subtitle lines live with a percentage and time left.
show_progress() {
  local total="$1" t0="$SECONDS" line ts h m s pos pct el left text
  while IFS= read -r line; do
    case "$line" in
      "["*"-->"*"]"*)
        ts="${line#*--> }"; ts="${ts%%]*}"          # end time, hh:mm:ss.mmm
        IFS=: read -r h m s <<< "$ts"
        pos=$((10#$h * 3600 + 10#$m * 60 + 10#${s%%.*}))
        pct=0; [ "$total" -gt 0 ] && pct=$((pos * 100 / total))
        [ "$pct" -gt 100 ] && pct=100
        el=$((SECONDS - t0)); left="--:--:--"
        [ "$pos" -gt 0 ] && left=$(fmt_time $(( el * (total - pos) / pos )))
        text="${line#*]}"; text="${text#"${text%%[![:space:]]*}"}"
        printf '[%3d%%] %s / %s  left %s | %s\n' "$pct" "$(fmt_time $pos)" "$(fmt_time "$total")" "$left" "$text"
        ;;
    esac
  done
}

# Collect the file list first so we can show "file 2 of 5".
files=()
while IFS= read -r -d '' f; do files+=("$f"); done < <(
  find "$AUDIO_DIR" -maxdepth 1 -type f -iname '*.wav' ! -name '._*' -print0 | sort -z)

found=${#files[@]}; n=0; done_count=0; skipped=0; failed=0
echo "Found $found .wav file(s) in $AUDIO_DIR"

for f in ${files[@]+"${files[@]}"}; do
  n=$((n + 1))
  base="${f%.*}"
  name="$(basename "$f")"

  if [ -f "$base.srt" ]; then
    echo "[$n/$found] SKIP  $name (already has .srt)"
    skipped=$((skipped + 1))
    continue
  fi

  echo
  echo "[$n/$found] ==> $name"

  # Use the WAV as-is if it is already 16 kHz mono PCM (the README's ffmpeg
  # command makes it so); otherwise convert a temporary copy.
  fmt=$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name,sample_rate,channels \
        -of csv=p=0 "$f" 2>/dev/null)
  if [ "$fmt" = "pcm_s16le,16000,1" ]; then
    wav="$f"
  else
    wav="$TMP/audio16k.wav"
    echo "      converting to 16 kHz mono..."
    if ! ffmpeg -nostdin -hide_banner -loglevel error -y -i "$f" -vn -ar 16000 -ac 1 -c:a pcm_s16le "$wav"; then
      echo "      FAIL  could not convert $name"
      failed=$((failed + 1))
      continue
    fi
  fi
  dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$wav" 2>/dev/null)
  dur=${dur%%.*}; dur=${dur:-0}
  echo "      length: $(fmt_time "$dur")"

  lang="$LANG_OPT"
  if [ "$lang" = "auto" ]; then
    echo "      detecting language..."
    lang=$(detect_language "$wav")
    echo "      language: $lang"
  fi

  start=$(date +%s)
  log="$base.whisper.log"
  # -mc 0    : stops whisper repeating the same line over and over (e.g. during music)
  # --vad    : only feed speech to whisper (fixes skipped lines + drifting timestamps)
  # -ml -sow : split into short cues at word boundaries so each cue has its own timing
  whisper-cli -m "$MODEL" -f "$wav" -l "$lang" -mc 0 \
    --vad -vm "$VAD_MODEL" -ml "$MAX_LEN" -sow \
    -osrt -otxt -of "$base" \
    ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"} 2>&1 | tee "$log" | show_progress "$dur"
  rc=${PIPESTATUS[0]}

  if [ "$rc" -eq 0 ]; then
    rm -f "$log"
    echo "      DONE  $(basename "$base").srt + .txt  (took $(fmt_time $(( $(date +%s) - start ))))"
    done_count=$((done_count + 1))
  else
    rm -f "$base.srt" "$base.txt"
    echo "      FAIL  whisper-cli error, see $(basename "$log")"
    failed=$((failed + 1))
  fi
done

echo
echo "Finished: $found file(s), $done_count transcribed, $skipped skipped, $failed failed."
