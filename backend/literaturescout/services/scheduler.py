"""
Scheduled jobs: the app owns a cron-like schedule and runs the jobs itself
(the outside-the-app mode, `[jobs] backend = "none"`, went on 2026-11-29: an
older config with it runs its jobs in the app too). A job carries
`can_toggle` / `can_run` flags, false while its module is off.

The four jobs are Fetch feeds, Digest, Paper notes and Autocommit; the
Digest has no time of its own (`after: "fetch"`) and shows how many papers
wait for it. The job id `scout` (before 2026-11-18) is accepted for `fetch`.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel

from literaturescout_pipeline.jobs import WARNED

from ..config import Config

log = logging.getLogger(__name__)

JOB_LABELS = {
    "fetch": "Fetch feeds",
    "digest": "Digest",
    "papernotes": "Paper notes",
    "autocommit": "Autocommit",
}
ALIASES = {"scout": "fetch"}  # job ids of before 2026-11-18
INTERNAL_JOBS = ("fetch", "digest", "papernotes", "autocommit")
RUNNABLE_INTERNAL = {"fetch", "digest", "papernotes", "autocommit"}  # the in-app runner can start all of its own


class ScheduledJob(BaseModel):
    job: str
    label: str
    task_name: str
    found: bool
    state: str  # ready | running | disabled | queued | not_found | unknown
    enabled: bool | None
    last_run: str | None  # ISO local time
    last_result: int | None  # 0 = ok, 2 = ok with warnings (in-app runs), else the run's exit code
    last_result_name: str | None
    last_warnings: int = 0  # the last run's warnings (last_result 2)
    next_run: str | None
    schedule: str | None  # "Daily 08:00" / "Daily 04:00, 10:00"
    can_toggle: bool
    can_run: bool
    error: str | None = None
    queued: int | None = None  # Run now on the paper notes: items tagged for a note in Zotero (api/jobs.py)
    after: str | None = None  # the job this one runs after ("fetch" for the digest); its schedule says "After Fetch feeds"
    waiting: int | None = None  # the digest: papers waiting for it
    email_failed: bool = False  # the digest: its last run's daily mail failed (the run itself is still OK)
    email_error: str | None = None
    checked: str | None = None  # Fetch feeds: the latest hourly check (ISO local time)
    set_aside: int | None = None  # Fetch feeds: papers the checks set aside for its next run


class JobsOverview(BaseModel):
    backend: str  # always "internal"
    jobs: list[ScheduledJob]
    fetched: str | None
    error: str | None


class JobsError(Exception):
    """The backend could not do what was asked."""


class JobsBusy(JobsError):
    """The job, or a job it must not overlap with, is running (409)."""


class JobsUnsupported(Exception):
    """The backend does not support this action (403)."""


class JobNotFound(Exception):
    """Unknown job key or the task does not exist (404)."""


class Scheduler(Protocol):
    name: str

    def list(self) -> JobsOverview: ...

    def enable(self, job: str) -> ScheduledJob: ...

    def disable(self, job: str) -> ScheduledJob: ...

    def run(self, job: str) -> ScheduledJob: ...


def canonical_job(job: str) -> str:
    """`scout` (an open page from before 2026-11-18) is `fetch`."""
    return ALIASES.get(job, job)


def make_scheduler(config: Config, job_runner=None) -> Scheduler:
    if job_runner is None:
        from .pipeline_jobs import build_runner

        job_runner = build_runner(config)
    return InternalBackend(config, job_runner)


# ---- internal ---------------------------------------------------------------------
class InternalBackend:
    """The app runs the jobs itself through `literaturescout_pipeline.jobs.JobRunner`.
    Enabled flags live in the runner's state file."""

    name = "internal"

    def __init__(self, config: Config, runner):
        self.config = config
        self.runner = runner

    def list(self) -> JobsOverview:
        """The four in-app jobs in the order a paper meets them, then any
        other job the runner has."""
        keys = [*INTERNAL_JOBS, *(k for k, s in self.runner.specs.items() if k not in INTERNAL_JOBS and not s.hidden)]
        jobs = [self._to_job(k) for k in keys]
        return JobsOverview(backend=self.name, jobs=jobs, fetched=datetime.now().isoformat(timespec="seconds"), error=None)

    def _label(self, key: str) -> str:
        return JOB_LABELS.get(key, key)

    def _extra(self, key: str) -> dict:
        """The digest's `after` and `waiting`."""
        spec = self.runner.specs.get(key)
        after = spec.after if spec is not None else ("fetch" if key == "digest" else None)
        if key == "fetch":
            return self._checks()
        if key != "digest":
            return {"after": after} if after else {}
        from .pipeline_jobs import waiting_count

        try:
            waiting = waiting_count(self.config)
        except Exception as e:  # noqa: BLE001 - the Jobs page renders without it
            log.warning("waiting list unreadable: %s", e)
            waiting = 0
        out: dict = {"after": after, "waiting": waiting}
        if spec is not None and spec.run is not None:
            st = self.runner.status(key)
            if st.last_started and not st.running:
                from .runs import RunsService, email_failure

                mail_error = email_failure(RunsService(self.config.state_dir).latest(), st.last_started)
                out.update(email_failed=mail_error is not None, email_error=mail_error)
        return out

    def _checks(self) -> dict:
        """Fetch feeds: the latest hourly check and the papers it has set aside."""
        from literaturescout_pipeline.scout import checks

        from .pipeline_jobs import checks_file, held_file

        if not self.config.jobs.check_hourly:
            return {}
        last = checks.last_check(checks_file(self.config))
        if not last:
            return {}
        return {"checked": last["at"], "set_aside": len(checks.load_held(held_file(self.config)))}

    def _to_job(self, key: str) -> ScheduledJob:
        spec = self.runner.specs.get(key)
        label = self._label(key)
        if spec is None or spec.run is None:
            why = _off_reason(key)
            return _empty_job(key, label, "not_found", why).model_copy(update=self._extra(key))
        st = self.runner.status(key)
        state = "running" if st.running else "disabled" if not st.enabled else "ready"
        nxt = self.runner.next_run(key)
        return ScheduledJob(
            job=key,
            label=label,
            task_name=f"{spec.label} (in-app)",
            found=True,
            state=state,
            enabled=st.enabled,
            last_run=st.last_started,
            last_result=st.last_result,
            last_result_name=result_name(st.last_result, st.last_warnings),
            last_warnings=st.last_warnings if st.last_result == WARNED else 0,
            next_run=nxt.isoformat(timespec="seconds") if nxt else None,
            schedule=self.runner.schedule_text(key),
            can_toggle=True,
            can_run=key in RUNNABLE_INTERNAL,
            error=None,
            **self._extra(key),
        )

    def _check(self, job: str, action: str) -> None:
        if job not in self.runner.specs and job not in INTERNAL_JOBS:
            raise JobNotFound(f"Unknown job {job}")
        spec = self.runner.specs.get(job)
        if spec is None or spec.run is None:
            raise JobsUnsupported(_off_reason(job, sentence=True))
        if action == "run" and job not in RUNNABLE_INTERNAL:
            raise JobsUnsupported(f"{self._label(job)} cannot be started from the app.")

    def enable(self, job: str) -> ScheduledJob:
        job = canonical_job(job)
        self._check(job, "enable")
        self.runner.enable(job, True)
        return self._to_job(job)

    def disable(self, job: str) -> ScheduledJob:
        job = canonical_job(job)
        self._check(job, "disable")
        self.runner.enable(job, False)
        return self._to_job(job)

    def run(self, job: str) -> ScheduledJob:
        job = canonical_job(job)
        self._check(job, "run")
        if not self.runner.run_now(job):
            other = self.runner.blocked_by(job)
            if other is not None:
                raise JobsBusy(f"{self._label(other)} is running. Start {self._label(job)} again when it has finished.")
            raise JobsBusy(f"{self._label(job)} is already running.")
        time.sleep(0.05)  # let the thread mark itself running
        return self._to_job(job)


def result_name(code: int | None, warnings: int = 0) -> str | None:
    """OK, 2 warnings, Failed (1)."""
    if code is None:
        return None
    if code == 0:
        return "OK"
    if code == WARNED and warnings:
        return "1 warning" if warnings == 1 else f"{warnings} warnings"
    return f"Failed ({code})"


def _off_reason(key: str, sentence: bool = False) -> str:
    """Why an in-app job is not available."""
    label = JOB_LABELS.get(key, key)
    if key == "digest":
        return "The Digest module is off: switch it on in Settings → General." if sentence else "The Digest module is off"
    if key in ("autocommit", "papernotes"):
        return f"{label} is switched off." if sentence else "Switched off"
    return f"{label} is not available in the app yet." if sentence else "Not available in the app yet"


def _empty_job(key: str, name: str, state: str, error: str | None = None, label: str | None = None) -> ScheduledJob:
    return ScheduledJob(
        job=key,
        label=label or JOB_LABELS[key],
        task_name=name,
        found=False,
        state=state,
        enabled=None,
        last_run=None,
        last_result=None,
        last_result_name=None,
        next_run=None,
        schedule=None,
        can_toggle=False,
        can_run=False,
        error=error,
    )
