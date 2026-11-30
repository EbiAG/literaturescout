"""
The in-app job runner (the `internal` scheduler backend).

A `JobRunner` owns a few named jobs, each a callable that takes a `log`
function and returns an exit code. It runs them on a schedule of daily
times, or on demand, in a worker thread with one lock per job, and writes
the same files an external launcher writes, so the log readers work with
either:

- a launcher-style log per job (`<logs_dir>/<job>.log`, contracts/logs.md):
  `Starting <label> at <stamp>` ... `Finished <label> at <stamp> (exit code N)`;
- the job's own output lines in between;
- run reports are the job's business (the scout writes its own).

A job returns an exit code, or an `Outcome`: the run did its work with
warnings (something a later run puts right, or one part that went wrong:
exit code 2), or it failed (exit code 1). The warnings go at the end of the
run's log, one `  [warning] <text>` line each. A warning with a `key` that
comes back at REPEATS runs in a row is a failure (`  [failed] <text> (3 runs
in a row)`); the counts live in the state file.

Enabled flags and last results live in `<state_file>` (JSON in the app's
folder), not in the config file, so Settings switches need no file edit.
Missed runs while the app was down start on the next launch when
`catch_up` is on, like Task Scheduler's "start when available".

A job with `after` set (the Digest after Fetch feeds) has no times of its
own: it is due once the other job's last *scheduled* run has ended after it
last started. Two jobs linked that way never run at once.
"""

from __future__ import annotations

import json
import os
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

STAMP = "%Y-%m-%d %H:%M:%S"  # one of the formats the log parser accepts
WARNED = 2  # the exit code of a run with warnings (the run did its work)
REPEATS = 3  # the same warning at this many runs in a row: the run failed


@dataclass
class Warn:
    text: str  # a sentence or two, for the log and the Home page
    key: str | None = None  # the same problem at the next run has the same key ("feed:<url>"); None: never counted


@dataclass
class Outcome:
    """What a run did beyond its log: warnings, and failures with a line each
    (`failed` alone: the log already says why)."""

    warnings: list[Warn] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    failed: bool = False

    @property
    def code(self) -> int:
        """The exit code before repeated warnings are counted."""
        return 1 if self.failed or self.failures else WARNED if self.warnings else 0


def exit_code(rc: int | Outcome | None) -> int:
    """A job function's result as an exit code (repeated warnings not counted)."""
    return rc.code if isinstance(rc, Outcome) else 0 if rc is None else int(rc)


Log = Callable[[str], None]
JobFn = Callable[..., "int | Outcome | None"]


@dataclass
class JobSpec:
    key: str  # "fetch"
    label: str  # banner name: "Fetch feeds"
    run: JobFn | None  # None = listed but not available in this backend yet
    log_name: str = ""  # file name under logs_dir; default <key>.log
    times: list[str] = field(default_factory=list)  # "HH:MM", local time, daily
    days: list[str] = field(default_factory=list)  # weekdays ("mon".."sun"); empty = every day
    # another job's key: this job is due after each *scheduled* run of that one
    # (a Run now there does not trigger it), and the two never run at once
    after: str | None = None
    # a scheduled run starts only when this says there is something to do (Fetch
    # feeds: a feed); otherwise the slot passes without a run or a log entry
    ready: Callable[[], bool] | None = None
    # jobs this one never runs beside (the hourly checks and Fetch feeds share the list of set-aside papers)
    not_with: tuple[str, ...] = ()
    # keep only the last this many lines of the log (a job that runs every hour); 0 = all
    keep_lines: int = 0
    # not listed in Settings → Jobs or on Home (the hourly checks have a switch of their own)
    hidden: bool = False


@dataclass
class JobState:
    enabled: bool = True
    last_started: str | None = None
    last_finished: str | None = None
    last_result: int | None = None
    running: bool = False
    last_scheduled_finished: str | None = None  # the end of the last run the schedule started (success or not)
    last_warnings: int = 0  # the last run's warnings (exit code 2)
    repeats: dict[str, int] = field(default_factory=dict)  # warning key -> runs in a row it came back at


