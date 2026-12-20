"""In-process job runner: one worker thread runs queued jobs, step by step.

Each job is a list of step names for one project. Step progress is saved to SQLite
(throttled) and pushed live to the dashboard through the event bus.
"""
import json
import logging
import queue
import threading
import time
import traceback

from sqlmodel import select

from recapper.core import db
from recapper.jobs.events import bus
from recapper.pipeline.base import StepCancelled, StepContext, StepSkipped, get_step, set_active

log = logging.getLogger("recapper.jobs")


def _iso(t) -> str | None:
    """UTC timestamps; SQLite hands them back without a zone, so add it."""
    if t is None:
        return None
    s = t.isoformat()
    return s if t.tzinfo else s + "Z"


def job_dict(job: db.Job, steps: list[db.StepRun]) -> dict:
    return {
        "id": job.id, "project_id": job.project_id, "status": job.status, "error": job.error,
        "params": json.loads(job.params_json or "{}"),
        "created_at": _iso(job.created_at), "started_at": _iso(job.started_at),
        "finished_at": _iso(job.finished_at),
        "steps": [{"id": s.id, "name": s.name, "title": _title(s.name), "status": s.status,
                   "progress": s.progress, "message": s.message,
                   "started_at": _iso(s.started_at), "finished_at": _iso(s.finished_at)} for s in steps],
    }


def _title(name: str) -> str:
    try:
        return get_step(name).title
    except KeyError:
        return name


