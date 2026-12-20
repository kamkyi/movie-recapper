> **Moved.** These scripts now live in `movie-recapper/legacy/scripts/` and work on
> `data/projects/demo/` (set `PROJECT=<slug>` for another project) with models from `models/`.
> The same steps are built into the app: `uv run recapper --help`. See `docs/MOVED.md`.

# Whisper subtitles: two-step workflow

```
whisper/
├── movies/        put your video files here
├── audios/        step 1 writes the WAVs here; step 2 writes the .srt next to each WAV
├── transcribe.sh  step 2
└── README.md
```

Run every command below from this folder:

```bash
cd /Volumes/portable/whisper
```

## 0. One-time setup: models

`transcribe.sh` needs these two model files next to it. They were **missing** when this README was written. Download them once (about 1.6 GB in total):

```bash
curl -L -o ggml-large-v3-turbo.bin https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin
curl -L -o ggml-silero-v5.1.2.bin  https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin
```

You also need `brew install ffmpeg whisper-cpp`.

## 1. Extract audio: movies/ → audios/

This finds every video in `movies/` (mp4, mkv, mov, avi or webm, in any letter case) and writes `audios/<same name>.wav` as 16 kHz mono 16-bit PCM. It skips any movie that already has a WAV, and names with spaces work:

```bash
find movies -type f ! -name '._*' \( -iname '*.mp4' -o -iname '*.mkv' -o -iname '*.mov' -o -iname '*.avi' -o -iname '*.webm' \) -exec sh -c 'for f do b=$(basename "$f"); out="audios/${b%.*}.wav"; if [ -f "$out" ]; then echo "SKIP  $out"; else echo "==>   $f"; ffmpeg -nostdin -hide_banner -loglevel error -y -i "$f" -map 0:a:0 -vn -ac 1 -ar 16000 -c:a pcm_s16le -f wav "$out.part" && mv "$out.part" "$out" || { rm -f "$out.part"; echo "FAIL  $f"; }; fi; done' sh {} +
```

Each WAV is written to `.part` first and renamed only when ffmpeg finishes, so stopping halfway (Ctrl-C) never leaves a half-made WAV that later runs would skip.

If two movies share a base name (`film.mp4` and `film.mkv`), only the first one gets a WAV.

## 2. Make subtitles: audios/*.wav → audios/*.srt

```bash
./transcribe.sh        # detect the language of each file
./transcribe.sh zh     # or force a language: zh, en, my, ja, ...
./transcribe.sh en -tr # anything after the language goes to whisper-cli (-tr = translate to English)
```

This writes `audios/<name>.srt` and `audios/<name>.txt` and skips any WAV that already has a `.srt`. To redo a file, delete its `.srt`.

It runs whisper.cpp with large-v3-turbo plus Silero VAD (`--vad`), and splits subtitles at word boundaries into lines of up to 42 characters (`-ml 42 -sow`). If Chinese or Burmese subtitles come out too short, raise `MAX_LEN` near the top of `transcribe.sh` to about 80.

The original script is saved as `transcribe.sh.bak`.

---

# Vertical clips (9:16, the crop follows the face)

Turns every `.mp4`/`.mkv` in `clips/` into a 1080x1920 clip in `vertical/` with the same file name. MediaPipe face detection finds the biggest face in every frame. The crop follows it smoothly, keeps its last position when no face is found, and jumps at scene cuts instead of panning across them. Video is re-encoded with libx264 (crf 20) and the original audio is copied in unchanged.

```bash
./face_focus_all.sh
```

- It prints progress like `3/16 processing 03_old_rivals_meet.mp4`, skips any clip that already exists in `vertical/`, keeps going if a clip fails, and lists failed clips at the end. Delete a file from `vertical/` to redo it.
- One clip by hand: `.venv/bin/python face_focus.py clips/IN.mp4 vertical/OUT.mp4`
- To change how smooth the camera is, edit `SMOOTH_SECONDS` near the top of `face_focus.py` (higher = calmer).

One-time setup, only if `.venv/` or `models/` is missing (both are installed already):

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
.venv/bin/pip install mediapipe opencv-python
mkdir -p models && curl -L -o models/blaze_face_full_range.tflite https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_full_range/float16/latest/blaze_face_full_range.tflite
```

## Final clips: no black bars or subtitles, mirrored background

Run this after `./face_focus_all.sh`. It turns `vertical/` into `final/` with the same file names:

```bash
./mirror_bg_all.sh
```

It cuts the top black bar (and the watermark in it) and the bottom subtitle area off each vertical clip, keeping only the clean picture band (y 240–1456). The band stays in the middle of a 1080x1920 frame, and a flipped, blurred, slightly darker copy of it fills the space above and below, like a reflection. The audio is copied unchanged, and subtitle streams are dropped. It skips clips that already exist in `final/`, keeps going after a failure and lists failed clips at the end.

You can change these settings at the top of `mirror_bg_all.sh`: `KEEP_TOP` / `KEEP_BOTTOM` (lower `KEEP_BOTTOM` if any subtitle still shows), `BLUR` (0 = sharp mirror), `DARKEN`.

## Narration and final recap

Everything in one command, after `vertical/` is ready:

```bash
./run_all.sh
```

That runs two steps, which also work on their own:

1. `./make_narration.sh` reads `narration.txt` (one Burmese paragraph per line, 16 lines) and makes `narration/01.mp3` … `narration/16.mp3` with edge-tts and the voice `my-MM-ThihaNeural`, slowed down and deeper (`--rate=-15% --pitch=-8Hz`). ffmpeg then adds bass, a light echo and loudness normalization (`bass=g=4:f=110,aecho=0.8:0.7:40:0.15,loudnorm`). Change these with `RATE`, `PITCH` and `FX` at the top of the script. It skips MP3s that already exist and retries a line up to 3 times if the network drops. It needs an internet connection. `./make_narration.sh 3` makes only line 3. To change a paragraph, edit its line in `narration.txt`, delete its MP3 and run again.
2. `./make_recap.sh` takes the clips in `vertical/`, or in `clips/` if `vertical/` is empty, sorted by name. Clip 1 gets `01.mp3`, clip 2 gets `02.mp3`, and so on. Each clip is trimmed to its narration length + 0.5 s, the narration plays at full volume over the clip's own audio at 15 %, and the result is encoded with libx264 crf 20 + AAC into `recap_parts/NN.mp4`. All parts are then joined in order into `recap_final.mp4`.
   - If a narration is longer than its clip, it prints a WARNING, which is repeated at the end, and holds the clip's last frame so the voice is not cut off.
   - A part is rebuilt only if it is missing or older than its clip or MP3. If any narration is missing or a part fails, nothing is joined and it tells you which ones.
   - Settings at the top of `make_recap.sh`: `TAIL` (0.5 s), `BG_VOL` (0.15), `CRF`.

edge-tts is installed in `.venv` (`.venv/bin/pip install edge-tts` if it is ever missing). The earlier version of `make_recap.sh` is saved as `make_recap.sh.bak`.
