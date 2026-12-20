#!/bin/bash
# Cuts recap clips from a movie into ./clips
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"           # movie-recapper/
PROJ="$ROOT/data/projects/${PROJECT:-demo}"   # moved here from whisper/ (see docs/MOVED.md)
cd "$PROJ"
IN="source/movie.mp4"
OUT="clips"
mkdir -p "$OUT"

# start|end|name
CLIPS="
00:05:03|00:06:27|01_prison_escape_tunnel
00:06:40|00:07:31|02_letter_from_escaped_prisoner
00:07:31|00:08:43|03_old_rivals_meet
00:13:39|00:15:38|04_why_he_escaped_revenge
00:15:38|00:19:04|05_trolley_problem_lecture
00:23:38|00:26:10|06_rooftop_suicide_or_murder
00:30:14|00:30:53|07_village_massacre_story
00:33:53|00:37:05|08_origami_code_game
00:44:11|00:46:10|09_hypnosis_theory
00:49:24|00:52:16|10_second_letter_the_reader
00:53:41|00:55:29|11_dog_witness_in_class
01:05:40|01:06:26|12_revenge_is_regret
01:18:17|01:20:31|13_professor_philosophy
01:25:00|01:26:26|14_rooftop_jump_threat
01:27:52|01:28:37|15_bomb_at_protest
01:55:05|01:55:48|16_ending
"

echo "$CLIPS" | while IFS='|' read -r START END NAME; do
  [ -z "$START" ] && continue
  echo "Cutting $NAME ($START to $END)"
  ffmpeg -hide_banner -loglevel error -y -nostdin \
    -ss "$START" -to "$END" -i "$IN" \
    -c:v libx264 -preset veryfast -crf 20 -c:a aac -b:a 160k \
    "$OUT/$NAME.mp4"
done
echo "Done. Clips are in $OUT/"
