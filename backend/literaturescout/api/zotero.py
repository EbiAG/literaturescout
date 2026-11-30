"""/api/zotero: index status, manual refresh, DOI lookup."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool

from ..services.zotero import ZoteroBadges, ZoteroService, ZoteroStatus

router = APIRouter(prefix="/zotero")


def _service(request: Request) -> ZoteroService:
    svc = getattr(request.app.state, "zotero", None)
    if svc is None:
        svc = ZoteroService(request.app.state.config)
        request.app.state.zotero = svc
    return svc


@router.get("/status", response_model=ZoteroStatus)
async def status(request: Request):
    return _service(request).status()


@router.post("/refresh", response_model=ZoteroStatus)
async def refresh(request: Request, full: bool = False):
    svc = _service(request)
    await run_in_threadpool(svc.refresh, full)
    return svc.status()


@router.get("/lookup", response_model=dict[str, ZoteroBadges])
async def lookup(request: Request, doi: Annotated[list[str], Query()] = []):  # noqa: B006
    return _service(request).badges_for(doi)
