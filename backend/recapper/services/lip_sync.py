"""Render a speaking portrait from a photo and a speech track."""

import base64
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import subprocess
import time
from urllib.parse import urlparse
import wave

import httpx

from recapper.core import secrets
from recapper.core.config import ROOT, get_settings
from recapper.pipeline import captions, cards, film, options, voice
from recapper.pipeline.base import Report
from recapper.pipeline.transcribe import engines, srt
from recapper.services import ffmpeg, gemini_tts

TOOLCHAIN = ROOT / "data" / "studio-toolchain"
MAX_SECONDS = 90
LANGUAGES = {"my": "Burmese", "en": "English", "es": "Spanish", "fr": "French", "hi": "Hindi",
             "id": "Indonesian", "th": "Thai", "vi": "Vietnamese", "zh": "Mandarin Chinese"}


@dataclass(frozen=True)
class RenderOptions:
    engine: str
    speech: str
    language: str
    dialogue: str
    ratio: str
    captions: bool
    look: str = "off"
    motion: str = "none"
    overlay: str = "none"
    cutaway: str = ""
    cutaway_at: int = 50


def local_engine() -> str | None:
    picked = get_settings().recap_lip_sync_executable
    if picked:
        return shutil.which(picked)
    if (TOOLCHAIN / "ready").is_file():
        return shutil.which(str(TOOLCHAIN / ".venv" / "bin" / "talkinghead"))
    return None


