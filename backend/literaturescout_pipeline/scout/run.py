"""
The nightly scout as two jobs:

    Fetch feeds:  fetch -> pool file (every paper `fetched`) -> run report
                  [-> the waiting list, when the digest is on]
    Digest:       waiting list -> rank [-> screen] -> digest + sidecar
                  -> results into the pool files -> the latest run report

`ScoutContext.mode` is the Digest setting:

- `fetch` (Off): feeds only; every paper stays `fetched`, no digest, no list.
- `embeddings` (Ranked): the ranking orders the waiting papers; the kept
  papers become the digest in fit order, no language model.
- `model` (Screened): ranked first, then the model screens the top papers.

The waiting list is `daily_batch.json`: each Fetch feeds run adds its new
papers (each entry noting the pool file it came from as `pool`); only a
successful digest clears it, so every fetched paper reaches exactly one
digest. `run_scout` runs the two in a row (the CLI and the tests).

Every path and setting comes in through `ScoutContext`; the language model
and the embedder are built by injectable factories so the run can be tested
offline. Files written: the pool file, the waiting list and the tracker by
the fetch; the digest and its sidecar in `feeds_dir`, the day's vectors under
`embeddings_dir` and the results in the pool files by the digest. The run
report under `state_dir` (contracts/run-report.md) is the fetch's; the digest
adds its keys to the latest one.
"""

from __future__ import annotations

import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import NoReturn

from .. import resources
from ..embeddings import EmbeddingSettings, make_embedder, rank_pool
from ..embeddings import store as embed_store
from ..llm import LLMSettings, LLMUnavailable, make_llm
from ..settings import PipelineSettings
from . import prompts
from .digest_write import render_digest, render_ranked_digest, write_digest
from .fetch import FetchSettings, add_waiting, fetch, load_waiting, write_json
from .pool import apply_fates, build_pool, prune_pool, write_pool
from .scoring import score_papers
from .sidecar import build_sidecar, write_sidecar

Log = Callable[[str], None]
MODES = ("fetch", "embeddings", "model")
NOTHING_WAITING = "No new papers since the last digest; nothing to rank or screen."


class ScoutAborted(Exception):
    """The digest stopped before it was written; the waiting list is kept."""


@dataclass
class ScoutContext:
    paths: PipelineSettings
    fetch: FetchSettings
    llm: LLMSettings
    embeddings: EmbeddingSettings = field(default_factory=EmbeddingSettings)
    mode: str = "model"  # fetch | embeddings | model
    rubric: str = prompts.DEFAULT_RUBRIC
    scoring_instructions: str | None = None  # a user's own instruction template; None = the default
    starting_tags: list[str] = field(default_factory=list)  # tags to prefer until the digests have their own (a template's)
    embeddings_dir: Path | None = None  # vectors + fits per day (<app_state>/embeddings)
    pool_dir: Path | None = None  # the day's pool (<app_state>/pool); None = not written
    prune_days: int = 90  # run reports and vectors
    pool_days: int = 90
    limit: int = 0  # testing: digest only the first N waiting papers
    log: Log = lambda s: None
    now: Callable[[], datetime] = datetime.now
    llm_factory: Callable = make_llm
    embedder_factory: Callable = make_embedder
    gpu_probe: Callable = resources.gpu_memory  # free GPU memory when the digest starts (log + report)
    placement_probe: Callable = resources.embedder_placement  # where the ranking's model ran (log + report)
    get: Callable | None = None  # HTTP for feeds (tests)
    get_json: Callable | None = None  # HTTP for enrichment (tests)
    rng: random.Random | None = None
    on_digest: Callable[[Path, str], dict | None] | None = None  # called with (digest path, day) once written; e.g. the e-mail. A dict it returns is the report's `email`

    @property
    def batch_file(self) -> Path:
        """The waiting list."""
        return (self.paths.staging_dir or self.paths.state_dir or Path(".")) / "daily_batch.json"

    @property
    def report_dir(self) -> Path:
        return (self.paths.state_dir or Path(".")) / "scout_reports"

    @property
    def report_latest(self) -> Path:
        return (self.paths.state_dir or Path(".")) / "scout_report_latest.json"


