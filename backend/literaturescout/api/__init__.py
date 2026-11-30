from fastapi import APIRouter

from . import digests, export, feeds, jobs, papers, pool, settings, status, system, tags, templates, votes, zotero

router = APIRouter()
router.include_router(system.router, tags=["system"])
router.include_router(digests.router, tags=["digests"])
router.include_router(feeds.router, tags=["feeds"])
router.include_router(zotero.router, tags=["zotero"])
router.include_router(status.router, tags=["status"])
router.include_router(papers.router, tags=["papers"])
router.include_router(jobs.router, tags=["jobs"])
router.include_router(settings.router, tags=["settings"])
router.include_router(export.router, tags=["export"])
router.include_router(pool.router, tags=["pool"])
router.include_router(tags.router, tags=["tags"])
router.include_router(votes.router, tags=["votes"])
router.include_router(templates.router, tags=["templates"])
