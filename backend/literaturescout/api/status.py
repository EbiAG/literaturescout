"""/api/status (Home payload) and /api/runs (job logs)."""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..services.digests import DigestSummary
from ..services.feeds import ReportSummary
from ..services.logs import JOBS, JobStatus, LogService, RunLog
from ..services.notes_index import NotesIndex
from ..services.pool import PoolDay
from ..services import setup_state
from ..services.scheduler import ScheduledJob, canonical_job
from ..services.zotero import ZoteroStatus
from . import digests as digests_api
from . import feeds as feeds_api
from . import jobs as jobs_api
from . import pool as pool_api
from . import zotero as zotero_api

router = APIRouter()
log = logging.getLogger(__name__)


async def _with_schedule(request: Request, jobs: list[JobStatus]) -> list[JobStatus]:
    """Attach the scheduler's view (next run, enabled) to each job. Never fails."""
    try:
        overview = await asyncio.to_thread(jobs_api._service(request).list)
    except Exception as e:  # noqa: BLE001 - the Home page must render without it
        log.warning("scheduler list failed: %s", e)
        return jobs
    by_job: dict[str, ScheduledJob] = {j.job: j for j in overview.jobs}
    for j in jobs:
        j.schedule = by_job.get(j.job)
    return jobs


def _logs(request: Request) -> LogService:
    svc = getattr(request.app.state, "logs", None)
    if svc is None:
        svc = LogService(request.app.state.config)
        request.app.state.logs = svc
    return svc


def _notes(request: Request) -> NotesIndex:
    idx = getattr(request.app.state, "notes", None)
    if idx is None:
        cfg = request.app.state.config
        idx = NotesIndex(cfg.notes_dir)
        request.app.state.notes = idx
    return idx


def _nothing_fetched(run) -> bool:
    """A Fetch feeds run before any feed was added (a new install's first catch-up run): not the first run yet."""
    return any("No feeds yet" in (line or "") for line in [run.summary, *(run.tail or [])])


class FeedCell(BaseModel):
    url: str
    name: str
    status: int
    ok: bool


class FeedsToday(BaseModel):
    report: ReportSummary | None
    cells: list[FeedCell]  # active feeds in file order, from the latest report
    ok: int
    failing: int
    codes: dict[str, int]  # "403" -> 5


class SetupLLM(BaseModel):
    mode: str                       # local | api | cli
    provider: str                   # api mode: the provider's name from the base URL
    model: str                      # the model in use (cli_model in cli mode)
    key_found: bool | None = None   # api mode only: a key in the environment or the store
    tested: bool = False            # these settings passed Test, or a digest or note was written with the model


class SetupStatus(BaseModel):
    """What a first-time user still has to set: the facts
    behind Home's setup list, shown until the first run has happened."""

    ever_ran: bool                  # a job has run, or a digest or pool day exists
    welcomed: bool = True           # the welcome was answered (or the app had run before it existed)
    feeds: int
    feeds_active: int
    interests: int                  # topics on the Interests page
    llm: SetupLLM
    embeddings_mode: str            # off | local | endpoint
    embeddings_model: str


class HomeStatus(BaseModel):
    jobs: list[JobStatus]
    any_failed: bool
    latest_digest: DigestSummary | None
    today: str
    zotero: ZoteroStatus
    notes_total: int
    notes_without_summary: int  # notes made from the reader's highlights, the model's summary not written yet
    papers_with_note: int  # notes grouped by paper (an older `_reading` file and the note are one paper), as on Papers
    feeds: FeedsToday
    pool: PoolDay | None = None  # the newest pool day (in-app scout), for "N fetched" and fetch mode
    modules: dict = {}  # {"scout": mode, "notes": bool}
    setup: SetupStatus | None = None


class RunsResponse(BaseModel):
    jobs: list[JobStatus]