def run_scout(ctx: ScoutContext) -> dict:
    """Fetch feeds, then the digest unless it is off. Returns the run report
    as written. Raises ScoutAborted when the digest failed (the fetch is
    saved, the papers stay waiting)."""
    report = run_fetch(ctx)
    if ctx.mode == "fetch":
        return report
    part = run_digest(ctx)
    return merge_report(report, part) if part.get("digest") else report


# ------------------------------------------------------------------- fetch --
def run_fetch(ctx: ScoutContext) -> dict:
    """Fetch, de-duplicate and enrich; save the pool file (every paper
    `fetched`), the waiting list (digest on), the tracker and the run report.
    Returns the report."""
    _check_mode(ctx)
    log = ctx.log
    started = ctx.now()
    day = started.strftime("%Y-%m-%d")
    digest_on = ctx.mode != "fetch"
    log(">>> Stage 1: fetch + dedup + enrich ...")
    t0 = time.monotonic()
    from . import checks

    checks.ensure_state(ctx.fetch.checks_file, ctx.report_dir)
    result = fetch(ctx.fetch, get=ctx.get, get_json=ctx.get_json, log=log, now=started)
    stages = {"fetch": round(time.monotonic() - t0, 1)}
    report = {
        "schema": 1,
        "started": started.isoformat(timespec="seconds"),
        "finished": None,
        "mode": "fetch",  # the digest sets its own when it adds its part
        "stages": stages,  # seconds per stage
        "feeds": result.feeds,
        "totals": {
            "feeds": len(result.feeds),
            # OK = answered 200 and nothing went wrong afterwards (0 entries, parse failure)
            "ok": sum(1 for f in result.feeds if f["status"] == 200 and not f["error"]),
            "failed": sum(1 for f in result.feeds if f["status"] != 200 or f["error"]),
            "discovered": sum(f["new"] for f in result.feeds),  # before enrichment
            "dropped_dupes": result.dropped_dupes,  # known under their canonical DOI
            "new_papers": len(result.papers),  # = discovered - dropped_dupes: the pool below
            "title_only": result.title_only,
            "sent_to_claude": 0,  # the key name is historical: candidates sent to the model
            "cut": 0,
            "audit": 0,
        },
    }
    # the pool file first, so the waiting entries can name it; the list before
    # the tracker, so a paper the tracker knows is always on the list
    pool_name = _write_pool(ctx, report, build_pool(day, started, "fetch", result.papers))
    waiting = None
    if digest_on and result.papers:
        try:
            waiting = len(add_waiting(ctx.batch_file, [{**p, "pool": pool_name} if pool_name else p for p in result.papers]))
        except OSError as e:
            log(f"  [!] Could not add the new papers to the list waiting for the digest: {e}")
    elif digest_on:
        waiting = len(load_waiting(ctx.batch_file))
    write_json(ctx.fetch.tracker, result.seen)
    # the set-aside papers are in the pool and the tracker now: the checks start a new list
    try:
        checks.save_state(ctx.fetch.checks_file, result.checks)
        if result.held:
            checks.clear_held(ctx.fetch.held_file)
    except OSError as e:
        log(f"  [!] Could not update the hourly checks' record: {e}")

    if not result.papers:
        log("No new papers today." + (f" {waiting} paper(s) waiting for the digest." if waiting else ""))
    elif not digest_on:
        log(f"Daily Summary: Processed feeds, {len(result.papers)} new paper(s) fetched (Digest is off).")
    else:
        log(f"Daily Summary: Processed feeds, {len(result.papers)} new paper(s) fetched, {waiting or 0} waiting for the digest.")
    _finish_report(ctx, report)
    log("Done.")
    return report


