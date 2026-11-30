"""/api/jobs: the scheduled jobs (Settings → Jobs). Enable / disable / run
are 403 for a job whose module is off.

Run now on the paper notes first asks Zotero (the web API, which is what
the notes job reads) how many items are tagged for a note. Nothing queued
is a 409 unless `force` is set: the usual cause is a tag set in Zotero a
moment ago that Zotero has not synced yet.

Run now on Fetch feeds or the Digest while the other (or the same) runs is a
409 with the reason. The job id `scout` is read as `fetch`."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request

from ..services.scheduler import (
    JobNotFound,
    JobsBusy,
    JobsError,
    JobsOverview,
    JobsUnsupported,
    ScheduledJob,
    Scheduler,
    make_scheduler,
)
from . import zotero as zotero_api

router = APIRouter(prefix="/jobs")


def _service(request: Request) -> Scheduler:
    svc = getattr(request.app.state, "scheduler", None)
    if svc is None:
        svc = make_scheduler(request.app.state.config)
        request.app.state.scheduler = svc
    return svc


@router.get("", response_model=JobsOverview)
async def list_jobs(request: Request):
    return await asyncio.to_thread(_service(request).list)


async def _act(request: Request, action: str, job: str) -> ScheduledJob:
    svc = _service(request)
    fn = getattr(svc, action)
    try:
        return await asyncio.to_thread(fn, job)
    except JobNotFound as e:
        raise HTTPException(404, str(e)) from e
    except JobsUnsupported as e:
        raise HTTPException(403, str(e)) from e
    except JobsBusy as e:
        raise HTTPException(409, str(e)) from e
    except JobsError as e:
        raise HTTPException(502, str(e)) from e


@router.post("/{job}/enable", response_model=ScheduledJob)
async def enable(job: str, request: Request):
    return await _act(request, "enable", job)


@router.post("/{job}/disable", response_model=ScheduledJob)
async def disable(job: str, request: Request):
    return await _act(request, "disable", job)


def _notes_queue(request: Request) -> tuple[int | None, bool]:
    """(items tagged for a note, whether the count is fresh). (None, False)
    when Zotero is not configured; a stale count when the refresh failed."""
    zsvc = zotero_api._service(request)
    if not zsvc.available:
        return None, False
    zsvc.refresh()
    st = zsvc.status()
    if st.fetched is None:
        return None, False
    return st.counts["queued"], st.error is None


async def _can_run(request: Request, job: str) -> bool:
    jobs = {j.job: j for j in (await asyncio.to_thread(_service(request).list)).jobs}
    return job in jobs and jobs[job].can_run


@router.post("/{job}/run", response_model=ScheduledJob)
async def run(job: str, request: Request, force: bool = False):
    queued = None
    # a job that cannot run gets its 403 / 404 from _act below, not a queue check
    if job == "papernotes" and await _can_run(request, job):
        queued, fresh = await asyncio.to_thread(_notes_queue, request)
        if queued == 0 and fresh and not force:
            tag = request.app.state.config.zotero.tag_queue
            raise HTTPException(
                409,
                f"No paper in Zotero has the tag {tag}. If you just tagged papers, "
                "wait a minute for Zotero to sync and try again.",
            )
    result = await _act(request, "run", job)
    return result.model_copy(update={"queued": queued}) if queued is not None else result
