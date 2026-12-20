"""Extract audio: a 16 kHz mono WAV for local Whisper, and small mono Opus chunks for cloud APIs."""
from pathlib import Path

from recapper.core import db
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.services import ffmpeg

OPUS_BITRATE = 24_000          # bits/s; about 10.8 MB per hour of audio
CHUNK_LIMIT = 24_000_000       # bytes; OpenAI accepts 25 MB per file


@register
class ExtractAudio(Step):
    name = "extract_audio"
    title = "Extract audio"

    def run(self, ctx: StepContext, report: Report) -> None:
        src = Path(ctx.project.source_path)
        if not src.is_file():
            raise FileNotFoundError(f"Source video not found: {src}")
        wav_existing = ctx.file("wav")
        if wav_existing and not ctx.option("force", False):
            if not ctx.project.meta.get("cloud_chunks"):
                self._cloud(ctx, wav_existing, report, 0.0)
                return
            raise StepSkipped(f"Already extracted: {wav_existing.name} (tick 'redo' to extract again)")

        info = ffmpeg.probe(src)
        if not info["audio"]:
            raise RuntimeError("This video has no audio track")
        track = int(ctx.option("audio_track", 0))
        total = info["duration"]

        wav = ctx.dir / "audio" / "audio.wav"
        partial = wav.with_name(".audio.partial.wav")
        try:
            ffmpeg.run(["-i", str(src), "-map", f"0:a:{track}", "-vn", "-ac", "1", "-ar", "16000",
                        "-c:a", "pcm_s16le", str(partial)],
                       total=total, on_progress=lambda p, m: report(p * 0.7, m), label="16 kHz WAV")
            partial.replace(wav)
        finally:
            partial.unlink(missing_ok=True)
        ctx.set_file("wav", wav)
        self._cloud(ctx, wav, report, 0.7)

    def _cloud(self, ctx: StepContext, wav: Path, report: Report, base: float) -> None:
        """Mono Opus copy, split at quiet points if it is over the cloud upload limit."""
        span = 1.0 - base
        total = ffmpeg.duration(wav)
        ogg = ctx.dir / "audio" / "cloud.ogg"
        partial = ogg.with_name(".cloud.partial.ogg")
        try:
            ffmpeg.run(["-i", str(wav), "-ac", "1", "-c:a", "libopus", "-b:a", str(OPUS_BITRATE),
                        "-application", "voip", str(partial)],
                       total=total, on_progress=lambda p, m: report(base + p * span * 0.8, m), label="Opus")
            partial.replace(ogg)
        finally:
            partial.unlink(missing_ok=True)

        if ogg.stat().st_size <= CHUNK_LIMIT:
            chunks = [{"path": str(ogg), "start": 0.0, "end": total}]
        else:
            report(base + span * 0.85, "Finding quiet points to split the cloud audio")
            max_len = CHUNK_LIMIT * 8 / OPUS_BITRATE * 0.9
            cuts = plan_cuts(total, max_len, ffmpeg.silences(wav))
            chunks = []
            for i, (a, b) in enumerate(zip([0.0, *cuts], [*cuts, total])):
                out = ctx.dir / "audio" / f"cloud_{i:03d}.ogg"
                ffmpeg.run_quiet(["-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(ogg), "-c", "copy", str(out)])
                chunks.append({"path": str(out), "start": a, "end": b})
        db.update_project(ctx.slug, meta={"cloud_chunks": chunks})
        report(1.0, f"WAV + {len(chunks)} cloud chunk(s)")


def plan_cuts(total: float, max_len: float, silences: list[tuple[float, float]]) -> list[float]:
    """Cut points so no piece is longer than max_len, preferring the middle of a silence."""
    cuts, last = [], 0.0
    mids = [(a + b) / 2 for a, b in silences]
    while total - last > max_len:
        window = [m for m in mids if last + max_len * 0.6 <= m <= last + max_len]
        cut = window[-1] if window else last + max_len
        cuts.append(cut)
        last = cut
    return cuts
