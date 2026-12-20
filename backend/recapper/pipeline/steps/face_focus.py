"""9:16 crop that follows the main face (port of legacy/scripts/face_focus.py + face_focus_all.sh).

Pass 1: MediaPipe face detection on every frame; frames with no face keep the last
position; the path is smoothed forward and backward (no lag) and snaps at scene cuts.
Pass 2: a full-height 9:16 window, scaled to 1080x1920, piped into libx264 crf 20;
the original audio is copied back in.
"""
import os
import subprocess
from pathlib import Path

import numpy as np

from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register, track
from recapper.pipeline.steps._util import list_videos, up_to_date
from recapper.services import models

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

OUT_W, OUT_H = 1080, 1920
DEFAULTS = {"crf": 20, "min_confidence": 0.5, "smooth_seconds": 0.6, "cut_threshold": 40.0}


class _QuietStderr:
    """Hide the INFO lines MediaPipe prints straight to fd 2 while the detector starts and stops."""

    def __enter__(self):
        self.saved = os.dup(2)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 2)
        os.close(devnull)

    def __exit__(self, *exc):
        os.dup2(self.saved, 2)
        os.close(self.saved)


def detect_track(path: Path, opts: dict, report) -> tuple[list, list, float, int, int]:
    import cv2
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision

    model = models.face_model()
    if model is None:
        raise FileNotFoundError(f"Face model not found in {models.models_dir() / 'face'}")
    det_opts = vision.FaceDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(model)),
        running_mode=vision.RunningMode.VIDEO,
        min_detection_confidence=opts["min_confidence"],
    )
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    xs, cuts, prev = [], [], None
    w = h = 0
    with _QuietStderr():
        det = vision.FaceDetector.create_from_options(det_opts)
    try:
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            small = cv2.cvtColor(cv2.resize(frame, (64, 36)), cv2.COLOR_BGR2GRAY).astype(np.int16)
            if prev is not None and np.abs(small - prev).mean() > opts["cut_threshold"]:
                cuts.append(i)
            prev = small
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), int(i * 1000 / fps))
            if res.detections:
                b = max(res.detections, key=lambda d: d.bounding_box.width * d.bounding_box.height).bounding_box
                xs.append(min(max(b.origin_x + b.width / 2, 0), w))
            else:
                xs.append(None)
            i += 1
            if total and i % 25 == 0:
                report(i / total, "detecting faces")
    finally:
        with _QuietStderr():
            det.close()
        cap.release()
    return xs, cuts, fps, w, h


def smooth_track(xs: list, cuts: list, fps: float, w: int, smooth_seconds: float) -> np.ndarray:
    """Fill gaps by holding the last face, then smooth each shot on its own."""
    n = len(xs)
    out = np.empty(n)
    bounds = [0] + cuts + [n]
    alpha = 1.0 - np.exp(-1.0 / (smooth_seconds * fps))
    last = w / 2
    for s, e in zip(bounds[:-1], bounds[1:]):
        seg = xs[s:e]
        found = [x for x in seg if x is not None]
        hold = found[0] if found else last
        filled = []
        for x in seg:
            if x is not None:
                hold = x
            filled.append(hold)
        last = hold
        a = np.array(filled, dtype=float)
        for rng in (range(1, len(a)), range(len(a) - 2, -1, -1)):   # forward, then backward
            step = 1 if rng.step == 1 else -1
            for k in rng:
                a[k] = a[k - step] + alpha * (a[k] - a[k - step])
        out[s:e] = a
    return out


def render(path: Path, centers: np.ndarray, fps: float, w: int, h: int, tmp_video: Path, crf: int, report) -> None:
    import cv2

    crop_w = h * 9 / 16
    if crop_w > w:
        raise RuntimeError(f"{path.name}: frame {w}x{h} is narrower than 9:16; nothing to crop")
    scale = OUT_H / h
    enc = track(subprocess.Popen(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", f"{fps}", "-i", "-",
         "-an", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", str(tmp_video)],
        stdin=subprocess.PIPE,
    ))
    cap = cv2.VideoCapture(str(path))
    n, i = len(centers), 0
    try:
        while i < n:
            ok, frame = cap.read()
            if not ok:
                break
            x0 = min(max(centers[i] - crop_w / 2, 0), w - crop_w)
            m = np.float32([[scale, 0, -x0 * scale], [0, scale, 0]])   # sub-pixel crop + scale in one step
            out = cv2.warpAffine(frame, m, (OUT_W, OUT_H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            enc.stdin.write(out.tobytes())
            i += 1
            if i % 25 == 0:
                report(i / n, "rendering")
    finally:
        cap.release()
        enc.stdin.close()
        rc = enc.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg encode failed (exit {rc})")


def focus_clip(src: Path, dst: Path, opts: dict, report) -> str:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_video = dst.with_name(f".{dst.stem}.noaudio.mp4")
    partial = dst.with_name(f".{dst.stem}.partial{dst.suffix}")
    try:
        xs, cuts, fps, w, h = detect_track(src, opts, lambda p, m: report(p * 0.5, m))
        if not xs:
            raise RuntimeError("no video frames decoded")
        hits = sum(x is not None for x in xs)
        centers = smooth_track(xs, cuts, fps, w, opts["smooth_seconds"])
        render(src, centers, fps, w, h, tmp_video, opts["crf"], lambda p, m: report(0.5 + p * 0.5, m))
        subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(tmp_video), "-i", str(src), "-map", "0:v:0", "-map", "1:a?",
                        "-c", "copy", "-shortest", "-movflags", "+faststart", str(partial)], check=True)
        partial.replace(dst)
        return f"face in {hits * 100 // len(xs)}% of frames, {len(cuts)} cuts"
    finally:
        tmp_video.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)


@register
class FaceFocus(Step):
    name = "face_focus"
    title = "Vertical crop (face tracking)"

    def run(self, ctx: StepContext, report: Report) -> None:
        clips = list_videos(ctx.dir / "clips")
        if not clips:
            raise StepSkipped("No clips in clips/")
        opts = {k: ctx.option(k, v) for k, v in DEFAULTS.items()}
        for i, src in enumerate(clips):
            dst = ctx.dir / "vertical" / f"{src.stem}.mp4"
            if up_to_date(dst, src) and not ctx.option("force", False):
                continue
            n = len(clips)
            note = focus_clip(src, dst, opts,
                              lambda p, m, i=i, n=n, name=src.name: report((i + p) / n, f"{i + 1}/{n} {name}: {m}"))
            report((i + 1) / n, f"{i + 1}/{n} {src.name}: {note}")
        report(1.0, f"{len(clips)} vertical clips")