def run_command(args: list[str], *, timeout: float, cwd: Path, env: dict | None = None,
                text: str | None = None) -> None:
    try:
        cmd = subprocess.run(args, input=text, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{Path(args[0]).name} timed out") from exc
    if cmd.returncode:
        raise RuntimeError((cmd.stderr.strip() or cmd.stdout.strip())[-700:] or f"{Path(args[0]).name} failed")


def prepare_photo(root: Path) -> Path:
    import cv2

    photo = cv2.imread(str(root / "portrait.input"), cv2.IMREAD_COLOR)
    if photo is None:
        raise ValueError("Open a JPEG, PNG or WebP portrait that can be decoded.")
    height, width = photo.shape[:2]
    if min(height, width) < 128:
        raise ValueError("Choose a portrait at least 128 × 128 pixels.")
    if max(height, width) > 1536:
        scale = 1536 / max(height, width)
        photo = cv2.resize(photo, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
    path = root / "portrait.jpg"
    if not cv2.imwrite(str(path), photo):
        raise RuntimeError("Could not save the portrait for rendering.")
    return path


def speak_locally(root: Path, output: Path, dialogue: str, language: str) -> list[srt.Cue]:
    espeak = shutil.which("espeak-ng")
    if not espeak:
        raise RuntimeError("Install eSpeak NG or choose a recording to use local speech.")
    phrases = captions.chunk_text(dialogue, 76)
    marks = []
    temporary = root / "phrase.wav"
    if not phrases:
        raise ValueError("Enter some dialogue for the voice to read.")
    with wave.open(str(output), "wb") as wav:
        for phrase in phrases:
            run_command([espeak, "-b", "1", "-v", language, "-w", str(temporary), "--stdin"],
                        cwd=root, timeout=30, text=phrase)
            with wave.open(str(temporary), "rb") as individual:
                rate = individual.getframerate()
                if not marks:
                    wav.setparams(individual.getparams())
                count = individual.getnframes()
                start = marks[-1].end if marks else 0.0
                end = start + count / rate
                if end > MAX_SECONDS:
                    raise ValueError(f"Shorten the dialogue to {MAX_SECONDS} seconds or less.")
                wav.writeframes(individual.readframes(count))
                marks.append(srt.Cue(start, end, phrase))
    return marks


def normalize_audio(source: Path, output: Path, *, upload: bool = False) -> float:
    demuxers = ["-format_whitelist", "wav,mp3,mov,ogg,flac,matroska,webm,aac"] if upload else []
    ffmpeg.run_quiet(["-protocol_whitelist", "file,pipe", *demuxers, "-i", str(source), "-map", "0:a:0",
                      "-vn", "-t", str(MAX_SECONDS + 1), "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(output)])
    duration = ffmpeg.duration(output)
    if not 0.2 <= duration <= MAX_SECONDS:
        raise ValueError(f"Use a speech clip between 0.2 and {MAX_SECONDS} seconds.")
    return duration


def prepare_speech(root: Path, settings: RenderOptions, report: Report) -> tuple[Path, float, list[srt.Cue]]:
    audio = root / "speech.wav"
    raw = root / "speech-raw.wav"
    marks = []
    if settings.speech == "local":
        marks = speak_locally(root, raw, settings.dialogue, settings.language)
    elif settings.speech == "gemini":
        gemini_tts.speak(settings.dialogue, raw, "Aoede", f"Read naturally in {LANGUAGES[settings.language]}.")
    else:
        raw = root / "voice.input"
    duration = normalize_audio(raw, audio, upload=settings.speech == "recording")
    if settings.captions and not marks:
        if settings.dialogue:
            marks = [srt.Cue(**m) for m in voice.sentence_marks(settings.dialogue, duration, ffmpeg.silences(audio))]
        else:
            for name in engines.auto_order():
                if name == "openai":
                    continue
                try:
                    engine = engines.pick(name)
                except (RuntimeError, ValueError):
                    continue
                marks, _ = engine.transcribe(audio, settings.language, report)
                break
            if not marks:
                raise RuntimeError("Add the recording’s dialogue for captions, or install a local Whisper engine.")
    return audio, duration, marks


def render_local(photo: Path, audio: Path, output: Path) -> None:
    executable = local_engine()
    if not executable:
        raise RuntimeError("Set up the local engine with ./recap setup lip-sync.")
    hf_home = (os.environ.get("HF_HOME") if get_settings().recap_lip_sync_executable else None) or str(TOOLCHAIN / "hf")
    env = {**os.environ, "HF_HOME": hf_home,
           "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
           "IMAGEIO_FFMPEG_EXE": shutil.which("ffmpeg") or "ffmpeg"}
    run_command([executable, str(photo), str(audio), "-o", str(output)], cwd=output.parent, timeout=1200, env=env)


def _did_reply(response: httpx.Response) -> dict:
    if not response.is_success:
        raise RuntimeError(f"D-ID returned HTTP {response.status_code}. Check the key, credits and input media.")
    return response.json()


def render_cloud(photo: Path, audio: Path, output: Path) -> None:
    key = secrets.get("did_api_key")
    if not key:
        raise RuntimeError("Add a D-ID key in Settings to use cloud lip sync.")
    credential = key.removeprefix("Basic ")
    if ":" in credential:
        credential = base64.b64encode(credential.encode()).decode()
    with httpx.Client(base_url="https://api.d-id.com", headers={"Authorization": f"Basic {credential}"}, timeout=60) as client:
        with photo.open("rb") as source:
            image_url = _did_reply(client.post("/images", files={"image": ("portrait.jpg", source, "image/jpeg")}))["url"]
        with audio.open("rb") as source:
            audio_url = _did_reply(client.post("/audios", files={"audio": ("speech.wav", source, "audio/wav")}))["url"]
        job = _did_reply(client.post("/talks", json={"source_url": image_url,
                                                     "script": {"type": "audio", "audio_url": audio_url}}))
        for _ in range(100):
            job = _did_reply(client.get(f"/talks/{job['id']}"))
            if job["status"] == "done":
                break
            if job["status"] in {"error", "failed", "rejected"}:
                raise RuntimeError("D-ID could not animate the supplied portrait and speech.")
            time.sleep(3)
        else:
            raise RuntimeError("D-ID did not finish rendering in time.")
    url = urlparse(job["result_url"])
    if url.scheme != "https" or not (url.hostname or "").endswith((".d-id.com", ".amazonaws.com")):
        raise RuntimeError("D-ID returned an unexpected download address.")
    with httpx.stream("GET", url.geturl(), timeout=60) as response, output.open("wb") as video:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            video.write(chunk)
            if video.tell() > 100 * 1024 * 1024:
                raise RuntimeError("The cloud render exceeds the 100 MB download limit.")


def render(root: Path, settings: RenderOptions, report: Report) -> None:
    report(0.05, "Preparing portrait and speech")
    photo = prepare_photo(root)
    audio, duration, marks = prepare_speech(root, settings, lambda _, message: report(0.2, message))
    animated = root / "animated.mp4"
    report(0.3, "Animating the portrait locally" if settings.engine == "local" else "Rendering the portrait with D-ID")
    (render_local if settings.engine == "local" else render_cloud)(photo, audio, animated)

    report(0.8, "Compositing MP4")
    width, height = options.out_size(settings.ratio, 720)
    frame = (f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
             f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x101018,setsar=1,fps={film.FPS}")
    graph = f"[0:v]{frame}" + film.motion_filter(settings.motion, width, height, duration) + "[portrait]"
    inputs = ["-i", str(animated), "-i", str(audio)]
    look_input = 2
    look_args = film.look_args(settings.look)
    inputs += look_args
    graph += ";" + film.look_graph(settings.look, "[portrait]", "[styled]", look_input, width, height)
    current, next_input = "[styled]", look_input + bool(look_args)
    executable = "ffmpeg"
    font = captions.myanmar_font() if settings.language == "my" else "Arial"
    broll = root / "broll.input"
    cutaway = (root / "cutaway.ass") if settings.cutaway and not broll.is_file() else None
    if settings.captions or cutaway:
        executable = ffmpeg.libass_ffmpeg()
        if not executable:
            raise RuntimeError("Captions and text cutaways need FFmpeg with libass (ffmpeg-full on macOS).")
    gif = root / "overlay.gif"
    overlay = ("uploaded", gif) if gif.is_file() else film.overlay(settings.overlay)
    if overlay:
        name, path = overlay
        inputs += film.overlay_args(path)
        graph += ";" + film.overlay_graph(current, "[decorated]", next_input, path, film.STRENGTH.get(name, 0.7), width, height)
        current, next_input = "[decorated]", next_input + 1
    if broll.is_file() or cutaway:
        length = min(3.2, duration * 0.33)
        start = min(duration * settings.cutaway_at / 100, duration - length)
        if broll.is_file():
            inputs += ["-protocol_whitelist", "file,pipe", "-format_whitelist", "mov,matroska,webm,avi,mpegts", "-t",
                       f"{length:.3f}", "-i", str(broll)]
            visual = f"[{next_input}:v]"
        else:
            cards.write_card(cutaway, {"type": "text", "title": settings.cutaway}, "why", width, height, length, font)
            inputs += ["-f", "lavfi", "-i", cards.background("why", width, height, length)]
            visual = f"[{next_input}:v]ass=cutaway.ass,"
        graph += (f";{visual}{frame},setpts=PTS-STARTPTS+{start:.3f}/TB[cutaway];{current}[cutaway]"
                  f"overlay=eof_action=pass:repeatlast=0:enable='between(t,{start:.3f},{start + length:.3f})'[edited]")
        current = "[edited]"
    graph += f";{current}null"
    if settings.captions:
        events = captions.caption_events(settings.dialogue, [c.to_dict() for c in marks], duration)
        captions.write_ass(root / "captions.ass", events, 0, width, height, font)
        srt.write(root / "captions.srt", [srt.Cue(start, min(end, duration), text) for start, end, text in events if start < duration])
        graph += ",ass=captions.ass"
    graph += ",format=yuv420p[v]"
    partial = root / "render.partial.mp4"
    encoder = ffmpeg.pick_encoder("auto")
    run_command([executable, *ffmpeg.BASE[1:], *inputs, "-filter_complex_threads", "1", "-filter_complex", graph,
                 "-map", "[v]", "-map", "1:a:0", *ffmpeg.video_codec_args(encoder, 75), "-c:a", "aac",
                 "-movflags", "+faststart", "-t", f"{duration:.3f}", "-shortest", str(partial)], cwd=root, timeout=300)
    partial.replace(root / "render.mp4")