class JobRunner:
    def __init__(self) -> None:
        self._q: queue.Queue[int] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._cancel: dict[int, threading.Event] = {}
        self._stop: dict[int, threading.Event] = {}      # "stop after this step"
        self._ctx: dict[int, StepContext] = {}           # the running job's context

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._fail_interrupted()
        self._thread = threading.Thread(target=self._loop, name="job-runner", daemon=True)
        self._thread.start()

    def submit(self, project_id: int, steps: list[str], params: dict | None = None) -> dict:
        for name in steps:
            get_step(name)  # raises KeyError for unknown steps before anything is saved
        with db.session() as s:
            job = db.Job(project_id=project_id, params_json=json.dumps(params or {}))
            s.add(job)
            s.commit()
            s.refresh(job)
            runs = [db.StepRun(job_id=job.id, position=i, name=n) for i, n in enumerate(steps)]
            s.add_all(runs)
            s.commit()
            for r in runs:
                s.refresh(r)
        self._cancel[job.id] = threading.Event()
        self._stop[job.id] = threading.Event()
        self._q.put(job.id)
        data = job_dict(job, runs)
        bus.publish({"type": "job", "job": data})
        return data

    def cancel(self, job_id: int) -> bool:
        """Cancel now: kill the running ffmpeg/whisper process and stop the job."""
        ev = self._cancel.get(job_id)
        if not ev:
            return False
        ctx = self._ctx.get(job_id)
        if ctx:
            ctx.kill()
        else:
            ev.set()
        return True

    def stop(self, job_id: int) -> bool:
        """Let the current step finish, then stop. Continue later with continue_job()."""
        ev = self._stop.get(job_id)
        if not ev:
            return False
        ev.set()
        ctx = self._ctx.get(job_id)
        if ctx and ctx.paused.is_set():
            ctx.resume()
        self._set_status(job_id, "running")
        bus.publish({"type": "job_note", "job_id": job_id, "note": "Stopping after this step"})
        return True

    def pause(self, job_id: int) -> bool:
        ctx = self._ctx.get(job_id)
        if not ctx:
            return False
        ctx.pause()
        self._set_status(job_id, "paused")
        return True

    def resume(self, job_id: int) -> bool:
        ctx = self._ctx.get(job_id)
        if not ctx:
            return False
        ctx.resume()
        self._set_status(job_id, "running")
        return True

    def continue_job(self, job_id: int) -> dict | None:
        """Start a new job with the steps a stopped, cancelled or failed job did not finish."""
        with db.session() as s:
            job = s.get(db.Job, job_id)
            if job is None or job.status not in ("stopped", "cancelled", "failed"):
                return None
            runs = list(s.exec(select(db.StepRun).where(db.StepRun.job_id == job_id)
                               .order_by(db.StepRun.position)))
        # A step marked "skipped" without finishing never ran because an earlier step failed:
        # it must run on continue too. (A step that skipped itself has finished_at set.)
        left = [r.name for r in runs if r.status in ("stopped", "failed", "queued", "cancelled")
                or (r.status == "skipped" and r.finished_at is None)]
        if not left:
            return None
        params = json.loads(job.params_json or "{}")
        params.pop("redo", None)     # never redo finished work on a continue
        return self.submit(job.project_id, left, {**params, "continued_from": job_id})

    def _set_status(self, job_id: int, status: str) -> None:
        with db.session() as s:
            job = s.get(db.Job, job_id)
            if job and job.status in ("running", "paused"):
                job.status = status
                s.add(job)
                s.commit()
        self._publish_job(job_id)

    # ------------------------------------------------------------------ worker

    def _fail_interrupted(self) -> None:
        """Jobs left 'running' or 'queued' by a previous server process can't resume."""
        with db.session() as s:
            for job in s.exec(select(db.Job).where(db.Job.status.in_(["running", "queued", "paused"]))):
                job.status, job.error, job.finished_at = "failed", "Server restarted", db.now()
                s.add(job)
            for run in s.exec(select(db.StepRun).where(db.StepRun.status.in_(["running", "queued"]))):
                run.status = "failed"
                s.add(run)
            s.commit()

    def _loop(self) -> None:
        while True:
            job_id = self._q.get()
            try:
                self._run_job(job_id)
            except Exception:  # never let the worker thread die
                log.exception("job %s crashed", job_id)
            finally:
                self._cancel.pop(job_id, None)
                self._stop.pop(job_id, None)
                self._ctx.pop(job_id, None)
                set_active(None)

    def _run_job(self, job_id: int) -> None:
        with db.session() as s:
            job = s.get(db.Job, job_id)
            project = s.get(db.Project, job.project_id)
            runs = list(s.exec(select(db.StepRun).where(db.StepRun.job_id == job_id)
                               .order_by(db.StepRun.position)))
            job.status, job.started_at = "running", db.now()
            s.add(job)
            s.commit()
        cancel = self._cancel.get(job_id) or threading.Event()
        stop = self._stop.get(job_id) or threading.Event()
        ctx = StepContext(slug=project.slug, params=json.loads(job.params_json or "{}"), cancel=cancel)
        self._ctx[job_id] = ctx
        set_active(ctx)
        self._publish_job(job_id)

        error, outcome = None, "done"
        for run in runs:
            if outcome != "done" or error:
                status = {"stopped": "stopped", "cancelled": "cancelled"}.get(outcome, "skipped")
                note = {"stopped": "Stopped before this step", "cancelled": "Cancelled"}.get(
                    outcome, "Not run: an earlier step failed")
                self._update_run(run.id, status=status if not error else "skipped", message=note)
                continue
            if cancel.is_set():
                outcome = "cancelled"
                self._update_run(run.id, status="cancelled", message="Cancelled")
                continue
            if stop.is_set():
                outcome = "stopped"
                self._update_run(run.id, status="stopped", message="Stopped before this step")
                continue
            self._update_run(run.id, status="running", started_at=db.now(), progress=0.0, message="Starting")
            reporter = _Reporter(self, job_id, run.id, run.name, ctx)
            try:
                get_step(run.name).run(ctx, reporter)
                self._update_run(run.id, status="done", progress=1.0, finished_at=db.now(),
                                 message=reporter.last or "Done")
            except StepSkipped as e:
                self._update_run(run.id, status="skipped", progress=1.0, finished_at=db.now(), message=str(e))
            except StepCancelled:
                outcome = "cancelled"
                self._update_run(run.id, status="cancelled", finished_at=db.now(), message="Cancelled")
            except Exception as e:  # report the real error to the UI
                if cancel.is_set():
                    outcome = "cancelled"
                    self._update_run(run.id, status="cancelled", finished_at=db.now(), message="Cancelled")
                    continue
                log.error("step %s failed:\n%s", run.name, traceback.format_exc())
                error = f"{run.name}: {e}"
                self._update_run(run.id, status="failed", finished_at=db.now(), message=str(e)[:500])

        with db.session() as s:
            job = s.get(db.Job, job_id)
            job.status = "failed" if error else outcome
            job.error = error or ("Cancelled" if outcome == "cancelled" else None)
            job.finished_at = db.now()
            s.add(job)
            s.commit()
        self._publish_job(job_id)

    def _update_run(self, run_id: int, publish: bool = True, **fields) -> None:
        with db.session() as s:
            run = s.get(db.StepRun, run_id)
            for k, v in fields.items():
                setattr(run, k, v)
            s.add(run)
            s.commit()
            if publish:
                bus.publish({"type": "step", "job_id": run.job_id, "step": run.name, "id": run.id,
                             "status": run.status, "progress": run.progress, "message": run.message,
                             "started_at": _iso(run.started_at), "finished_at": _iso(run.finished_at)})

    def _publish_job(self, job_id: int) -> None:
        with db.session() as s:
            job = s.get(db.Job, job_id)
            runs = list(s.exec(select(db.StepRun).where(db.StepRun.job_id == job_id)
                               .order_by(db.StepRun.position)))
        bus.publish({"type": "job", "job": job_dict(job, runs)})


class _Reporter:
    """The report(progress, message) callback given to a step: live events, throttled DB writes."""

    def __init__(self, runner: JobRunner, job_id: int, run_id: int, name: str, ctx: StepContext):
        self.runner, self.job_id, self.run_id, self.name, self.ctx = runner, job_id, run_id, name, ctx
        self.last = ""
        self._saved_at = 0.0

    def __call__(self, progress: float, message: str = "") -> None:
        self.ctx.check_cancel()   # also waits here while the job is paused
        self.last = message or self.last
        progress = max(0.0, min(1.0, progress))
        bus.publish({"type": "step", "job_id": self.job_id, "step": self.name, "id": self.run_id,
                     "status": "running", "progress": progress, "message": self.last})
        if time.monotonic() - self._saved_at > 1.0:
            self._saved_at = time.monotonic()
            self.runner._update_run(self.run_id, publish=False, progress=progress, message=self.last)


runner = JobRunner()
