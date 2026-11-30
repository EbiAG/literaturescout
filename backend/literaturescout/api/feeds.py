"""/api/feeds: the feed table, edits, test fetch, history and restore."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from ..services.feed_discovery import DiscoveryResult
from ..services.feeds import FeedService, FeedsHistory, FeedsOverview, TestFetchResult
from ..services.vault_write import WriteRefused

router = APIRouter(prefix="/feeds")


def _service(request: Request) -> FeedService:
    svc = getattr(request.app.state, "feeds", None)
    if svc is None:
        svc = FeedService(request.app.state.config)
        request.app.state.feeds = svc
    return svc


def _run(svc: FeedService, fn) -> FeedsOverview:
    try:
        fn()
    except WriteRefused as e:
        raise HTTPException(403, str(e)) from e
    except KeyError as e:
        raise HTTPException(404, f"Feed not in the list: {e.args[0]}") from e
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return svc.overview()


class UrlBody(BaseModel):
    url: str


class AddBody(BaseModel):
    url: str
    section: str
    name: str | None = None


class MoveBody(BaseModel):
    url: str
    section: str


class RenameBody(BaseModel):
    url: str
    name: str


class RenameSectionBody(BaseModel):
    old: str
    new: str


class RestoreBody(BaseModel):
    backup: str


@router.get("", response_model=FeedsOverview)
async def overview(request: Request):
    return _service(request).overview()


@router.post("", response_model=FeedsOverview)
async def add(body: AddBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.add(body.url, body.section, body.name))


@router.post("/pause", response_model=FeedsOverview)
async def pause(body: UrlBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.pause(body.url))


@router.post("/resume", response_model=FeedsOverview)
async def resume(body: UrlBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.resume(body.url))


@router.post("/remove", response_model=FeedsOverview)
async def remove(body: UrlBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.remove(body.url))


@router.post("/move", response_model=FeedsOverview)
async def move(body: MoveBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.move(body.url, body.section))


@router.post("/rename", response_model=FeedsOverview)
async def rename(body: RenameBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.rename(body.url, body.name))


@router.post("/sections/rename", response_model=FeedsOverview)
async def rename_section(body: RenameSectionBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.rename_section(body.old, body.new))


@router.post("/test", response_model=TestFetchResult)
async def test_fetch(body: UrlBody, request: Request):
    svc = _service(request)
    return await run_in_threadpool(svc.test_fetch, body.url)


@router.post("/discover", response_model=DiscoveryResult)
async def discover(body: UrlBody, request: Request):
    """Any URL (a journal page, a feed) -> candidate feeds, each test-fetched."""
    svc = _service(request)
    return await run_in_threadpool(svc.discover, body.url)


@router.get("/history", response_model=FeedsHistory)
async def history(request: Request):
    return _service(request).history()


@router.get("/backups/{name}/diff", response_class=PlainTextResponse)
async def backup_diff(name: str, request: Request):
    try:
        return _service(request).diff(name)
    except FileNotFoundError as e:
        raise HTTPException(404, "No such backup") from e


@router.post("/restore", response_model=FeedsOverview)
async def restore(body: RestoreBody, request: Request):
    svc = _service(request)
    return _run(svc, lambda: svc.restore(body.backup))