class JobRunner:
    def __init__(
        self,
        specs: list[JobSpec],
        logs_dir: Path,
        state_file: Path,
        catch_up: bool = True,
        tick_seconds: float = 30.0,
        now: Callable[[], datetime] = datetime.now,
    ):
        self.specs = {s.key: s for s in specs}
        self.logs_dir = Path(logs_dir)
        self.state_file = Path(state_file)
        self.catch_up = catch_up
        self.tick = tick_seconds
        self.now = now
        self._locks = {k: threading.Lock() for k in self.specs}
        self._threads: dict[str, threading.Thread] = {}
        self._state_lock = threading.Lock()
        self.held: str | None = None  # why no job may start (the notes folder is being moved)
        self.state: dict[str, JobState] = self._load_state()
        self._stop = threading.Event()
        self._loop: threading.Thread | None = None
        self.started_at: datetime | None = None
        self.last_loop_error: str | None = None
        self._passed: dict[str, datetime] = {}  # slots let pass because the job had nothing to do

    # ----------------------------------------------------------- lifecycle --
    def start(self) -> None:
        """Begin the scheduling loop (daemon thread)."""
        if self._loop is not None:
            return
        self.started_at = self.now()
        self._stop.clear()
        self._loop = threading.Thread(target=self._loop_forever, name="jobs-scheduler", daemon=True)
        self._loop.start()

    def stop(self, wait: float = 5.0) -> None:
        self._stop.set()
        if self._loop is not None:
            self._loop.join(timeout=wait)
            self._loop = None

    def _loop_forever(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick_once()
            except Exception as e:  # noqa: BLE001 - the loop must survive anything
                self.last_loop_error = str(e)[:200]
            self._stop.wait(self.tick)

    def tick_once(self) -> list[str]:
        """Start every job that is due. Returns the keys started."""
        started = []
        now = self.now()
        for key, spec in self.specs.items():
            if spec.run is None or not (spec.times or spec.after):
                continue
            st = self.state[key]
            if not st.enabled or st.running:
                continue
            if not self.is_due(key, now):
                continue
            if spec.ready is not None and not spec.ready():
                self._passed[key] = now  # nothing to do: no run, and no late start when there is
                continue
            if self.run_now(key, trigger="schedule"):
                started.append(key)
        return started

    # ------------------------------------------------------------- schedule --
    def is_due(self, key: str, now: datetime) -> bool:
        spec = self.specs[key]
        if spec.after:
            return self._due_after(key)
        if spec.days and _weekday(now) not in spec.days:
            return False
        last = _parse(self.state[key].last_started)
        for t in sorted(spec.times):
            at = _at(now, t)
            if at > now:
                continue  # later today
            if last is not None and last >= at:
                continue  # already ran for this slot
            if (passed := self._passed.get(key)) is not None and passed >= at:
                continue  # let pass with nothing to do
            if at.date() < now.date():
                continue  # _at only yields today's slot
            # the slot has passed today and nothing ran since: due if the app
            # was up at that moment, or catch_up allows a late start; a job that
            # has never run catches up nothing (a new install's first start
            # after 08:00 does not run the 08:00 slot it was not there for)
            if self.started_at is not None and self.started_at > at and (not self.catch_up or last is None):
                continue
            return True
        return False

    def _due_after(self, key: str) -> bool:
        """A job that follows another: due when the parent is not running and
        its last scheduled run ended after this job last started. Read from
        the saved state, so a restart (or a catch-up run) keeps the trigger."""
        parent = self.state.get(self.specs[key].after or "")
        if parent is None or parent.running:
            return False
        finished = _parse(parent.last_scheduled_finished)
        if finished is None:
            return False
        mine = _parse(self.state[key].last_started)
        return mine is None or finished > mine

    def next_run(self, key: str, now: datetime | None = None) -> datetime | None:
        spec = self.specs[key]
        if spec.after:
            # after the parent: now when due, else the parent's next run
            if spec.run is None or not self.state[key].enabled or spec.after not in self.specs:
                return None
            now = now or self.now()
            return now if self._due_after(key) else self.next_run(spec.after, now)
        if spec.run is None or not spec.times or not self.state[key].enabled:
            return None
        now = now or self.now()
        last = _parse(self.state[key].last_started)
        if not spec.days or _weekday(now) in spec.days:
            today = [_at(now, t) for t in sorted(spec.times)]
            passed = self._passed.get(key)
            for at in today:
                if passed is not None and passed >= at:
                    continue  # let pass with nothing to do
                if at > now or (last is None or last < at) and ((self.catch_up and last is not None) or (self.started_at or now) <= at):
                    return at
        for ahead in range(1, 8):
            day = now + timedelta(days=ahead)
            if not spec.days or _weekday(day) in spec.days:
                return _at(day, min(spec.times))
        return None

    @staticmethod
    def describe(times: list[str], after: str | None = None) -> str | None:
        """Daily 08:00, 20:00; or After Fetch feeds for a job that follows
        another (`after` = that job's label)."""
        if after:
            return f"After {after}"
        return f"Daily {', '.join(sorted(times))}" if times else None

    def schedule_text(self, key: str) -> str | None:
        spec = self.specs[key]
        parent = self.specs.get(spec.after) if spec.after else None
        return self.describe(spec.times, parent.label if parent else None)

    def blocked_by(self, key: str) -> str | None:
        """The key of a running job this one must not overlap with (its
        parent, or a job that follows it), else None."""
        spec = self.specs[key]
        for other, ospec in self.specs.items():
            linked = spec.after == other or ospec.after == key or other in spec.not_with or key in ospec.not_with
            if other != key and linked and self.state[other].running:
                return other
        return None

    def hold(self, reason: str) -> str | None:
        """Stop new runs (scheduled and manual) until `release`. Returns the
        key of a running job instead, and holds nothing, when one runs."""
        with self._state_lock:
            running = next((k for k, st in self.state.items() if st.running), None)
            if running is None:
                self.held = reason
            return running

    def release(self) -> None:
        with self._state_lock:
            self.held = None

    # ---------------------------------------------------------------- state --
    def enable(self, key: str, on: bool = True) -> JobState:
        with self._state_lock:
            self.state[key].enabled = on
            self._save_state()
        return self.state[key]

    def status(self, key: str) -> JobState:
        return self.state[key]

    def _load_state(self) -> dict[str, JobState]:
        data: dict = {}
        if self.state_file.is_file():
            try:
                data = json.loads(self.state_file.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        out = {}
        for key in self.specs:
            d = {k: v for k, v in (data.get(key) or {}).items() if k in JobState.__dataclass_fields__}
            d["running"] = False  # a run cannot survive a restart
            out[key] = JobState(**d)
        return out

    def _save_state(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({k: v.__dict__ for k, v in self.state.items()}, indent=1), encoding="utf-8")
        os.replace(tmp, self.state_file)

    # ------------------------------------------------------------------ run --
    def run_now(self, key: str, trigger: str = "manual", wait: bool = False, params: dict | None = None) -> bool:
        """Start a job in its own thread. False when it is already running
        or not available. `params` go to the job function as keyword
        arguments (Paper notes for papers picked on the Papers page); a
        scheduled run passes none. `wait=True` blocks until it finishes (tests)."""
        spec = self.specs[key]
        if spec.run is None:
            return False
        lock = self._locks[key]
        # the check and the running flag under one lock: two linked jobs
        # (`after`) can never both start
        with self._state_lock:
            if self.held is not None or self.blocked_by(key) is not None:
                return False
            if not lock.acquire(blocking=False):
                return False
            started = self.now()
            st = self.state[key]
            st.running, st.last_started = True, started.isoformat(timespec="seconds")
            try:
                self._save_state()
            except OSError:
                pass
        t = threading.Thread(target=self._execute, args=(key, lock, trigger, started, params or {}), name=f"job-{key}", daemon=True)
        self._threads[key] = t
        t.start()
        if wait:
            t.join()
        return True

    def _execute(self, key: str, lock: threading.Lock, trigger: str, started: datetime, params: dict | None = None) -> None:
        spec = self.specs[key]
        path = self.logs_dir / (spec.log_name or f"{key}.log")
        path.parent.mkdir(parents=True, exist_ok=True)
        code, warned, repeats = 1, 0, None
        try:
            with open(path, "a", encoding="utf-8", newline="\n") as fh:

                def log(line: str) -> None:
                    fh.write(str(line).rstrip("\n") + "\n")
                    fh.flush()

                fh.write(f"\n======================================================\nStarting {spec.label} at {started.strftime(STAMP)}\n======================================================\n")
                fh.write(f"(in-app run, trigger: {trigger})\n")
                fh.flush()
                try:
                    rc = spec.run(log, **params) if params else spec.run(log)
                    if isinstance(rc, Outcome):
                        # a run for picked papers (params) checks only those: the other counts stay
                        code, warned, repeats, lines = settle(rc, self.state[key].repeats, keep=bool(params))
                        if lines:
                            fh.write("\n" + "\n".join(lines) + "\n")
                    else:
                        code = exit_code(rc)
                except Exception as e:  # noqa: BLE001 - recorded in the log and the state
                    log("".join(traceback.format_exception(e)).rstrip())
                    code = 1
                fh.write(f"\nFinished {spec.label} at {self.now().strftime(STAMP)} (exit code {code})\n")
            if spec.keep_lines:
                _trim(path, spec.keep_lines)
        except OSError:
            code = 1
        finally:
            with self._state_lock:
                st = self.state[key]
                st.running, st.last_finished, st.last_result = False, self.now().isoformat(timespec="seconds"), code
                st.last_warnings = warned
                if repeats is not None:
                    st.repeats = repeats
                if trigger == "schedule":
                    st.last_scheduled_finished = st.last_finished
                try:
                    self._save_state()
                finally:
                    lock.release()


def settle(out: Outcome, before: dict[str, int], keep: bool = False) -> tuple[int, int, dict[str, int], list[str]]:
    """The run's exit code, its number of warnings, the new repeat counts and
    the lines for the end of its log. A key this run did not report starts
    again from 0 (unless `keep`)."""
    repeats = dict(before) if keep else {}
    lines = [f"  [failed] {t}" for t in out.failures]
    warned, seen = 0, set()
    for w in out.warnings:
        if w.key is not None:
            if w.key in seen:
                continue
            seen.add(w.key)
            repeats[w.key] = n = before.get(w.key, 0) + 1
            if n >= REPEATS:
                lines.append(f"  [failed] {w.text} ({n} runs in a row)")
                continue
        lines.append(f"  [warning] {w.text}")
        warned += 1
    failed = out.failed or len(lines) > warned
    return (1 if failed else WARNED if warned else 0), warned, repeats, lines


def _trim(path: Path, keep: int) -> None:
    """The log's last `keep` lines."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    if len(lines) > keep:
        path.write_text("".join(lines[-keep:]), encoding="utf-8", newline="\n")


def rename_state(state_file: Path, renames: dict[str, str]) -> bool:
    """Move saved job state from an old job key to its new one (e.g. the
    combined `scout` job to `fetch`), once: only when the new key has no
    state yet. Returns True when the file changed."""
    path = Path(state_file)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    changed = False
    for old, new in renames.items():
        if old in data and new not in data:
            data[new] = data.pop(old)
            changed = True
    if changed:
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    return changed


def _weekday(d: datetime) -> str:
    return ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[d.weekday()]


def _at(day: datetime, hhmm: str) -> datetime:
    h, m = (int(x) for x in hhmm.split(":")[:2])
    return day.replace(hour=h, minute=m, second=0, microsecond=0)


def _parse(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None
