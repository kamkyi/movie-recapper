#!/usr/bin/env python3
"""Turn one 16:9 clip into a 9:16 (1080x1920) clip whose crop follows the main face.

usage: face_focus.py INPUT OUTPUT

Pass 1 runs MediaPipe face detection on every frame and records where the
biggest face is. Frames with no face keep the last known position. The path is
then smoothed (zero-phase, so the crop doesn't lag behind the face), and it
snaps at hard scene cuts instead of panning across them.
Pass 2 crops a full-height 9:16 window, scales it to 1080x1920 and encodes it
with libx264 (crf 20) into a temporary no-audio file. ffmpeg then copies the
original audio back in, and the temp file is deleted.
"""
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("GLOG_minloglevel", "2")       # quiet MediaPipe's C++ logs
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import cv2  # noqa: E402
import mediapipe as mp  # noqa: E402
import numpy as np  # noqa: E402
from mediapipe.tasks.python import BaseOptions, vision  # noqa: E402

HERE = Path(__file__).resolve().parent
MODEL = HERE.parent.parent / "models" / "face" / "blaze_face_full_range.tflite"  # moved, see docs/MOVED.md

OUT_W, OUT_H = 1080, 1920
CRF = "20"
MIN_CONFIDENCE = 0.5
SMOOTH_SECONDS = 0.6   # higher = calmer, slower camera
CUT_THRESHOLD = 40.0   # mean pixel difference (0-255) between frames that counts as a scene cut


def progress(label, i, total):
    if total > 0 and (i % 25 == 0 or i == total):
        print(f"\r    {label} {min(100, i * 100 // total):3d}%", end="", file=sys.stderr, flush=True)


class _quiet_stderr:
    """Hide the INFO lines MediaPipe/LiteRT print straight to fd 2 while the detector starts."""
    def __enter__(self):
        sys.stderr.flush()
        self.saved = os.dup(2)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 2)
        os.close(devnull)

    def __exit__(self, *exc):
        os.dup2(self.saved, 2)
        os.close(self.saved)


def detect_track(path):
    """Pass 1: one face-centre x per frame (None = no face) and the frames where scene cuts happen."""
    if not MODEL.is_file():
        sys.exit(f"Face model not found: {MODEL} (see README.md)")
    opts = vision.FaceDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        min_detection_confidence=MIN_CONFIDENCE,
    )
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        sys.exit(f"Cannot open {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    xs, cuts, prev = [], [], None
    with _quiet_stderr():
        det = vision.FaceDetector.create_from_options(opts)
    try:
        i = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            h, w = frame.shape[:2]
            small = cv2.cvtColor(cv2.resize(frame, (64, 36)), cv2.COLOR_BGR2GRAY).astype(np.int16)
            if prev is not None and np.abs(small - prev).mean() > CUT_THRESHOLD:
                cuts.append(i)
            prev = small

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = det.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb),
                                       int(i * 1000 / fps))
            if res.detections:
                b = max(res.detections, key=lambda d: d.bounding_box.width * d.bounding_box.height).bounding_box
                xs.append(min(max(b.origin_x + b.width / 2, 0), w))
            else:
                xs.append(None)
            i += 1
            progress("detecting", i, total)
    finally:
        with _quiet_stderr():
            det.close()
    cap.release()
    print(file=sys.stderr)
    return xs, cuts, fps, w, h


def smooth_track(xs, cuts, fps, w):
    """Fill gaps by holding the last face, then smooth each shot on its own."""
    n = len(xs)
    out = np.empty(n)
    bounds = [0] + cuts + [n]
    alpha = 1.0 - np.exp(-1.0 / (SMOOTH_SECONDS * fps))
    last = w / 2
    for s, e in zip(bounds[:-1], bounds[1:]):
        seg = xs[s:e]
        found = [x for x in seg if x is not None]
        # Before the first face in a shot, use that shot's first face (or the last known position).
        hold = found[0] if found else last
        filled = []
        for x in seg:
            if x is not None:
                hold = x
            filled.append(hold)
        last = hold
        a = np.array(filled, dtype=float)
        # Forward-backward exponential smoothing: no jitter and no lag.
        for rng in (range(1, len(a)), range(len(a) - 2, -1, -1)):
            step = 1 if rng.step == 1 else -1
            for k in rng:
                a[k] = a[k - step] + alpha * (a[k] - a[k - step])
        out[s:e] = a
    return out


def render(path, centers, fps, w, h, tmp_video):
    """Pass 2: crop the 9:16 window, scale to 1080x1920 and pipe it into libx264."""
    crop_w = h * 9 / 16
    if crop_w > w:
        sys.exit(f"{path}: frame {w}x{h} is narrower than 9:16; nothing to crop")
    scale = OUT_H / h
    enc = subprocess.Popen(
        ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{OUT_W}x{OUT_H}", "-r", f"{fps}", "-i", "-",
         "-an", "-c:v", "libx264", "-preset", "medium", "-crf", CRF, "-pix_fmt", "yuv420p",
         str(tmp_video)],
        stdin=subprocess.PIPE,
    )
    cap = cv2.VideoCapture(str(path))
    n = len(centers)
    i = 0
    try:
        while i < n:
            ok, frame = cap.read()
            if not ok:
                break
            x0 = min(max(centers[i] - crop_w / 2, 0), w - crop_w)
            # Sub-pixel crop and scale in one step, so slow pans stay smooth.
            m = np.float32([[scale, 0, -x0 * scale], [0, scale, 0]])
            out = cv2.warpAffine(frame, m, (OUT_W, OUT_H), flags=cv2.INTER_CUBIC,
                                 borderMode=cv2.BORDER_REPLICATE)
            enc.stdin.write(out.tobytes())
            i += 1
            progress("rendering", i, n)
    finally:
        cap.release()
        enc.stdin.close()
        rc = enc.wait()
        print(file=sys.stderr)
    if rc != 0:
        raise RuntimeError(f"ffmpeg encode failed (exit {rc})")


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__.split("\n\n")[1])
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp_video = dst.with_name(f".{dst.stem}.noaudio.mp4")
    partial = dst.with_name(f".{dst.stem}.partial{dst.suffix}")
    try:
        xs, cuts, fps, w, h = detect_track(src)
        if not xs:
            raise RuntimeError("no video frames decoded")
        hits = sum(x is not None for x in xs)
        print(f"    face found in {hits}/{len(xs)} frames ({hits * 100 // len(xs)}%), "
              f"{len(cuts)} scene cuts", file=sys.stderr)
        centers = smooth_track(xs, cuts, fps, w)
        render(src, centers, fps, w, h, tmp_video)
        # Put the original audio back (copied, not re-encoded). Write to a hidden
        # partial file first, so an interrupted run never leaves a "finished" output.
        subprocess.run(
            ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
             "-i", str(tmp_video), "-i", str(src),
             "-map", "0:v:0", "-map", "1:a?", "-c", "copy", "-shortest",
             "-movflags", "+faststart", str(partial)],
            check=True,
        )
        partial.replace(dst)
    finally:
        tmp_video.unlink(missing_ok=True)
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
