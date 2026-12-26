"""Run Bandit v2 locally to isolate the speech in each recap clip."""

from pathlib import Path
import os
import sys
import tempfile
import wave

RATE = 48000
N_FFT = 2048
HOP = 512


def toolchain() -> Path:
    from recapper.core.config import ROOT

    return ROOT / "data" / "dialogue-toolchain"


def model_stamp() -> int:
    directory = toolchain()
    model = directory / "bandit_v2_speech.onnx"
    if not model.is_file() or not (directory / ".venv" / "bin" / "python").is_file():
        raise RuntimeError("Set up dialogue isolation with ./recap setup dialogue, or change Movie audio in Settings.")
    return model.stat().st_mtime_ns


def isolate(clip: Path, output: Path, stamp: int) -> Path:
    from recapper.pipeline.base import run_tracked
    from recapper.pipeline.story import load_json, save_json
    from recapper.services import ffmpeg

    signature = {"clip": clip.name, "mtime": clip.stat().st_mtime_ns, "model": stamp}
    manifest = output.with_suffix(".json")
    if output.is_file() and output.stat().st_size > 44 and load_json(manifest) == signature:
        return output
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        source = Path(scratch) / "mix.wav"
        speech = Path(scratch) / "speech.wav"
        ffmpeg.run_quiet(["-i", str(clip), "-map", "0:a:0", "-ar", str(RATE), "-ac", "1", "-c:a", "pcm_s16le", str(source)])
        directory = toolchain()
        run = run_tracked([str(directory / ".venv" / "bin" / "python"), str(Path(__file__).resolve()),
                           str(directory / "bandit_v2_speech.onnx"), str(source), str(speech)])
        if run.returncode or not speech.is_file():
            raise RuntimeError(f"Dialogue isolation failed: {run.stderr.strip()[-600:]}")
        speech.replace(output)
    save_json(manifest, signature)
    return output


def _predict(samples, predict):
    import numpy as np

    half = N_FFT // 2
    window = np.hanning(N_FFT + 1)[:-1].astype(np.float32)
    padded = np.pad(samples, (half, half), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, N_FFT)[::HOP]
    spec = np.fft.rfft(frames * window, norm="ortho")
    packed = np.stack((spec.real, spec.imag), axis=-1).astype(np.float32)
    masked = predict(packed[None])[0].transpose(1, 0, 2)
    frames = np.fft.irfft(masked[..., 0] + 1j * masked[..., 1], norm="ortho") * window
    result = np.zeros(len(padded), dtype=np.float32)
    gain = np.zeros_like(result)
    window_power = window ** 2
    for i, frame in enumerate(frames):
        region = slice(i * HOP, i * HOP + N_FFT)
        result[region] += frame
        gain[region] += window_power
    return result[half:half + len(samples)] / np.maximum(gain[half:half + len(samples)], 1e-8)


def separate(model: Path, source: Path, speech: Path) -> None:
    import numpy as np
    import onnxruntime as ort

    ort.disable_telemetry_events()
    settings = ort.SessionOptions()
    settings.intra_op_num_threads = min(os.cpu_count() or 1, 4)
    session = ort.InferenceSession(str(model), sess_options=settings, providers=["CPUExecutionProvider"])

    def predict(spec):
        return session.run(["speech"], {"spec": spec})[0]

    window, overlap = RATE * 8, RATE
    pending = None
    with wave.open(str(source), "rb") as inp, wave.open(str(speech), "wb") as out:
        out.setparams(inp.getparams())
        while data := inp.readframes(window):
            samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
            result = _predict(samples, predict)
            if pending is not None:
                size = min(len(pending), len(result))
                fade = np.linspace(0, 1, size, dtype=np.float32)
                result[:size] = pending[:size] * (1 - fade) + result[:size] * fade
            if inp.tell() < inp.getnframes():
                pending = result[-overlap:]
                result = result[:-overlap]
                inp.setpos(inp.tell() - overlap)
            out.writeframes((np.clip(result, -1, 32767 / 32768) * 32768).astype("<i2").tobytes())


if __name__ == "__main__":
    separate(*(Path(arg) for arg in sys.argv[1:]))
