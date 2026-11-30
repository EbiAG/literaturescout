"""/api/digests: dates with counts, one day's digest, the latest digest."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, timedelta

from fastapi import APIRouter, HTTPException, Request

from literaturescout_pipeline.embeddings import EmbeddingSettings

from ..services.day_embed import DEFAULT_FATES, DayEmbedService, MapResponse, RangeMapResponse
from ..services.digests import Digest, DigestIndex, DigestService, DigestSummary
from ..services.pipeline_jobs import embeddings_mapping
from ..services.pool import PoolDay
from ..services.zotero import ZoteroBadges
from . import feeds as feeds_api
from . import pool as pool_api
from . import status as status_api
from . import zotero as zotero_api

router = APIRouter(prefix="/digests")
log = logging.getLogger(__name__)


def _service(request: Request) -> DigestService:
    svc = getattr(request.app.state, "digests", None)
    if svc is None:
        cfg = request.app.state.config
        svc = DigestService(cfg.digests_dir)
        request.app.state.digests = svc
    return svc


class DigestResponse(Digest):
    prev: str | None
    next: str | None
    feed_names: dict[str, str]  # digest `Journal` (feed title) -> user display name
    zotero: dict[str, ZoteroBadges]  # paper DOI -> badges (only DOIs found in the index)
    notes: dict[str, str]  # paper DOI -> note stem (Has note)
    zotero_state: str  # "ok" | "stale" | "unavailable"
    pool: PoolDay | None = None  # the day's pool summary when the in-app scout wrote one (contracts/pool.md)


def _response(request: Request, svc: DigestService, d: Digest) -> DigestResponse:
    prev, nxt = svc.neighbours(d.date)
    feeds = feeds_api._service(request)
    names = feeds.display_names_by_title()
    d = d.model_copy(update={"papers": _with_feed_names(request, d, names, feeds.feed_titles())})
    journals = {p.journal for p in d.papers}
    dois = [p.doi for p in d.papers if p.doi]
    zsvc = zotero_api._service(request)
    zstatus = zsvc.status()
    state = "unavailable" if not zstatus.available else ("stale" if zstatus.stale else "ok")
    notes_by_doi = status_api._notes(request).by_doi()
    return DigestResponse(
        **d.model_dump(),
        prev=prev,
        next=nxt,
        feed_names={k: v for k, v in names.items() if k in journals},
        zotero=zsvc.badges_for(dois) if zstatus.available else {},
        notes={doi: notes_by_doi[doi].stem for doi in dois if doi in notes_by_doi},
        zotero_state=state,
        pool=_pool_summary(request, d.date),
    )


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"<[^>]+>", "", title).lower()).strip()


def _with_feed_names(request: Request, d: Digest, by_title: dict[str, str], feed_titles: set[str]) -> list:
    """Each paper's feed name. The day's pool knows the feed URL of every paper
    the scout fetched, so the user's name for that exact feed; for days
    without a pool, the name by feed title when that title is unique."""
    by_doi: dict[str, str] = {}
    by_paper_title: dict[str, str] = {}
    try:
        pool = pool_api._service(request).day(d.date, pool_api._names(request))
    except Exception as e:  # noqa: BLE001 - the digest renders without it
        log.warning("pool names failed for %s: %s", d.date, e)
        pool = None
    for p in pool.papers if pool else []:
        if not p.feed_name:
            continue
        if p.doi:
            by_doi[p.doi.lower()] = p.feed_name
        by_paper_title[_title_key(p.title)] = p.feed_name
    out = []
    for p in d.papers:
        name = (by_doi.get(p.doi.lower()) if p.doi else None) or by_paper_title.get(_title_key(p.title)) or by_title.get(p.journal)
        out.append(p.model_copy(update={"feed_name": name, "journal_is_feed": p.journal in feed_titles}))
    return out


def _pool_summary(request: Request, day: str) -> PoolDay | None:
    try:
        return pool_api._service(request).summary(day)
    except Exception as e:  # noqa: BLE001 - the digest renders without it
        log.warning("pool summary failed for %s: %s", day, e)
        return None


@router.get("", response_model=DigestIndex)
async def list_digests(request: Request):
    """Digest days plus pool-only days (fetch mode wrote no digest), so the
    calendar and the latest-day redirect know about them."""
    idx = _service(request).index()
    try:
        pool_days = pool_api._service(request).days()
    except Exception as e:  # noqa: BLE001
        log.warning("pool index failed: %s", e)
        pool_days = []
    have = {d.date for d in idx.days}
    extra = [DigestSummary(date=p.date, keep=0, maybe=0, title_only=0, files=[], pool_only=True) for p in pool_days if p.date not in have]
    if not extra:
        return idx
    days = sorted([*idx.days, *extra], key=lambda d: d.date, reverse=True)
    return DigestIndex(days=days, latest=days[0].date, first=days[-1].date)


# ---- across days; before /{day} so "map" is not read as a day ----
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
RANGE_MAX_DAYS = 400


def _range(start: str | None, end: str | None) -> tuple[str, str]:
    """Defaults: end = today, start = 13 days before end; checked and capped."""
    end_s = end or date.today().isoformat()
    if not _DAY_RE.match(end_s):
        raise HTTPException(422, "Enter the dates as YYYY-MM-DD.")
    start_s = start or (date.fromisoformat(end_s) - timedelta(days=13)).isoformat()
    if not _DAY_RE.match(start_s):
        raise HTTPException(422, "Enter the dates as YYYY-MM-DD.")
    if start_s > end_s:
        raise HTTPException(422, "The From date must be before the To date.")
    if (date.fromisoformat(end_s) - date.fromisoformat(start_s)).days >= RANGE_MAX_DAYS:
        raise HTTPException(422, f"At most {RANGE_MAX_DAYS} days at a time.")
    return start_s, end_s


@router.get("/map", response_model=RangeMapResponse)
async def range_map(request: Request, start: str | None = None, end: str | None = None, fates: str | None = None, papers: bool = True):
    """The stored days of a range on the current interests: the papers of the
    wanted fates (`fates=keep,maybe`; `all` for every fate; default kept and
    maybe) and per-day medians for the lines; days without a usable store
    are listed with why."""
    start_s, end_s = _range(start, end)
    wanted = None if fates == "all" else ({f.strip() for f in fates.split(",") if f.strip()} if fates else set(DEFAULT_FATES))
    svc = _day_embed(request)
    return await asyncio.to_thread(svc.range, start_s, end_s, wanted, papers)


@router.post("/map/embed")
async def range_embed(request: Request, start: str | None = None, end: str | None = None):
    """Queue every day of the range whose store is missing or stale; answers the days queued."""
    start_s, end_s = _range(start, end)
    svc = _day_embed(request)

    def go() -> dict:
        days = [d.day for d in svc.range(start_s, end_s, None, with_papers=False).days if d.status in ("missing", "stale")]
        return {"queued": svc.start_many(days)}

    return await asyncio.to_thread(go)


@router.get("/latest", response_model=DigestResponse)
async def latest(request: Request):
    svc = _service(request)
    d = svc.latest()
    if d is None:
        raise HTTPException(404, "No digest found in the digests folder")
    return _response(request, svc, d)


@router.get("/{day}", response_model=DigestResponse)
async def one(day: str, request: Request):
    svc = _service(request)
    d = svc.get(day)
    if d is None:
        raise HTTPException(404, f"No digest for {day}")
    return _response(request, svc, d)


# ---- the digest map-------------------------------------------------
def _day_embed(request: Request) -> DayEmbedService:
    svc = getattr(request.app.state, "day_embed", None)
    if svc is None:
        app = request.app

        def settings() -> EmbeddingSettings:
            cfg = app.state.config
            data = embeddings_mapping(cfg)
            data["models_dir"] = cfg.models_dir
            return EmbeddingSettings.from_mapping(data)

        def names() -> dict[str, str]:
            try:
                overview = feeds_api._service(request).overview()
            except Exception:  # noqa: BLE001 - names are decoration
                return {}
            return {f.url: f.name for s in overview.sections for f in s.feeds}

        svc = DayEmbedService(embeddings_dir=app.state.config.embeddings_dir, pool=pool_api._service(request), settings_fn=settings, names_fn=names)
        app.state.day_embed = svc
    return svc


@router.get("/{day}/map", response_model=MapResponse)
async def day_map(day: str, request: Request):
    """The day's papers with their fit to every theme, when the day is embedded; else why not (status)."""
    svc = _day_embed(request)
    return await asyncio.to_thread(svc.map, day)


@router.post("/{day}/embed", response_model=MapResponse)
async def day_embed(day: str, request: Request):
    """Embed the day in the background (or recompute the fits after a themes change); answers the current status."""
    svc = _day_embed(request)
    return await asyncio.to_thread(svc.start, day)
