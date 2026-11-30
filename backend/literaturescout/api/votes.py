"""/api/votes: 👍 / 👎 on papers from the feeds (services/votes.py)."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import APIRouter, Request

from ..services.votes import Seen, VoteIn, VoteService, VotesResponse, paper_key
from . import digests as digests_api
from . import pool as pool_api
from . import zotero as zotero_api

router = APIRouter(prefix="/votes")


def _service(request: Request) -> VoteService:
    svc = getattr(request.app.state, "votes", None)
    if svc is None:
        cfg = request.app.state.config

        def seen() -> Iterator[Seen]:
            """Every paper of the stored days: the pool files, then the digests (days from before the pool files)."""
            pool = pool_api._service(request)
            for d in pool.days():
                detail = pool.day(d.date)
                for p in detail.papers if detail else []:
                    yield Seen(title=p.title, doi=p.doi, journal=p.journal or "", link=p.link or "", day=d.date)
            digests = digests_api._service(request)
            for s in digests.index().days:
                dg = digests.get(s.date)
                for p in dg.papers if dg else []:
                    yield Seen(title=p.title, doi=p.doi, journal=p.journal, link=p.link, day=s.date)

        def zotero_added() -> dict[str, str]:
            z = zotero_api._service(request)
            if not z.available:
                return {}
            out: dict[str, str] = {}
            for it in z.items.values():
                if not it.added:
                    continue
                if it.doi:
                    out.setdefault(paper_key(it.doi, None), it.added)
                out.setdefault(paper_key(None, it.title), it.added)
            return out

        svc = VoteService(cfg.app_state_dir / "votes.json", seen, zotero_added)
        request.app.state.votes = svc
    return svc


@router.get("", response_model=VotesResponse)
async def votes(request: Request):
    return _service(request).get()


@router.put("", response_model=VotesResponse)
async def vote(body: VoteIn, request: Request):
    """Set or take back the vote on one paper (vote 0 takes it back)."""
    return _service(request).set(body)
