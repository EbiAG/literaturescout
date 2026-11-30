"""/api/pool: the day's pool (contracts/pool.md), read-only."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from ..services.pool import FeedPapers, PoolDay, PoolDayDetail, PoolService, filter_papers
from . import feeds as feeds_api

router = APIRouter(prefix="/pool")


def _service(request: Request) -> PoolService:
    svc = getattr(request.app.state, "pool", None)
    if svc is None:
        cfg = request.app.state.config
        svc = PoolService(cfg.pool_dir)
        request.app.state.pool = svc
    return svc


def _names(request: Request) -> dict[str, str]:
    """Feed URL -> the user's display name, from the feed list (never fails)."""
    try:
        overview = feeds_api._service(request).overview()
    except Exception:  # noqa: BLE001 - names are decoration
        return {}
    return {f.url: f.name for s in overview.sections for f in s.feeds}


class PoolIndex(BaseModel):
    days: list[PoolDay]
    latest: str | None
    dir: str | None


@router.get("", response_model=PoolIndex)
async def index(request: Request):
    svc = _service(request)
    days = svc.days()
    return PoolIndex(days=days, latest=days[0].date if days else None, dir=str(svc.pool_dir) if svc.pool_dir else None)


def _mark(request: Request, papers: list) -> None:
    """Flag the papers whose `journal` is a feed's RSS title (older pools, or no journal found)."""
    try:
        titles = feeds_api._service(request).feed_titles()
    except Exception:  # noqa: BLE001 - decoration
        return
    for p in papers:
        p.journal_is_feed = bool(p.journal) and p.journal in titles


@router.get("/feed", response_model=FeedPapers)
async def feed(request: Request, url: str = Query(..., min_length=1), days: int = Query(30, ge=1, le=3650)):
    out = _service(request).for_feed(url, days, _names(request))
    _mark(request, out.papers)
    return out


@router.get("/{day}", response_model=PoolDayDetail)
async def one(day: str, request: Request, fate: str | None = None, feed: str | None = None, q: str | None = None):
    d = _service(request).day(day, _names(request))
    if d is None:
        raise HTTPException(404, f"No fetched papers for {day}.")
    if fate or feed or q:
        d.papers = filter_papers(d.papers, fate, feed, q)
    _mark(request, d.papers)
    return d
