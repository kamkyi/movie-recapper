"""Where MediaPipe face detection runs: the GPU or the CPU, chosen by hardware.

Setting `face_device` (Settings page): auto | gpu | cpu.
  auto  Linux/Windows: start MediaPipe's GPU delegate (on laptops with Intel + NVIDIA graphics it is
        steered to the NVIDIA card), time it against the CPU (XNNPACK) once per run of the app on a
        full-HD frame, and keep the faster one. If the GPU delegate cannot start, the CPU is used.
        macOS: the CPU, as before (MediaPipe's Python GPU delegate is not available there).
  gpu   always try the GPU first (falls back to the CPU if it cannot start).
  cpu   always the CPU.
"""
import os
import platform
import shutil
import threading
import time
from pathlib import Path

CHOICES = ("auto", "gpu", "cpu")
_NVIDIA_ICD = "/usr/share/vulkan/icd.d/nvidia_icd.json"
_lock = threading.Lock()
_bench: dict | None = None          # result of the one-time timing, see benchmark()
last_used: str | None = None        # device the most recent detector actually runs on


class QuietStderr:
    """Hide the INFO lines MediaPipe / LiteRT print straight to fd 2 while a detector starts and stops."""

    def __enter__(self):
        self.saved = os.dup(2)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 2)
        os.close(devnull)

    def __exit__(self, *exc):
        os.dup2(self.saved, 2)
        os.close(self.saved)


def choice() -> str:
    from recapper.core import db
    c = db.get_setting("face_device", "auto") or "auto"
    return c if c in CHOICES else "auto"


def gpu_possible() -> bool:
    return platform.system() != "Darwin"


def prefer_nvidia() -> None:
    """On Linux laptops with Intel + NVIDIA (Optimus), MediaPipe's GPU delegate would pick the Intel chip.
    Point the Vulkan / OpenGL loaders at the NVIDIA driver instead. Values the user set are kept."""
    if platform.system() != "Linux" or not shutil.which("nvidia-smi"):
        return
    if os.path.isfile(_NVIDIA_ICD):
        os.environ.setdefault("VK_ICD_FILENAMES", _NVIDIA_ICD)
    os.environ.setdefault("__NV_PRIME_RENDER_OFFLOAD", "1")
    os.environ.setdefault("__GLX_VENDOR_LIBRARY_NAME", "nvidia")


def _create(model: Path, device: str, min_conf: float, video: bool):
    from mediapipe.tasks.python import BaseOptions, vision
    if device == "gpu":
        prefer_nvidia()
    delegate = BaseOptions.Delegate.GPU if device == "gpu" else BaseOptions.Delegate.CPU
    opts = vision.FaceDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(model), delegate=delegate),
        running_mode=vision.RunningMode.VIDEO if video else vision.RunningMode.IMAGE,
        min_detection_confidence=min_conf,
    )
    with QuietStderr():
        return vision.FaceDetector.create_from_options(opts)


def close(det) -> None:
    with QuietStderr():
        det.close()


def _time(model: Path, device: str, frame, runs: int = 30) -> float:
    """Detections per second on one frame (3 warm-up runs first)."""
    import mediapipe as mp
    det = _create(model, device, 0.5, video=False)
    try:
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=frame)
        for _ in range(3):
            det.detect(img)
        t = time.perf_counter()
        for _ in range(runs):
            det.detect(img)
        return runs / (time.perf_counter() - t)
    finally:
        close(det)


def benchmark(model: Path) -> dict:
    """Time CPU and GPU once (cached for the life of the process)."""
    global _bench
    with _lock:
        if _bench is not None:
            return _bench
        import numpy as np
        # full-HD frame with some structure: what the detector really receives, upload cost included
        y, x = np.mgrid[0:1080, 0:1920]
        frame = np.ascontiguousarray(np.stack([(x // 8) % 256, (y // 8) % 256, (x + y) % 256], -1).astype(np.uint8))
        res: dict = {"cpu_fps": None, "gpu_fps": None, "gpu_error": None}
        res["cpu_fps"] = round(_time(model, "cpu", frame), 1)
        if gpu_possible():
            try:
                res["gpu_fps"] = round(_time(model, "gpu", frame), 1)
            except Exception as e:          # no GPU driver / EGL / Vulkan: stay on the CPU
                res["gpu_error"] = str(e).strip().splitlines()[0][:200] if str(e).strip() else type(e).__name__
        res["device"] = "gpu" if res["gpu_fps"] and res["gpu_fps"] > res["cpu_fps"] else "cpu"
        _bench = res
        return res


def resolve(model: Path) -> str:
    c = choice()
    if c == "cpu" or not gpu_possible() and c == "auto":
        return "cpu"
    if c == "gpu":
        return "gpu"
    return benchmark(model)["device"]


def make_detector(model: Path, min_conf: float):
    """A VIDEO-mode face detector on the chosen device; returns (detector, device)."""
    global last_used
    device = resolve(model)
    try:
        det = _create(model, device, min_conf, video=True)
    except Exception:
        if device != "gpu":
            raise
        device = "cpu"
        det = _create(model, device, min_conf, video=True)
    last_used = device
    return det, device


def status(run_benchmark: bool = True) -> dict:
    """For the System / Settings pages."""
    from recapper.services import models
    model = models.face_model()
    info: dict = {"choice": choice(), "gpu_possible": gpu_possible(), "model": bool(model),
                  "last_used": last_used, "cpu_fps": None, "gpu_fps": None, "gpu_error": None, "auto": None}
    if model and run_benchmark and gpu_possible():
        try:
            b = benchmark(model)
            info.update(cpu_fps=b["cpu_fps"], gpu_fps=b["gpu_fps"], gpu_error=b["gpu_error"], auto=b["device"])
        except Exception as e:
            info["gpu_error"] = str(e)[:200]
    elif not gpu_possible():
        info["auto"] = "cpu"
    return info
