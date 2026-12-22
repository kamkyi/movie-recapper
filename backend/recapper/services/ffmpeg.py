"""ffprobe / ffmpeg helpers: media info, live progress, encoder detection."""
import json
import shutil
import subprocess
from collections.abc import Callable, Iterable
from functools import lru_cache
from pathlib import Path

Progress = Callable[[float, str], None]

BASE = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]


class FFmpegError(RuntimeError):
    pass


def available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


# ---------------------------------------------------------------- mislabeled audio
# Some MP4s (often re-muxed downloads) carry Dolby AC-3 audio tagged as AAC. ffmpeg then decodes
# noise ("Number of bands exceeds limit", "38 channels") and the AAC encoder refuses it. The fix is
# to tell ffmpeg which decoder to use for that track; files that are labelled correctly are untouched.
_MEDIA_EXT = {".mp4", ".m4v", ".mov", ".mkv", ".ts", ".avi", ".webm", ".m4a"}


def _ac3_kind(packet: bytes) -> str | None:
    """'ac3' / 'eac3' if the packet starts with a Dolby sync word, else None."""
    if len(packet) < 6 or packet[:2] != b"\x0b\x77":
        return None
    return "eac3" if (packet[5] >> 3) > 10 else "ac3"     # bsid: <= 10 AC-3, 16 E-AC-3


@lru_cache(maxsize=256)
def _decoder_fixes(path: str, mtime_ns: int, size: int) -> tuple[str, ...]:
    out = subprocess.run(["ffprobe", "-v", "quiet", "-select_streams", "a", "-show_entries",
                          "stream=index,codec_name", "-of", "csv=p=0", path], capture_output=True, text=True)
    fixes: list[str] = []
    for line in out.stdout.split():
        idx, _, codec = line.partition(",")
        if codec != "aac" or not idx.isdigit():
            continue
        pkt = subprocess.run(["ffmpeg", "-nostdin", "-v", "quiet", "-i", path, "-map", f"0:{idx}", "-c", "copy",
                              "-frames:a", "1", "-f", "data", "-"], capture_output=True).stdout
        kind = _ac3_kind(pkt)
        if kind:
            fixes += [f"-c:{idx}", kind]
    return tuple(fixes)


def decoder_fixes(path: Path | str) -> list[str]:
    """Input options that make ffmpeg decode mislabeled audio tracks correctly ([] for normal files)."""
    p = Path(path)
    if p.suffix.lower() not in _MEDIA_EXT:
        return []
    try:
        st = p.stat()
    except OSError:
        return []
    return list(_decoder_fixes(str(p), st.st_mtime_ns, st.st_size))


def with_fixes(args: Iterable[str]) -> list[str]:
    """Put decoder_fixes() in front of every '-i <file>' that needs them."""
    args = list(args)
    out: list[str] = []
    for i, a in enumerate(args):
        if a == "-i" and i + 1 < len(args):
            out += decoder_fixes(args[i + 1])
        out.append(a)
    return out


def probe(path: Path | str) -> dict:
    """A compact summary of a media file (duration, video and audio streams)."""
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise FFmpegError(f"ffprobe failed on {path}: {out.stderr.strip()[-300:]}")
    data = json.loads(out.stdout or "{}")
    fmt = data.get("format", {})
    info: dict = {
        "duration": float(fmt.get("duration") or 0),
        "size": int(fmt.get("size") or 0),
        "format": fmt.get("format_name"),
        "video": None,
        "audio": [],
        "subtitles": [],
    }
    fixed = dict(zip(*[iter(decoder_fixes(path))] * 2))     # {"-c:1": "ac3"}
    for st in data.get("streams", []):
        if fixed.get(f"-c:{st.get('index')}"):
            st = {**st, "codec_name": fixed[f"-c:{st.get('index')}"], "channel_layout": None}
        tags = st.get("tags") or {}
        kind = st.get("codec_type")
        if kind == "video" and info["video"] is None and not st.get("disposition", {}).get("attached_pic"):
            num, _, den = (st.get("avg_frame_rate") or "0/1").partition("/")
            fps = float(num) / float(den) if den and float(den) else 0.0
            info["video"] = {"codec": st.get("codec_name"), "width": st.get("width"),
                             "height": st.get("height"), "fps": round(fps, 3)}
        elif kind == "audio":
            info["audio"].append({"index": st.get("index"), "codec": st.get("codec_name"),
                                  "channels": st.get("channels"),
                                  "sample_rate": int(st.get("sample_rate") or 0),
                                  "layout": st.get("channel_layout"),
                                  "language": tags.get("language"), "title": tags.get("title")})
        elif kind == "subtitle":
            info["subtitles"].append({"index": st.get("index"), "codec": st.get("codec_name"),
                                      "language": tags.get("language")})
    return info