# ------------------------------------------------------------------ digest --
def run_digest(ctx: ScoutContext) -> dict:
    """Rank, or rank and screen, the papers waiting for the digest; write the
    digest, its sidecar, the day's vectors; call `on_digest`; write the
    results into the pool files; add the digest's keys to the latest run
    report; clear the list. Returns those keys ({} when nothing was waiting,
    `{"waiting_for": ...}` when the setup is incomplete). Raises ScoutAborted
    when it failed; the list and the pool files are untouched then."""
    _check_mode(ctx)
    log = ctx.log
    mode = ctx.mode
    if mode == "fetch":
        log("The digest is off; nothing to rank or screen.")
        return {}
    entries = load_waiting(ctx.batch_file)
    if not entries:
        log(NOTHING_WAITING)
        return {}
    if ctx.embeddings.mode == "off":
        log(f"Daily Summary: The digest waits for the ranking model; {len(entries)} paper(s) waiting for the digest. Choose where it runs in Settings → Ranking.")
        return {"waiting_for": "ranking model"}
    if not ctx.embeddings.themes:
        log(f"Daily Summary: The digest waits for your interests; {len(entries)} paper(s) waiting for the digest. Add some in Settings → Interests.")
        return {"waiting_for": "interests"}

    started = ctx.now()
    day = started.strftime("%Y-%m-%d")
    batch = entries[: ctx.limit] if ctx.limit else entries
    pool = [{k: v for k, v in e.items() if k != "pool"} for e in batch]
    sources = [e.get("pool") if isinstance(e.get("pool"), str) else None for e in batch]
    gpus = _probe(ctx.gpu_probe)
    if gpus:
        log(resources.gpu_line(gpus))
    stages: dict[str, float] = {}
    part: dict = {"digest_started": started.isoformat(timespec="seconds"), "mode": mode, "stages": stages, "resources": {"gpu": gpus}, "digest_papers": len(pool)}

    # ---- rank ---------------------------------------------------------------
    log(f">>> Stage 2: ranking {len(pool)} paper(s) with {ctx.embeddings.model} ({len(ctx.embeddings.themes)} interests)")
    try:
        t1 = time.monotonic()
        embedder = ctx.embedder_factory(ctx.embeddings)
        ranking, vecs = rank_pool(
            embedder, pool, ctx.embeddings.themes, ctx.embeddings.top_n, ctx.embeddings.audit_sample, ctx.embeddings.protect_title_only, ctx.embeddings.batch_size, ctx.rng
        )
    except Exception as e:  # noqa: BLE001 - any embedder failure: the papers wait for the next digest
        _fail(ctx, f"Ranking failed: {str(e)[:200]}")
    embed_label = embedder.label
    audit_idx = set(ranking.audit) if mode == "model" else set()
    spot = f", {len(audit_idx)} lower-ranked paper(s) added as spot checks" if audit_idx else ""  # spot checks only when a model screens
    log(f">>> Ranking kept {len(ranking.kept)} of {len(pool)} (cutoff {ranking.cutoff}){spot}.")
    stages["prefilter"] = round(time.monotonic() - t1, 1)
    placement = _probe(lambda: ctx.placement_probe(ctx.embeddings, embedder))
    part["resources"]["embedder"] = placement
    if line := resources.placement_line(placement, gpus):
        log(line)
    if ctx.embeddings_dir is not None:
        try:
            embed_store.save(ctx.embeddings_dir, day, pool, vecs, ranking, embed_label)
            embed_store.prune(ctx.embeddings_dir, ctx.prune_days)
        except OSError as e:
            log(f"  [!] Could not save the day's vectors: {e}")

    # ---- Ranked: the ranking is the digest ------------------------------------
    if mode == "embeddings":
        text = render_ranked_digest(day, pool, ranking, embed_label)
        digest_path = write_digest(ctx.paths.feeds_dir, day, text)
        write_sidecar(digest_path, build_sidecar(day, None, embed_label, pool, ranking, embed_label))
        _after_digest(ctx, digest_path, day, part)
        part.update(digest=digest_path.name, keep=len(ranking.kept), maybe=0, unscored=0, model=embed_label)
        part["prefilter"] = {"model": embed_label, "pool": len(pool), "kept": len(ranking.kept), "cutoff": ranking.cutoff, "misses": None}
        _apply(ctx, sources, build_pool(day, started, "embeddings", pool, embed_label=embed_label, digest=digest_path.name, ranking=ranking))
        log(f"Daily Summary: Ranked {len(pool)} paper(s) by fit to your interests and saved {len(ranking.kept)} to the digest.")
        return _close(ctx, part, entries, batch)

    # ---- Screened: the model reads the top papers -------------------------------
    candidates = [pool[i] for i in ranking.kept + ranking.audit]
    part["totals"] = {"sent_to_claude": len(candidates), "cut": len(pool) - len(candidates) + len(audit_idx), "audit": len(audit_idx)}
    try:
        llm = ctx.llm_factory(ctx.llm, task="scoring")
    except LLMUnavailable as e:
        _fail(ctx, f"The language model is unavailable: {e}")
    log(f">>> Stage 3: screening {len(candidates)} paper(s) with {llm.label} ...")
    t2 = time.monotonic()
    try:
        run = score_papers(llm, candidates, rubric=ctx.rubric, context_tokens=ctx.llm.context_tokens, log=log, instructions=ctx.scoring_instructions, tags=prompts.digest_tags(ctx.paths.feeds_dir) or ctx.starting_tags)
    except LLMUnavailable as e:
        _fail(ctx, f"The language model is unavailable: {e}")
    stages["score"] = round(time.monotonic() - t2, 1)
    part["scoring"] = {"calls": run.calls, "batches": run.batches, "retries": run.retries, "timeouts": run.timeouts, "splits": run.splits}
    if run.calls and not run.scored and run.unscored:
        _fail(ctx, "The language model answered nothing usable.")

    text = render_digest(day, run, llm.label)
    digest_path = write_digest(ctx.paths.feeds_dir, day, text)
    by_key = {_key(s.paper): s.score for s in run.scored}
    audit_scored = {i: by_key.get(_key(pool[i])) for i in ranking.audit if _key(pool[i]) in by_key}
    sidecar = build_sidecar(day, run, llm.label, pool, ranking, embed_label, audit_scored)
    write_sidecar(digest_path, sidecar)
    _after_digest(ctx, digest_path, day, part)
    c = run.counts
    part.update(digest=digest_path.name, keep=c["keep"], maybe=c["maybe"], unscored=c["unscored"], model=llm.label)
    part["prefilter"] = {"model": embed_label, "pool": len(pool), "kept": len(ranking.kept), "cutoff": ranking.cutoff, "misses": sidecar["prefilter"]["misses"]}
    _apply(ctx, sources, build_pool(day, started, "model", pool, model=llm.label, embed_label=embed_label, digest=digest_path.name, ranking=ranking, run=run))
    log(f"Daily Summary: Screened {len(candidates)} of {len(pool)} paper(s) with the language model and saved {c['keep'] + c['maybe']} to the digest.")
    return _close(ctx, part, entries, batch)


