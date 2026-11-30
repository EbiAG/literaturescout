"""
Job status from the launcher logs in `<local>/logs/`. Reads the last
~200 KB of each file, cached by mtime and size.

Fetch feeds also reads `scout.log`, the log of the one job that fetched and
digested before 2026-11-18: its
runs are the fetch's history, merged with `fetch.log` by start time.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from ..config import Config
from ..parsers.logs import RunSummary, parse_log
from .runs import RunsService, email_failure
from .scheduler import ScheduledJob, canonical_job

JOBS = ("fetch", "digest", "papernotes", "autocommit")
JOB_LABELS = {"fetch": "Fetch feeds", "digest": "Digest", "papernotes": "Paper notes", "autocommit": "Autocommit"}
READ_BYTES = 200_000


class JobStatus(BaseModel):
    job: str
    label: str
    log_file: str
    log_exists: bool
    last: RunSummary | None
    previous: RunSummary | None
    schedule: ScheduledJob | None = None  # filled by the status API from the scheduler
    email_failed: bool = False  # the Digest: its last run's daily mail failed (the run itself is still OK)
    email_error: str | None = None


class RunRef(BaseModel):
    """One run in a job's log, for the run picker on Jobs."""

    id: str  # the Starting banner's stamp as written: unique within a job's log
    started: str | None
    finished: str | None
    ok: bool
    running: bool
    exit_code: int | None
    warnings: int = 0  # an OK run's warnings


class RunLog(BaseModel):
    job: str
    label: str
    log_file: str
    runs: list[RunRef]  # newest first
    run: RunRef | None  # the run shown; None when the log has no runs
    lines: list[str]


def _ref(r: RunSummary) -> RunRef:
    return RunRef(id=r.started_raw, started=r.started, finished=r.finished, ok=r.ok, running=r.running, exit_code=r.exit_code, warnings=len(r.warnings))


class LogService:
    def __init__(self, config: Config):
        self.config = config
        self._cache: dict[Path, tuple[int, int, list[RunSummary]]] = {}
        self._reports = RunsService(config.state_dir)

    def log_paths(self, job: str) -> list[Path]:
        """The files a job's runs are in, oldest history first."""
        job = canonical_job(job)
        own = self.config.logs_dir / getattr(self.config.logs, job)
        if job != "fetch":
            return [own]
        old = self.config.logs_dir / self.config.logs.scout
        return [old, own] if old != own else [own]

    def log_path(self, job: str) -> Path:
        """The file the job writes now; for Fetch feeds the older combined
        log while it is the only one there is."""
        paths = self.log_paths(job)
        own = paths[-1]
        return own if own.is_file() else next((p for p in paths if p.is_file()), own)

    def runs(self, job: str) -> list[RunSummary]:
        paths = self.log_paths(job)
        if len(paths) == 1:
            return self._runs(paths[0], canonical_job(job))
        merged = [r for p in paths for r in self._runs(p, canonical_job(job))]
        merged.sort(key=lambda r: r.started or "")
        # only the newest run can still be running; an unfinished run before it crashed
        return [r.model_copy(update={"running": False}) if r.running and i < len(merged) - 1 else r for i, r in enumerate(merged)]

    def label(self, job: str) -> str:
        job = canonical_job(job)
        return JOB_LABELS.get(job, job)

    def _runs(self, path: Path, job: str) -> list[RunSummary]:
        try:
            st = path.stat()
        except OSError:
            return []
        hit = self._cache.get(path)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
        with open(path, "rb") as f:
            if st.st_size > READ_BYTES:
                f.seek(st.st_size - READ_BYTES)
            data = f.read()
        text = data.decode("utf-8", errors="replace")
        if st.st_size > READ_BYTES:
            # drop the partial first run
            idx = text.find("\nStarting ")
            text = text[idx + 1 :] if idx >= 0 else text
        runs = parse_log(text, job)
        self._cache[path] = (st.st_mtime_ns, st.st_size, runs)
        return runs

    def status(self, job: str) -> JobStatus:
        job = canonical_job(job)
        runs = self.runs(job)
        path = self.log_path(job)
        last = runs[-1] if runs else None
        mail_error = None
        if job == "digest" and last is not None and not last.running:
            mail_error = email_failure(self._reports.latest(), last.started)
        return JobStatus(
            job=job,
            label=self.label(job),
            log_file=str(path),
            log_exists=any(p.is_file() for p in self.log_paths(job)),
            last=last,
            previous=runs[-2] if len(runs) > 1 else None,
            email_failed=mail_error is not None,
            email_error=mail_error,
        )

    def run_log(self, job: str, run_id: str | None = None) -> RunLog:
        """One run's whole log: the run whose Starting stamp is `run_id`, else
        the newest. Lists every run still in the file (the last ~200 KB)."""
        job = canonical_job(job)
        runs = self.runs(job)
        shown = next((r for r in runs if r.started_raw == run_id), None) if run_id else None
        shown = shown or (runs[-1] if runs else None)
        return RunLog(
            job=job,
            label=self.label(job),
            log_file=str(self.log_path(job)),
            runs=[_ref(r) for r in reversed(runs)],
            run=_ref(shown) if shown else None,
            lines=shown.lines if shown else [],
        )

    def all_status(self) -> list[JobStatus]:
        return [self.status(j) for j in JOBS]
