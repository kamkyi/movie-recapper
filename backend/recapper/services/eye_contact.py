"""Conservative, post-recording eye-contact correction.

This intentionally never runs live and never edits the source file. It uses OpenCV's
local Haar detectors when available, changes only a small high-confidence pupil region,
and skips frames where the face/eyes are not confidently visible.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable

STRENGTH = {"off": 0.0, "low": 0.08, "medium": 0.14, "high": 0.20}


def correct_video(source: Path, destination: Path, strength: str, report: Callable[[float, str], None] | None = None) -> dict:
    amount = STRENGTH.get(strength.lower(), 0.0)
    if amount == 0:
        return {"applied": False, "reason": "disabled", "frames_corrected": 0}
    try:
        import cv2
        import numpy as np
    except Exception as exc:
        return {"applied": False, "reason": f"OpenCV unavailable: {exc}", "frames_corrected": 0}

    face_cascade = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"))
    eye_cascade = cv2.CascadeClassifier(str(Path(cv2.data.haarcascades) / "haarcascade_eye.xml"))
    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        return {"applied": False, "reason": "video could not be opened", "frames_corrected": 0}
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    destination.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(destination), cv2.VideoWriter_fourcc(*"avc1"), fps, (width, height))
    corrected = 0
    frame_no = 0
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=5, minSize=(80, 80))
            if len(faces):
                x, y, w, h = max(faces, key=lambda box: box[2] * box[3])
                # A turned-away or tiny face is deliberately left untouched.
                eyes = eye_cascade.detectMultiScale(gray[y:y + int(h * 0.62), x:x + w], scaleFactor=1.12, minNeighbors=6, minSize=(12, 8))
                eyes = sorted(eyes, key=lambda box: box[2] * box[3], reverse=True)[:2]
                if len(eyes) == 2 and abs(eyes[0][1] - eyes[1][1]) < h * 0.20:
                    for ex, ey, ew, eh in eyes:
                        ox, oy = x + ex, y + ey
                        crop = gray[oy:oy + eh, ox:ox + ew]
                        # Pupils are the darkest compact component; reject ambiguous eyes.
                        _, mask = cv2.threshold(crop, 62, 255, cv2.THRESH_BINARY_INV)
                        moments = cv2.moments(mask)
                        area = moments.get("m00", 0)
                        if area < max(8, ew * eh * 0.015) or area > ew * eh * 0.45:
                            continue
                        px = int(moments["m10"] / area)
                        target = ew / 2
                        delta = (target - px) * amount
                        if abs(delta) < 0.75 or abs(delta) > ew * 0.18:
                            continue
                        radius = max(2, int(min(ew, eh) * 0.16))
                        sx0, sy0 = max(0, px - radius), max(0, int(eh / 2) - radius)
                        sx1, sy1 = min(ew, px + radius), min(eh, int(eh / 2) + radius)
                        patch = frame[oy + sy0:oy + sy1, ox + sx0:ox + sx1].copy()
                        if patch.size == 0:
                            continue
                        mask_patch = np.full(patch.shape[:2], 255, dtype=np.uint8)
                        frame[oy + sy0:oy + sy1, ox + sx0:ox + sx1] = cv2.inpaint(frame[oy + sy0:oy + sy1, ox + sx0:ox + sx1], mask_patch, 3, cv2.INPAINT_TELEA)
                        nx = int(ox + sx0 + delta)
                        nx = max(0, min(width - patch.shape[1], nx))
                        frame[oy + sy0:oy + sy1, nx:nx + patch.shape[1]] = cv2.addWeighted(frame[oy + sy0:oy + sy1, nx:nx + patch.shape[1]], 0.35, patch, 0.65, 0)
                        corrected += 1
            writer.write(frame)
            frame_no += 1
            if report and frame_no % 20 == 0:
                report(frame_no / total if total else 0, f"eye contact {frame_no}/{total or '?'}")
    finally:
        cap.release()
        writer.release()
    return {"applied": corrected > 0, "reason": "face/eye confidence gated", "frames_corrected": corrected, "strength": strength}
