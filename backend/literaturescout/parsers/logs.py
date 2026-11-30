"""
Job log parser (contracts/logs.md): splits a launcher log into runs framed
by `Starting <job> at <DATE> <TIME>` / `Finished <job> at ... (exit code N)`
banners and pulls one summary line and the last error-like line out of
each run. An in-app run with warnings ends with `  [warning] <text>` lines
and exit code 2: it is OK, with those warnings.
"""

from __future__ import annotations

import re
from datetime import datetime

from pydantic import BaseModel, Field

START_RE = re.compile(r"^Starting (?P<job>.+?) at (?P<stamp>.+?)\s*$")
FINISH_RE = re.compile(r"^Finished (?P<job>.+?) at (?P<stamp>.+?)\s*\(exit code (?P<code>-?\d+)\)\s*$")
# Windows %DATE% %TIME% in the machine's locale, e.g. "07-Nov-26  8:00:02.11",
# "Fri 07/11/2026 8:00:02.11", "2026-11-07 08:00:02,11".
STAMP_FORMATS = (
    "%d-%b-%y %H:%M:%S.%f",
    "%d-%b-%Y %H:%M:%S.%f",
    "%a %d/%m/%Y %H:%M:%S.%f",
    "%d/%m/%Y %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S.%f",
    "%d.%m.%Y %H:%M:%S.%f",
    "%d-%b-%y %H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
)

SUMMARY_PATTERNS = (
    re.compile(r"^Window .*: \d+ digest\(s\), \d+ (KEEP|kept), \d+ (MAYBE|maybe)"),  # older logs say KEEP / MAYBE
    re.compile(r"^Daily Summary: "),
    re.compile(r"^No new papers"),
    re.compile(r"^\[paper notes\] done"),
    re.compile(r"^\d+ item\(s\) tagged"),
    re.compile(r"^Committed: "),
    re.compile(r"^Nothing to commit"),
    re.compile(r"^\s+\d+ unchanged(, \d+ updated)?"),
)
ERROR_PATTERNS = (
    re.compile(r"^\w*(Error|Exception)\b.*:", re.IGNORECASE),  # "AttributeError: ...", "pyzotero.zotero_errors.HTTPError..."
    re.compile(r"^(pyzotero|requests)\.\w+\.\w*Error"),
    re.compile(r"^\s*\[!\]"),
    re.compile(r"^\s*\[(error|fail|failed)\]", re.IGNORECASE),
    re.compile(r"^(fatal|error):", re.IGNORECASE),
    re.compile(r"Claude returned|usage limit|login|Traceback", re.IGNORECASE),
)
WARNING_RE = re.compile(r"^\s*\[warning\] (?P<text>.+)$")
WARNED = 2  # literaturescout_pipeline.jobs.WARNED
NOISE_RE = re.compile(r"^(warning: in the working copy|\s*$|=+\s*$)")


class RunSummary(BaseModel):
    job: str
    job_label: str
    started: str | None
    finished: str | None
    started_raw: str
    finished_raw: str | None
    duration_seconds: int | None
    exit_code: int | None
    ok: bool
    running: bool
    summary: str | None
    error: str | None
    warnings: list[str] = Field(default_factory=list)  # an OK run's warnings (exit code 2), without the marker
    tail: list[str]
    lines: list[str] = Field(default_factory=list, exclude=True)  # the whole run, for /api/runs/{job}/log only


def parse_stamp(raw: str) -> datetime | None:
    s = re.sub(r"\s+", " ", raw.strip())
    s = s.replace(",", ".")
    # a one-digit hour after the date: "07-Nov-26 8:00:02.11" is fine for %H
    for fmt in STAMP_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def parse_log(text: str, job: str, tail_lines: int = 60) -> list[RunSummary]:
    """All runs in the text, oldest first. A Starting banner without a
    Finished banner is `running` if it is the last run, else a crash."""
    runs: list[dict] = []
    cur: dict | None = None
    for raw_line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.rstrip()
        m = START_RE.match(line)
        if m:
            if cur is not None:
                runs.append(cur)
            cur = {"label": m.group("job"), "started_raw": m.group("stamp"), "finished_raw": None,
                   "exit_code": None, "lines": []}
            continue
        m = FINISH_RE.match(line)
        if m and cur is not None:
            cur["finished_raw"] = m.group("stamp")
            cur["exit_code"] = int(m.group("code"))
            runs.append(cur)
            cur = None
            continue
        if cur is not None and not re.fullmatch(r"=+\s*", line):
            cur["lines"].append(line)
    if cur is not None:
        cur["unfinished"] = True
        runs.append(cur)

    out: list[RunSummary] = []
    for i, r in enumerate(runs):
        started = parse_stamp(r["started_raw"])
        finished = parse_stamp(r["finished_raw"]) if r["finished_raw"] else None
        duration = int((finished - started).total_seconds()) if started and finished else None
        if duration is not None and duration < 0:
            duration = None
        lines = [ln for ln in r["lines"] if ln.strip()]
        running = bool(r.get("unfinished")) and i == len(runs) - 1
        exit_code = r["exit_code"]
        warnings = [m.group("text") for ln in lines if (m := WARNING_RE.match(ln))]
        ok = exit_code == 0 or (exit_code == WARNED and bool(warnings))
        summary = _summary_line(lines, job)
        error = _error_line(lines) if not ok else None
        out.append(
            RunSummary(
                job=job,
                job_label=r["label"],
                started=started.isoformat(timespec="seconds") if started else None,
                finished=finished.isoformat(timespec="seconds") if finished else None,
                started_raw=r["started_raw"],
                finished_raw=r["finished_raw"],
                duration_seconds=duration,
                exit_code=exit_code,
                ok=ok,
                running=running,
                summary=summary,
                error=error,
                warnings=warnings if ok else [],
                tail=lines[-tail_lines:],
                lines=lines,
            )
        )
    return out


def _summary_line(lines: list[str], job: str) -> str | None:
    picked: dict[int, str] = {}
    for ln in lines:
        for i, pat in enumerate(SUMMARY_PATTERNS):
            if pat.search(ln) and i not in picked:
                picked[i] = ln.strip()
    if not picked:
        return None
    # Prefer the most specific line for each job.
    # fetch: its own log and the older combined job's (scout.log); digest: "Daily Summary: ..." or "No new papers since the last digest ..."
    order = {"fetch": (0, 1, 2), "digest": (1, 2), "scout": (0, 1, 2), "papernotes": (3, 4, 7), "autocommit": (5, 6)}.get(job, tuple(range(8)))
    for i in order:
        if i in picked:
            return picked[i]
    return next(iter(picked.values()))


def _error_line(lines: list[str]) -> str | None:
    last = None
    for ln in lines:
        if NOISE_RE.match(ln):
            continue
        if any(p.search(ln) for p in ERROR_PATTERNS) and not ln.lstrip().startswith("File "):
            last = ln.strip()
    return last.removeprefix("[failed] ") if last else None  # a warning that came back too often: its text
