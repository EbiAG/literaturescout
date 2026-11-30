"""
Scout run reports (contracts/run-report.md), read from
`<local>/state/scout_report_latest.json` and `<local>/state/scout_reports/`.
Read-only. Before the first scout run there are no reports and every query
returns None / empty.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from statistics import median

from pydantic import BaseModel, ConfigDict, Field

log = logging.getLogger(__name__)


class FeedReport(BaseModel):
    url: str
    title: str | None = None
    status: int = 0
    entries: int = 0
    new: int = 0
    error: str | None = None
    seconds: float | None = None
    missing_at: str | None = None  # a check or the run found none of its papers known (contracts/run-report.md)
    missing_entries: int = 0

    @property
    def ok(self) -> bool:
        """Answered 200 and nothing went wrong afterwards (0 entries, parse
        failure); the pipeline's `totals.ok` counts the same way."""
        return self.status == 200 and not self.error


class ScoutReport(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    schema_version: int = Field(default=1, alias="schema")
    started: str
    finished: str | None = None
    feeds: list[FeedReport] = []
    totals: dict[str, int] = {}
    digest: str | None = None
    keep: int | None = None
    maybe: int | None = None
    mode: str | None = None
    model: str | None = None
    error: str | None = None
    capped: int | None = None  # the prefilter failed: only this many papers went to the model
    stages: dict[str, float] | None = None  # seconds per stage
    digest_started: str | None = None  # the Digest job's part, added to the Fetch feeds run's report
    digest_finished: str | None = None
    resources: dict | None = None  # {"gpu": [...], "embedder": {"where": gpu|cpu|split, ...}}
    email: dict | None = None  # the Digest's daily mail: {"sent", "recipients", "error"}; absent when not tried
    source: str | None = None  # file name, set by the reader


class RunsService:
    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self._cache: dict[Path, tuple[int, ScoutReport | None]] = {}

    def _load(self, path: Path) -> ScoutReport | None:
        try:
            st = path.stat()
        except OSError:
            return None
        hit = self._cache.get(path)
        if hit and hit[0] == st.st_mtime_ns:
            return hit[1]
        report: ScoutReport | None
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            report = ScoutReport.model_validate(data)
            report.source = path.name
        except (OSError, ValueError) as e:
            log.warning("unreadable run report %s: %s", path, e)
            report = None
        self._cache[path] = (st.st_mtime_ns, report)
        return report

    def latest(self) -> ScoutReport | None:
        latest = self._load(self.state_dir / "scout_report_latest.json")
        if latest is not None:
            return latest
        reports = self.reports(limit=1)
        return reports[0] if reports else None

    def reports(self, limit: int = 60) -> list[ScoutReport]:
        """Newest first, from the history folder."""
        folder = self.state_dir / "scout_reports"
        if not folder.is_dir():
            return []
        files = sorted((p for p in folder.glob("*.json") if p.is_file()), reverse=True)[:limit]
        out = []
        for p in files:
            r = self._load(p)
            if r is not None:
                out.append(r)
        return out

    def last_ok_by_url(self, limit: int = 60) -> dict[str, str]:
        """URL -> `started` of the newest report in which the feed was OK."""
        out: dict[str, str] = {}
        seen_latest = False
        latest = self.latest()
        reports = self.reports(limit)
        if latest is not None and (not reports or reports[0].started != latest.started):
            reports = [latest, *reports]
            seen_latest = True
        for r in reports:
            for f in r.feeds:
                if f.ok and f.url not in out:
                    out[f.url] = r.started
        del seen_latest
        return out


def email_failure(report: ScoutReport | None, since: str | None) -> str | None:
    """The message when the report's digest mail failed and that digest is
    from the Digest run that started at `since` (ISO, local) or later. None
    when the mail went out, was not tried, or the report's digest is older."""
    mail = report.email if report is not None else None
    if not isinstance(mail, dict) or mail.get("sent") is not False:
        return None
    if since:
        try:
            if not report.digest_started or datetime.fromisoformat(report.digest_started) < datetime.fromisoformat(since):
                return None
        except (TypeError, ValueError):
            return None
    return str(mail.get("error") or "The e-mail was not sent.")


# ---------------------------------------------------------------- the Home line --
def run_note(report: ScoutReport, history: list[ScoutReport]) -> str | None:
    """One sentence for Home when the last run deserves a look: the
    prefilter's model off the GPU, the cap after a failed prefilter, or a run far
    slower than the runs before it. None when there is nothing to say."""
    parts = []
    res = report.resources or {}
    emb = res.get("embedder") or {}
    gpus = res.get("gpu") or []
    free = f"; the GPU had {gpus[0]['free_gb']} GB free" if gpus and gpus[0].get("free_gb") is not None else ""
    if emb.get("where") in ("cpu", "split"):
        took = (report.stages or {}).get("prefilter")
        where = "partly on the CPU" if emb["where"] == "split" else "on the CPU"
        parts.append(f"the ranking ran {where}" + (f", {_took(took)}" if took else "") + free)
    if report.capped:
        parts.append(f"the ranking failed and only the first {report.capped} papers went to the language model")
    mine = _duration(report)
    past = [d for r in history if r.started != report.started and (d := _duration(r)) is not None]
    if mine is not None and len(past) >= 3:
        usual = median(past)
        if mine > 2 * usual and mine > 300:
            parts.append(f"the run took {_took(mine)}; it usually takes {_took(usual)}")
    if not parts:
        return None
    return "Last run: " + "; ".join(parts) + "."


def _duration(r: ScoutReport) -> float | None:
    """The time the run worked: the sum of its stages (fetch, ranking,
    screening), so the wait between Fetch feeds and the digest does not
    count; reports without stages: finished - started."""
    if r.stages:
        return float(sum(v for v in r.stages.values() if isinstance(v, int | float)))
    try:
        return (datetime.fromisoformat(r.finished) - datetime.fromisoformat(r.started)).total_seconds() if r.finished else None
    except (TypeError, ValueError):
        return None


def _took(seconds: float) -> str:
    return f"{seconds / 60:.0f} min" if seconds >= 90 else f"{seconds:.0f} s"
