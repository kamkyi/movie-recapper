"""What this machine has: OS, CPU, RAM, GPU, driver, encoders, and suggested settings."""
import os
import platform
import re
import shutil
import subprocess

from recapper.services import ffmpeg

# GTX 900 / 700-series Maxwell and older cards: NVIDIA's 580 driver branch is the last one
# that supports them; 590 and newer drop them.
LEGACY_GPU = re.compile(r"GTX\s*(9\d0|7\d0)|GeForce\s*9\d0M|Quadro\s*M\d", re.I)
LAST_LEGACY_DRIVER = 580


def _run(cmd: list[str], timeout: float = 10) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def parse_nvidia_smi(text: str) -> list[dict]:
    """Parse `nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits`."""
    gpus = []
    for line in text.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        name, mem, driver = parts[:3]
        try:
            vram_mb = int(float(mem))
        except ValueError:
            vram_mb = None
        gpus.append({"vendor": "nvidia", "name": name, "vram_mb": vram_mb, "driver": driver})
    return gpus


def driver_warning(gpu: dict) -> str | None:
    if gpu.get("vendor") != "nvidia" or not LEGACY_GPU.search(gpu.get("name", "")):
        return None
    try:
        major = int(str(gpu.get("driver", "0")).split(".")[0])
    except ValueError:
        return None
    if major > LAST_LEGACY_DRIVER:
        return (f"{gpu['name']} is a GTX 900-class card: driver {major} may not support it. "
                f"Stay on the {LAST_LEGACY_DRIVER} branch.")
    return None


def _cuda_version() -> str | None:
    m = re.search(r"CUDA Version:\s*([\d.]+)", _run(["nvidia-smi"]))
    return m.group(1) if m else None


def _ram_bytes() -> int:
    if platform.system() == "Darwin":
        out = _run(["sysctl", "-n", "hw.memsize"]).strip()
        return int(out) if out.isdigit() else 0
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError):
        return 0


def _cpu_name() -> str:
    if platform.system() == "Darwin":
        return _run(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or platform.processor()
    try:
        with open("/proc/cpuinfo") as f:
            for line in f:
                if line.startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def _apple_gpu() -> list[dict]:
    out = _run(["system_profiler", "SPDisplaysDataType"], timeout=15)
    name = re.search(r"Chipset Model:\s*(.+)", out)
    cores = re.search(r"Total Number of Cores:\s*(\d+)", out)
    metal = re.search(r"Metal(?: Support| Family)?:\s*(.+)", out)
    if not name:
        return []
    return [{"vendor": "apple", "name": name.group(1).strip(),
             "cores": int(cores.group(1)) if cores else None,
             "metal": metal.group(1).strip() if metal else None,
             "vram_mb": None, "driver": None}]


def _ubuntu_recommended_driver() -> str | None:
    if not shutil.which("ubuntu-drivers"):
        return None
    m = re.search(r"(nvidia-driver-\S+).*recommended", _run(["ubuntu-drivers", "devices"], timeout=30))
    return m.group(1) if m else None


def info() -> dict:
    system = platform.system()
    gpus: list[dict] = []
    if shutil.which("nvidia-smi"):
        gpus = parse_nvidia_smi(_run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                                      "--format=csv,noheader,nounits"]))
    if system == "Darwin" and platform.machine() == "arm64":
        gpus += _apple_gpu()

    warnings = [w for g in gpus if (w := driver_warning(g))]
    recommended = _ubuntu_recommended_driver() if system == "Linux" else None
    if recommended:
        m = re.search(r"nvidia-driver-(\d+)", recommended)
        if m and any(LEGACY_GPU.search(g["name"]) for g in gpus) and int(m.group(1)) > LAST_LEGACY_DRIVER:
            warnings.append(f"Ubuntu recommends {recommended}, which is too new for this card. "
                            f"Install nvidia-driver-{LAST_LEGACY_DRIVER} instead.")

    ram = _ram_bytes()
    encoders = ffmpeg.working_encoders()
    return {
        "os": {"system": system, "release": platform.release(),
               "pretty": _pretty_os(system), "machine": platform.machine()},
        "cpu": {"name": _cpu_name(), "cores": os.cpu_count()},
        "ram_gb": round(ram / 1024**3, 1) if ram else None,
        "gpus": gpus,
        "cuda": _cuda_version() if any(g["vendor"] == "nvidia" for g in gpus) else None,
        "ubuntu_recommended_driver": recommended,
        "encoders": encoders,
        "best_encoder": ffmpeg.best_encoder(),
        "face_detection": _face_status(),
        "ffmpeg": shutil.which("ffmpeg"),
        "warnings": warnings,
        "suggestions": suggestions(system, platform.machine(), gpus, ram),
        "driver_help": _driver_help(system, gpus),
    }


def _face_status() -> dict:
    """Where MediaPipe face tracking runs (GPU or CPU) and the measured speed of each."""
    try:
        from recapper.services import face_device
        return face_device.status()
    except Exception as e:          # mediapipe missing or broken: report, never break the page
        return {"error": str(e)[:200]}


def suggestions(system: str, machine: str, gpus: list[dict], ram: int) -> list[str]:
    tips = []
    ram_gb = ram / 1024**3 if ram else 0
    nvidia = [g for g in gpus if g["vendor"] == "nvidia"]
    if system == "Darwin" and machine == "arm64":
        tips.append("Transcription: whisper.cpp with Metal (Apple GPU) and the large-v3-turbo model.")
        tips.append("Encoding: VideoToolbox for previews; x264 for final quality.")
        if ram_gb and ram_gb <= 8:
            tips.append("8 GB RAM: use a cloud LLM; local models above 3B won't fit.")
    elif nvidia:
        vram = max((g.get("vram_mb") or 0) for g in nvidia)
        if all(LEGACY_GPU.search(g["name"]) for g in nvidia):
            tips.append("Transcription: faster-whisper medium on the CPU (int8). This GPU (GTX 900 / Maxwell) is "
                        "too old for faster-whisper's GPU code; it is still used for video encoding (NVENC).")
        elif vram and vram < 3000:
            tips.append(f"{vram} MB VRAM: faster-whisper medium int8 at most; large-v3 won't fit. "
                        "Use a cloud API for large-v3.")
        else:
            tips.append("Transcription: faster-whisper large-v3 on the GPU.")
        tips.append("Encoding: NVENC H.264.")
    else:
        tips.append("No GPU found: transcription runs on the CPU; consider a cloud API for long films.")
    return tips


def _driver_help(system: str, gpus: list[dict]) -> dict | None:
    if system != "Linux" or not any(g["vendor"] == "nvidia" for g in gpus):
        return None
    legacy = any(LEGACY_GPU.search(g["name"]) for g in gpus)
    return {
        "command": (f"sudo apt install nvidia-driver-{LAST_LEGACY_DRIVER}" if legacy
                    else "sudo ubuntu-drivers install"),
        "link": "https://docs.nvidia.com/datacenter/tesla/driver-installation-guide/",
        "note": "Run this yourself in a terminal, then reboot. The app never installs drivers.",
    }


def _pretty_os(system: str) -> str:
    if system == "Darwin":
        return f"macOS {platform.mac_ver()[0]}"
    if system == "Linux":
        try:
            with open("/etc/os-release") as f:
                for line in f:
                    if line.startswith("PRETTY_NAME="):
                        return line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return f"{system} {platform.release()}"