def merge_report(report: dict, part: dict) -> dict:
    """The run report with the digest's keys added: `stages`, `totals` and
    `resources` merged key by key, the rest set. `finished` stays the fetch's."""
    out = dict(report)
    for k, v in part.items():
        if k in ("stages", "totals", "resources") and isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        elif k != "finished":
            out[k] = v
    return out


# ----------------------------------------------------------------- helpers --
def _check_mode(ctx: ScoutContext) -> None:
    if ctx.mode not in MODES:
        raise ValueError(f"scout mode must be one of {MODES}, not {ctx.mode!r}")


def _probe(fn):
    """A resource reading (GPU memory, model placement) never fails the run."""
    try:
        return fn()
    except Exception:  # noqa: BLE001
        return None


def _after_digest(ctx: ScoutContext, digest_path: Path, day: str, part: dict) -> None:
    """Run `on_digest`; what it returns (the e-mail's outcome) goes into the
    report's digest part as `email`."""
    if ctx.on_digest is None:
        return
    try:
        result = ctx.on_digest(digest_path, day)
    except Exception as e:  # noqa: BLE001 - the digest is written; a mail failure must not fail the run
        ctx.log(f"  [!] after-digest step failed: {str(e)[:200]}")
        return
    if isinstance(result, dict):
        part["email"] = result