@router.get("/status", response_model=HomeStatus)
async def home_status(request: Request):
    from datetime import date

    logs = _logs(request)
    cfg = request.app.state.config
    digest = cfg.scout.mode != "fetch"
    on = {"fetch": True, "digest": digest, "papernotes": cfg.notes.enabled, "autocommit": cfg.autocommit.enabled}
    jobs = [j for j in await _with_schedule(request, logs.all_status()) if on.get(j.job, True)]  # only the jobs switched on
    digests = digests_api._service(request)
    idx = digests.index()
    latest = idx.days[0] if idx.days else None

    zsvc = zotero_api._service(request)
    notes = _notes(request).all()

    feeds_svc = feeds_api._service(request)
    overview = feeds_svc.overview()
    cells = [
        FeedCell(url=f.url, name=f.name, status=f.status or 0, ok=bool(f.ok))
        for s in overview.sections
        for f in s.feeds
        if f.in_report and not f.paused
    ]
    codes: dict[str, int] = {}
    for c in cells:
        if not c.ok:
            k = str(c.status) if c.status else "error"
            codes[k] = codes.get(k, 0) + 1

    pool = _latest_pool(request)
    return HomeStatus(
        jobs=jobs,
        any_failed=any(j.last and not j.last.ok and not j.last.running for j in jobs),
        latest_digest=latest,
        today=date.today().isoformat(),
        zotero=zsvc.status(),
        notes_total=len(notes),
        notes_without_summary=sum(not n.summary for n in notes),
        papers_with_note=len({n.citekey or n.zotero_key or n.doi or n.stem for n in notes}),
        feeds=FeedsToday(
            report=overview.report,
            cells=cells,
            ok=sum(c.ok for c in cells),
            failing=sum(not c.ok for c in cells),
            codes=codes,
        ),
        pool=pool,
        modules={"scout": request.app.state.config.scout.mode, "notes": request.app.state.config.notes.enabled},
        setup=_setup(request, overview, jobs, has_output=latest is not None or pool is not None or bool(notes), model_used=latest is not None or bool(notes)),
    )


def _setup(request: Request, overview, jobs: list[JobStatus], has_output: bool, model_used: bool) -> SetupStatus:
    """The setup facts. Never fails: a key look-up error counts as no key."""
    from literaturescout_pipeline.llm.keys import key_source

    from . import settings as settings_api

    cfg = request.app.state.config
    feeds = [f for s in overview.sections for f in s.feeds]
    provider, key_found, tested = "", None, model_used
    model = cfg.llm.cli_model if cfg.llm.mode == "cli" else cfg.llm.model
    saved = setup_state.read(cfg)
    try:
        s = settings_api._llm_settings(request)
        tested = tested or saved.get("llm_tested") == setup_state.llm_fingerprint(s)
        if cfg.llm.mode == "api":
            provider = s.provider
            key_found = key_source(s.api_key_env, s.provider).found
    except Exception as e:  # noqa: BLE001 - Home renders without it
        log.warning("model status failed: %s", e)
        key_found = False if cfg.llm.mode == "api" else None
    # the Digest follows Fetch feeds, so its run after an empty fetch is not a first run either
    ever_ran = has_output or any(j.last is not None and j.job != "digest" and not _nothing_fetched(j.last) for j in jobs)
    return SetupStatus(
        ever_ran=ever_ran,
        welcomed=ever_ran or bool(saved.get("welcomed")),
        feeds=len(feeds),
        feeds_active=sum(not f.paused for f in feeds),
        interests=len(cfg.embeddings.themes),
        llm=SetupLLM(mode=cfg.llm.mode, provider=provider, model=model, key_found=key_found, tested=tested),
        embeddings_mode=cfg.embeddings.mode,
        embeddings_model=cfg.embeddings.model,
    )


def _latest_pool(request: Request) -> PoolDay | None:
    try:
        days = pool_api._service(request).days()
    except Exception as e:  # noqa: BLE001 - Home renders without it
        log.warning("pool index failed: %s", e)
        return None
    return days[0] if days else None


@router.get("/runs", response_model=RunsResponse)
async def runs(request: Request):
    return RunsResponse(jobs=await _with_schedule(request, _logs(request).all_status()))


@router.get("/runs/{job}", response_model=JobStatus)
async def run(job: str, request: Request):
    job = canonical_job(job)  # `scout`, from a page opened before the split, is `fetch`
    if job not in JOBS:
        raise HTTPException(404, f"Unknown job {job}")
    return _logs(request).status(job)


@router.get("/runs/{job}/log", response_model=RunLog)
async def run_log(job: str, request: Request, run: str | None = None):
    """One run's whole log (`run` is a run id from `runs`; empty is the newest)."""
    job = canonical_job(job)
    if job not in JOBS:
        raise HTTPException(404, f"Unknown job {job}")
    return _logs(request).run_log(job, run)
