"""/api/tags: the topics vocabulary, suggestions, and the bulk operations
(contracts/tags.md). Reads the notes index; writes note by note
through the same editor as the paper page."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..services.note_edit import EditRefused
from ..services.tag_merge import MergeView, TagMergeService
from ..services.tags import ApplyResult, GraphResponse, PreviewResponse, TagService, TagsResponse
from . import status as status_api

router = APIRouter(prefix="/tags")


def _service(request: Request) -> TagService:
    cfg = request.app.state.config
    # not cached on app.state: `editable` follows the config, and the index is shared anyway
    return TagService(status_api._notes(request), cfg.notes_dir, cfg.app_state_dir / "tag_edits.json", cfg.notes_writable)


def _merge(request: Request) -> TagMergeService:
    """The model-assisted merge: one service on app.state, its
    pass runs in a thread the page polls."""
    svc = getattr(request.app.state, "tag_merge", None)
    cfg = request.app.state.config
    if svc is None:
        app = request.app

        def llm_factory():
            from literaturescout_pipeline.llm import LLMSettings, make_llm

            return make_llm(LLMSettings.from_mapping(app.state.config.llm.model_dump()), task="notes")

        def tags_factory() -> TagService:
            c = app.state.config
            return TagService(status_api._notes(request), c.notes_dir, c.app_state_dir / "tag_edits.json", c.notes_writable)

        def instructions() -> str | None:
            from ..services.tag_merge import merge_prompt

            return merge_prompt(app.state.config)[0]

        svc = TagMergeService(status_api._notes(request), tags_factory, cfg.app_state_dir / "tag_merge.json", cfg.app_state_dir / "tag-merges.csv", llm_factory, cfg.llm.context_tokens, instructions, cfg.notes_writable)
        app.state.tag_merge = svc
    svc.editable = cfg.notes_writable  # follows the Obsidian page's switch
    svc.context_tokens = cfg.llm.context_tokens
    return svc


class OpBody(BaseModel):
    op: str  # rename | remove
    from_tag: str
    to_tag: str | None = None


class ApplyBody(OpBody):
    notes: dict[str, float]  # stem -> mtime from the preview


class UndoBody(BaseModel):
    id: str


@router.get("", response_model=TagsResponse)
async def overview(request: Request):
    return await asyncio.to_thread(_service(request).overview)


@router.get("/graph", response_model=GraphResponse)
async def graph(request: Request, min_notes: int = 3, min_shared: int = 2):
    """The co-occurrence graph for the Graph view: `min_notes` per topic, `min_shared` per link (both at least 1)."""
    return await asyncio.to_thread(_service(request).graph, min_notes, min_shared)


@router.post("/preview", response_model=PreviewResponse)
async def preview(body: OpBody, request: Request):
    try:
        return await asyncio.to_thread(_service(request).preview, body.op, body.from_tag, body.to_tag)
    except EditRefused as e:
        raise HTTPException(422, str(e)) from e


@router.post("/apply", response_model=ApplyResult)
async def apply(body: ApplyBody, request: Request):
    svc = _service(request)
    if not svc.editable:
        raise HTTPException(403, "Editing notes is off: switch it on in Settings → Notes folder.")
    try:
        return await asyncio.to_thread(svc.apply, body.op, body.from_tag, body.to_tag, body.notes)
    except EditRefused as e:
        raise HTTPException(422, str(e)) from e


@router.post("/undo", response_model=ApplyResult)
async def undo(body: UndoBody, request: Request):
    svc = _service(request)
    if not svc.editable:
        raise HTTPException(403, "Editing notes is off: switch it on in Settings → Notes folder.")
    try:
        return await asyncio.to_thread(svc.undo, body.id)
    except EditRefused as e:
        raise HTTPException(422, str(e)) from e


# ---- merges suggested by the model-------------------
class DecideBody(BaseModel):
    id: str
    status: str  # proposed | accepted | rejected
    keep: str | None = None  # another survivor, one of the group's tags


@router.get("/merge", response_model=MergeView)
async def merge_view(request: Request):
    return _merge(request).view()


@router.post("/merge/run", response_model=MergeView)
async def merge_run(request: Request):
    """Ask the model for merge groups in the background; the page polls the GET."""
    try:
        return _merge(request).run()
    except EditRefused as e:
        raise HTTPException(409, str(e)) from e


@router.post("/merge/decide", response_model=MergeView)
async def merge_decide(body: DecideBody, request: Request):
    try:
        return _merge(request).decide(body.id, body.status, body.keep)
    except EditRefused as e:
        raise HTTPException(422, str(e)) from e


@router.post("/merge/apply")
async def merge_apply(request: Request):
    """Every accepted group through the rename operation; answers {groups, changed, skipped}."""
    svc = _merge(request)
    if not svc.editable:
        raise HTTPException(403, "Editing notes is off: switch it on in Settings → Notes folder.")
    try:
        return await asyncio.to_thread(svc.apply)
    except EditRefused as e:
        raise HTTPException(422, str(e)) from e


@router.post("/merge/import", response_model=MergeView)
async def merge_import(request: Request):
    """The user's tag-merges.csv in the app folder, as accepted groups."""
    try:
        return await asyncio.to_thread(_merge(request).import_csv)
    except EditRefused as e:
        raise HTTPException(422, str(e)) from e
