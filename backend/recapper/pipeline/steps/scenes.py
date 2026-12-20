"""Scene detection with PySceneDetect, one small frame saved per scene."""
from pathlib import Path

from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.story import SCENES_FILE, load_json, save_json


@register
class DetectScenes(Step):
    name = "scenes"
    title = "Detect scenes"

    def run(self, ctx: StepContext, report: Report) -> None:
        out = ctx.dir / SCENES_FILE
        if out.is_file() and not ctx.option("force", False):
            n = len((load_json(out, {}) or {}).get("scenes", []))
            raise StepSkipped(f"Already found {n} scenes (tick 'redo' to detect again)")

        from scenedetect import ContentDetector, SceneManager, open_video
        from scenedetect.scene_manager import save_images

        src = Path(ctx.project.source_path)
        video = open_video(str(src))
        fps = float(video.frame_rate)
        total = video.duration.get_frames()
        sm = SceneManager()
        sm.add_detector(ContentDetector(threshold=float(ctx.option("scene_threshold", 27.0)),
                                        min_scene_len=int(fps * 0.6)))
        sm.auto_downscale = True
        chunk = int(fps * 120)          # detect two minutes at a time so progress can be shown
        while True:
            ctx.check_cancel()
            done = sm.detect_scenes(video, duration=chunk, frame_skip=1)
            pos = video.frame_number
            report(min(pos / total, 1.0) * 0.85 if total else 0.0,
                   f"{len(sm.get_cut_list())} cuts so far")
            if done == 0 or pos >= total:
                break
        scene_list = sm.get_scene_list(start_in_scene=True)
        if not scene_list:
            raise RuntimeError("PySceneDetect returned no scenes")
        scenes = [{"start": round(a.get_seconds(), 3), "end": round(b.get_seconds(), 3)} for a, b in scene_list]

        frames_dir = ctx.dir / "thumbs" / "scenes"
        if ctx.option("scene_frames", True):
            report(0.86, f"Saving one frame for each of {len(scenes)} scenes")
            frames_dir.mkdir(parents=True, exist_ok=True)
            images = save_images(scene_list, video, num_images=1, output_dir=str(frames_dir),
                                 image_name_template="scene-$SCENE_NUMBER", width=320, encoder_param=80)
            for i, s in enumerate(scenes, 1):
                files = images.get(i - 1) or []   # keys are 0-based
                if files:
                    s["frame"] = f"thumbs/scenes/{Path(files[0]).name}"
        save_json(out, {"fps": fps, "count": len(scenes), "scenes": scenes})
        ctx.set_file("scenes", out)
        report(1.0, f"{len(scenes)} scenes")
