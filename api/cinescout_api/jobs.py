"""In-memory async job store with one worker thread (D4, D10).

- POST creates a job (stage=queued); at most `max_waiting` jobs wait; more -> QueueFull (503).
- One worker runs analyses one at a time (CPU-bound U-Net).
- Uploaded files live in a per-job TemporaryDirectory, deleted in the worker's
  finally or when a queued job is evicted/expired (OV12).
- At most `max_results` finished jobs are kept; a result expires `ttl_s` after it was finished, not after the upload.
- Any exception ends the job as stage=failed with an Issue; a job never hangs in a running stage.
"""
from __future__ import annotations

import logging
import queue
import tempfile
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from cinescout_core.pipeline import AnalysisFailed, AnalysisResult, Issue

log = logging.getLogger(__name__)


class QueueFull(Exception):
    pass


@dataclass
class Job:
    id: str
    created: float
    stage: str = "queued"
    issues: list[Issue] = field(default_factory=list)
    result: Optional[AnalysisResult] = None
    finished: Optional[float] = None
    tmp: Optional[tempfile.TemporaryDirectory] = None
    names: list[str] = field(default_factory=list)   # file names as uploaded; kept in memory only
    options: dict = field(default_factory=dict)   # extra keyword arguments for the runner

    def cleanup(self):
        if self.tmp is not None:
            try:
                self.tmp.cleanup()
            except Exception:  # pragma: no cover
                log.warning("temp cleanup failed for job %s", self.id)
            self.tmp = None


Runner = Callable[..., AnalysisResult]  # runner(files, progress, **options)


class JobStore:
    def __init__(self, runner: Runner, max_waiting: int = 3, max_results: int = 50, ttl_s: float = 1800):
        self.runner = runner
        self.max_waiting = max_waiting
        self.max_results = max_results
        self.ttl_s = ttl_s
        self.jobs: "OrderedDict[str, Job]" = OrderedDict()
        self.lock = threading.Lock()
        self.q: "queue.Queue[str]" = queue.Queue()
        self.worker = threading.Thread(target=self._loop, name="cinescout-worker", daemon=True)
        self.worker.start()

    # ------------------------------------------------------------------ public
    def submit(self, files: list[tuple[str, bytes]], **options) -> Job:
        self._expire()
        with self.lock:
            waiting = sum(1 for j in self.jobs.values() if j.stage == "queued")
            if waiting >= self.max_waiting:
                raise QueueFull()
            job = Job(id=uuid.uuid4().hex, created=time.time(), names=[n for n, _ in files], options=options)
            job.tmp = tempfile.TemporaryDirectory(prefix="cinescout-")
            root = Path(job.tmp.name)
            for i, (_, data) in enumerate(files):  # never under the uploaded name: it may not be a valid one here
                (root / f"{i:04d}").write_bytes(data)
            self.jobs[job.id] = job
        self.q.put(job.id)
        return job

    def get(self, job_id: str) -> Optional[Job]:
        self._expire()
        with self.lock:
            return self.jobs.get(job_id)

    def position(self, job_id: str) -> int:
        with self.lock:
            queued = [j.id for j in self.jobs.values() if j.stage == "queued"]
        return queued.index(job_id) + 1 if job_id in queued else 0

    def busy(self) -> int:
        with self.lock:
            return sum(1 for j in self.jobs.values() if j.stage not in ("done", "failed"))

    # ------------------------------------------------------------------ internals
    def _expire(self):
        now = time.time()
        with self.lock:
            for jid in list(self.jobs):
                j = self.jobs[jid]
                if now - (j.finished or j.created) > self.ttl_s and j.stage in ("done", "failed", "queued"):
                    j.cleanup()
                    del self.jobs[jid]
            finished = [jid for jid, j in self.jobs.items() if j.stage in ("done", "failed")]
            for jid in finished[: max(0, len(finished) - self.max_results)]:
                self.jobs.pop(jid).cleanup()

    def _loop(self):
        while True:
            jid = self.q.get()
            with self.lock:
                job = self.jobs.get(jid)
            if job is None:  # expired while queued
                continue
            final, started = "failed", time.time()
            try:
                job.stage = "reading"
                root = Path(job.tmp.name)
                files = [(name, (root / f"{i:04d}").read_bytes()) for i, name in enumerate(job.names)]
                job.cleanup()  # files are in memory now; delete the upload before analysing (OV12)

                def progress(stage: str):
                    job.stage = stage

                job.result = self.runner(files, progress, **job.options)
                job.issues = list(job.result.issues)
                final = "done"
            except AnalysisFailed as e:
                job.issues = e.issues
            except Exception as e:  # never leave a job running
                log.exception("job %s failed", jid)
                job.issues = [Issue(code="INTERNAL", severity="block",
                                    message="Something went wrong while analysing this series.",
                                    fix=f"Try again. If it keeps happening, report error {type(e).__name__}.")]
            finally:
                job.cleanup()          # always before the final stage becomes visible
                job.finished = time.time()
                # for sizing the server: no file names, results or patient data
                log.info("analysis %s: waited %.1f s, ran %.1f s, %d files", final, started - job.created,
                         job.finished - started, len(job.names))
                job.stage = final
