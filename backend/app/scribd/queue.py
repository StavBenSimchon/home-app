"""Scribd download queue: in-memory jobs, one worker, one Chrome at a time.

Ported from ``web/app.py`` of the scribd-downloader project. Jobs run the
vendored engine (``engine/scribd-downloader.py``) as a subprocess and its
stdout is parsed for progress. The queue intentionally lives in memory: the
backend must run as a single process (see helm values, ``replicaCount: 1``).
Downloaded files persist in ``SCRIBD_OUTPUT_DIR``.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Callable

ENGINE_PATH = Path(__file__).resolve().parent / "engine" / "scribd-downloader.py"
FORMATS = ("pdf", "txt", "docx", "all")
ALLOWED_FILE_SUFFIXES = {".pdf", ".txt", ".docx"}

PAGE_RE = re.compile(r"Page (\d+)/(\d+)")
SAVED_RE = re.compile(r"(?:PDF|TXT|DOCX) saved successfully to:\s*(.+)")


def get_output_dir() -> Path:
    return Path(os.getenv("SCRIBD_OUTPUT_DIR", "/downloads")).resolve()


def get_job_timeout_minutes() -> int:
    return int(os.getenv("SCRIBD_JOB_TIMEOUT_MINUTES", "30"))


def public_view(job: dict) -> dict:
    """Job as the frontend sees it (no internals)."""
    return {
        "id": job["id"],
        "url": job["url"],
        "format": job["format"],
        "status": job["status"],
        "progress": job["progress"],
        "message": job["message"],
        "files": list(job["files"]),
        "error": job["error"],
        "created": job["created"],
    }


def run_job(job: dict, output_dir: Path, timeout_minutes: int) -> None:
    """Run the engine subprocess for one job, tracking progress on stdout."""
    from app.scribd.urls import redact_url

    job["status"] = "working"
    job["message"] = "starting chrome..."
    job["progress"] = 1
    tail: list[str] = []

    proc = subprocess.Popen(
        [
            sys.executable,
            str(ENGINE_PATH),
            job["url"],
            "--format",
            job["format"],
            "-o",
            str(output_dir),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )

    # watchdog: never let one job eat the queue forever
    timer = threading.Timer(timeout_minutes * 60, proc.kill)
    timer.start()
    try:
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            tail.append(line)
            tail = tail[-8:]
            job["message"] = line[:200]

            m = PAGE_RE.search(line)
            if m:
                done, total = int(m.group(1)), int(m.group(2))
                if total > 0:
                    job["progress"] = min(99, max(1, round(done / total * 100)))

            m = SAVED_RE.search(line)
            if m:
                job["files"].append(Path(m.group(1).strip()).name)
        proc.wait()
    finally:
        timer.cancel()

    if proc.returncode == 0 and job["files"]:
        job["status"] = "done"
        job["progress"] = 100
        job["message"] = "done"
    else:
        job["status"] = "error"
        job["error"] = tail[-1] if tail else f"process exited with code {proc.returncode}"
        job["message"] = job["error"]
        # never leak secret_password into stored errors
        job["error"] = redact_url(job["error"])


class ScribdQueue:
    """Thread-safe FIFO of download jobs executed one at a time."""

    def __init__(
        self,
        runner: Callable[[dict, Path, int], None] | None = None,
        output_dir: Callable[[], Path] = get_output_dir,
        timeout_minutes: Callable[[], int] = get_job_timeout_minutes,
    ) -> None:
        self.jobs: list[dict] = []  # oldest first
        self.lock = threading.Lock()
        self._runner = runner or run_job
        self._output_dir = output_dir
        self._timeout_minutes = timeout_minutes
        self._worker_started = False

    def start(self) -> None:
        """Start the worker thread once (daemon; dies with the process)."""
        with self.lock:
            if self._worker_started:
                return
            self._worker_started = True
        threading.Thread(target=self._worker_loop, daemon=True).start()

    def create_job(self, url: str, format: str = "pdf") -> dict:
        from app.scribd.urls import parse_scribd_url

        url = (url or "").strip()
        if not parse_scribd_url(url):
            raise ValueError("Not a Scribd link")
        if format not in FORMATS:
            raise ValueError(f"Format must be one of: {', '.join(FORMATS)}")

        job = {
            "id": uuid.uuid4().hex[:8],
            "url": url,
            "format": format,
            "status": "waiting",
            "progress": 0,
            "message": "waiting in queue",
            "files": [],
            "error": None,
            "created": time.time(),
        }
        with self.lock:
            self.jobs.append(job)
        self.start()
        return public_view(job)

    def list_jobs(self) -> list[dict]:
        with self.lock:
            return [public_view(j) for j in reversed(self.jobs)]

    def get_job(self, job_id: str) -> dict | None:
        with self.lock:
            for j in self.jobs:
                if j["id"] == job_id:
                    return public_view(j)
        return None

    def cancel_job(self, job_id: str) -> list[str]:
        """Remove a job from the queue.

        Waiting jobs are cancelled; finished (done/error) jobs are removed
        together with their downloaded files on disk. Returns the names of the
        deleted files.
        """
        with self.lock:
            for j in self.jobs:
                if j["id"] == job_id:
                    if j["status"] == "working":
                        raise ValueError("Job already started")
                    self.jobs.remove(j)
                    deleted: list[str] = []
                    if j["files"]:
                        base = self._output_dir()
                        for name in j["files"]:
                            path = (base / name).resolve()
                            if (
                                path.parent == base
                                and path.is_file()
                                and path.suffix.lower() in ALLOWED_FILE_SUFFIXES
                            ):
                                path.unlink()
                                deleted.append(name)
                    return deleted
        raise KeyError(job_id)

    def _worker_loop(self) -> None:
        while True:
            job = None
            with self.lock:
                for j in self.jobs:
                    if j["status"] == "waiting":
                        job = j
                        break
            if job is None:
                time.sleep(1)
                continue
            try:
                self._runner(job, self._output_dir(), self._timeout_minutes())
            except Exception as exc:  # never kill the worker
                job["status"] = "error"
                job["error"] = str(exc)[:200]
                job["message"] = job["error"]


_queue = ScribdQueue()


def get_scribd_queue() -> ScribdQueue:
    return _queue