def duration(path: Path | str) -> float:
    return probe(path)["duration"]


def parse_progress_line(line: str, state: dict) -> float | None:
    """Feed one line of `ffmpeg -progress pipe:1` output; returns seconds done when known."""
    key, _, value = line.strip().partition("=")
    if key in ("out_time_us", "out_time_ms"):  # both are microseconds in ffmpeg
        try:
            state["t"] = int(value) / 1_000_000
            return state["t"]
        except ValueError:
            return None
    if key == "progress" and value == "end":
        state["end"] = True
    return None


def _track(proc: subprocess.Popen) -> subprocess.Popen:
    from recapper.pipeline.base import track
    return track(proc)


def _raise_if_cancelled() -> None:
    from recapper.pipeline.base import StepCancelled, cancelled
    if cancelled():
        raise StepCancelled()


def run(args: Iterable[str], *, total: float = 0.0, on_progress: Progress | None = None,
        label: str = "ffmpeg") -> None:
    """Run ffmpeg (args without the leading 'ffmpeg') and report 0..1 progress from -progress."""
    cmd = [*BASE, "-progress", "pipe:1", "-nostats", *with_fixes(args)]
    proc = _track(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    state: dict = {}
    assert proc.stdout is not None
    for line in proc.stdout:
        t = parse_progress_line(line, state)
        if t is not None and on_progress and total > 0:
            on_progress(min(t / total, 1.0), f"{label} {_hms(t)} / {_hms(total)}")
    err = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        _raise_if_cancelled()
        raise FFmpegError(f"{label} failed: {err.strip()[-500:]}")
    if on_progress:
        on_progress(1.0, f"{label} done")


def run_quiet(args: Iterable[str]) -> None:
    from recapper.pipeline.base import run_tracked
    out = run_tracked([*BASE, *with_fixes(args)])
    if out.returncode != 0:
        raise FFmpegError(out.stderr.strip()[-500:])


def thumbnail(src: Path, dst: Path, at: float) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    run_quiet(["-ss", f"{at:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=480:-2", str(dst)])


def silences(path: Path, noise_db: int = -35, min_len: float = 0.4) -> list[tuple[float, float]]:
    """(start, end) of quiet stretches, from ffmpeg's silencedetect."""
    out = subprocess.run(
        ["ffmpeg", "-nostdin", "-hide_banner", *decoder_fixes(path), "-i", str(path), "-af",
         f"silencedetect=noise={noise_db}dB:d={min_len}", "-f", "null", "-"],
        capture_output=True, text=True,
    )
    found, start = [], None
    for line in out.stderr.splitlines():
        if "silence_start:" in line:
            start = float(line.split("silence_start:")[1].split()[0])
        elif "silence_end:" in line and start is not None:
            found.append((start, float(line.split("silence_end:")[1].split()[0])))
            start = None
    return found


# Hardware encoders, in order of preference, and how to recognise them.
ENCODERS = [
    ("h264_nvenc", "NVIDIA NVENC"),
    ("h264_videotoolbox", "Apple VideoToolbox"),
    ("libx264", "CPU x264"),
]


@lru_cache
def working_encoders() -> list[dict]:
    """Encoders that actually work on this machine (each is tried on a tiny test clip)."""
    if not available():
        return []
    listed = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    result = []
    for name, label in ENCODERS:
        if f" {name} " not in listed:
            continue
        test = subprocess.run(
            [*BASE, "-f", "lavfi", "-i", "color=black:s=256x256:d=0.2", "-c:v", name, "-f", "null", "-"],
            capture_output=True, text=True, timeout=30,
        )
        result.append({"name": name, "label": label, "works": test.returncode == 0})
    return result


def best_encoder() -> str:
    for enc in working_encoders():
        if enc["works"]:
            return enc["name"]
    return "libx264"


def _hms(t: float) -> str:
    t = int(t)
    return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


# ---------------------------------------------------------------- caption burning (libass)

_LIBASS_CANDIDATES = [
    "/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg",   # macOS: plain Homebrew ffmpeg has no libass
    "/usr/local/opt/ffmpeg-full/bin/ffmpeg",
    "ffmpeg",
]


@lru_cache
def libass_ffmpeg() -> str | None:
    """An ffmpeg binary that has the 'subtitles' filter, for burning in captions."""
    for cand in _LIBASS_CANDIDATES:
        exe = shutil.which(cand) if "/" not in cand else (cand if Path(cand).is_file() else None)
        if not exe:
            continue
        out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        if " subtitles " in out:
            return exe
    return None


def run_with(exe: str, args: Iterable[str], *, total: float = 0.0, on_progress: Progress | None = None,
             label: str = "ffmpeg") -> None:
    """Like run(), with a specific ffmpeg binary."""
    cmd = [exe, *BASE[1:], "-progress", "pipe:1", "-nostats", *with_fixes(args)]
    proc = _track(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    state: dict = {}
    assert proc.stdout is not None
    for line in proc.stdout:
        t = parse_progress_line(line, state)
        if t is not None and on_progress and total > 0:
            on_progress(min(t / total, 1.0), f"{label} {_hms(t)} / {_hms(total)}")
    err = proc.stderr.read() if proc.stderr else ""
    if proc.wait() != 0:
        _raise_if_cancelled()
        raise FFmpegError(f"{label} failed: {err.strip()[-500:]}")


# ---------------------------------------------------------------- encoder settings

def pick_encoder(choice: str = "auto") -> str:
    """auto = hardware encoder if it works here, else x264. 'x264' forces the CPU encoder."""
    if choice in ("x264", "libx264", "cpu"):
        return "libx264"
    if choice == "auto":
        return best_encoder()
    names = {e["name"] for e in working_encoders() if e["works"]}
    return choice if choice in names else "libx264"


def video_codec_args(encoder: str, quality: int = 75, preview: bool = False) -> list[str]:
    """Codec flags for a 0-100 quality slider (75 = x264 crf 20, the old scripts' setting)."""
    q = max(0, min(100, int(quality)))
    if encoder == "h264_videotoolbox":
        return ["-c:v", encoder, "-q:v", str(max(1, q - (25 if preview else 10))), "-allow_sw", "1"]
    if encoder == "h264_nvenc":
        cq = round(35 - q * 0.2)
        return ["-c:v", encoder, "-preset", "p1" if preview else "p5", "-rc", "vbr", "-cq", str(cq), "-b:v", "0"]
    crf = round(35 - q * 0.2) + (6 if preview else 0)
    return ["-c:v", "libx264", "-preset", "ultrafast" if preview else "medium", "-crf", str(crf)]


def capped(codec: list[str], w: int, h: int, mbps_1080: float = 12.0) -> list[str]:
    """The same codec settings with a bitrate limit (given for 1080p). Film grain is noise: at constant
    quality it makes files many times bigger."""
    rate = max(1500, round(mbps_1080 * 1000 * w * h / (1920 * 1080)))
    if "h264_videotoolbox" in codec:        # its quality mode knows no limit: use an average bitrate
        i = codec.index("-q:v")
        return [*codec[:i], "-b:v", f"{rate}k", *codec[i + 2:]]
    return [*codec, "-maxrate", f"{rate}k", "-bufsize", f"{rate * 2}k"]


def detect_bars(path: Path | str, duration: float | None = None) -> tuple[int, int, int, int] | None:
    """Black letterbox/pillarbox bars: (w, h, x, y) of the real picture, or None if there are none.
    Samples a few seconds spread over the clip with ffmpeg's cropdetect."""
    info = probe(path)
    v = info["video"] or {}
    W, H = v.get("width"), v.get("height")
    dur = duration or info["duration"]
    if not W or not H or dur <= 0:
        return None
    from collections import Counter
    votes: Counter = Counter()
    for k in range(5):
        t = dur * (k + 0.5) / 5
        out = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-ss", f"{t:.2f}", "-i", str(path), "-t", "1",
                              "-vf", "cropdetect=limit=24:round=2:reset=0", "-f", "null", "-"],
                             capture_output=True, text=True)
        found = [line.split("crop=")[-1].strip() for line in out.stderr.splitlines() if "crop=" in line]
        if found:
            votes[found[-1]] += 1
    if not votes:
        return None
    w, h, x, y = (int(n) for n in votes.most_common(1)[0][0].split(":"))
    if w <= 0 or h <= 0 or (w >= W - 4 and h >= H - 4) or w < W * 0.5 or h < H * 0.4:
        return None
    return w, h, x, y