def _write_pool(ctx: ScoutContext, report: dict, data: dict) -> str | None:
    """Save the fetch's pool file; its name, or None when there is no pool
    folder or the write failed."""
    if ctx.pool_dir is None:
        return None
    try:
        path = write_pool(ctx.pool_dir, data)
        prune_pool(ctx.pool_dir, ctx.pool_days, ctx.now())
        report["pool"] = path.name
        return path.name
    except OSError as e:
        ctx.log(f"  [!] Could not save the fetched papers: {e}")
        return None


def _apply(ctx: ScoutContext, sources: list[str | None], data: dict) -> None:
    if ctx.pool_dir is None or not any(sources):
        return
    try:
        apply_fates(ctx.pool_dir, sources, data)
    except OSError as e:
        ctx.log(f"  [!] Could not save the digest's results with the fetched papers: {e}")


def _fail(ctx: ScoutContext, why: str) -> NoReturn:
    ctx.log(f"  [!] {why.rstrip('.')}. The papers stay waiting for the next digest.")
    raise ScoutAborted(why)


def _close(ctx: ScoutContext, part: dict, entries: list[dict], batch: list[dict]) -> dict:
    """The digest is written: its keys into the latest run report, then the
    list cleared (what a test limit left out stays)."""
    part["digest_finished"] = ctx.now().isoformat(timespec="seconds")
    _add_to_report(ctx, part)
    rest = entries[len(batch) :]
    try:
        if rest:
            write_json(ctx.batch_file, rest)
        else:
            _remove(ctx.batch_file)
    except OSError as e:
        ctx.log(f"  [!] Could not clear the list waiting for the digest: {e}")
    ctx.log("Done.")
    return part


def _add_to_report(ctx: ScoutContext, part: dict) -> None:
    """Add the digest's keys to the latest run report and to its history file
    (same `started`), so Feeds, Home and Runs keep reading one report a day."""
    try:
        report = json.loads(ctx.report_latest.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return
    if not isinstance(report, dict) or not report.get("started"):
        return
    merged = merge_report(report, part)
    try:
        stamp = datetime.fromisoformat(report["started"]).strftime("%Y-%m-%d_%H%M%S")
        hist = ctx.report_dir / f"{stamp}.json"
        if hist.is_file():
            write_json(hist, merged)
        write_json(ctx.report_latest, merged)
    except (OSError, ValueError) as e:
        ctx.log(f"  [!] Could not add the digest to the run report: {e}")


def _finish_report(ctx: ScoutContext, report: dict) -> None:
    finished = ctx.now()
    report["finished"] = finished.isoformat(timespec="seconds")
    try:
        ctx.report_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.fromisoformat(report["started"]).strftime("%Y-%m-%d_%H%M%S")
        write_json(ctx.report_dir / f"{stamp}.json", report)
        write_json(ctx.report_latest, report)
        cutoff = (finished - timedelta(days=ctx.prune_days)).strftime("%Y-%m-%d")
        for p in ctx.report_dir.glob("*.json"):
            if p.name[:10] < cutoff:
                p.unlink(missing_ok=True)
    except OSError as e:
        ctx.log(f"  [!] Could not write the run report: {e}")


def _remove(path: Path) -> None:
    try:
        Path(path).unlink()
    except OSError:
        pass


def _key(p: dict) -> str:
    return (p.get("doi") or "").lower() or " ".join((p.get("title") or "").lower().split())
