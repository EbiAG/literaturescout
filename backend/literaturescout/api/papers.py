"""/api/papers: the merged list, one note's text + meta for the reader, and
Write notes: the Zotero search for papers not on the list, the
check before a pick, and the Paper notes run for the picked papers."""

from __future__ import annotations

import asyncio
import logging
import re

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from ..services.note_edit import (
    EditConflict,
    EditRefused,
    my_notes_of,
    read_note,
    set_my_notes,
    set_takeaways,
    set_topics,
    write_note,
)
from ..services.note_rename import RenamePlan, RenameResult
from ..services.note_writes import Candidates, CheckResult, NoteWrites, WriteRefused, WriteState
from ..services.notes_index import WIKILINK_RE, NoteMeta
from ..services.papers import PaperService, PapersResponse
from . import status as status_api
from . import zotero as zotero_api

router = APIRouter(prefix="/papers")
log = logging.getLogger(__name__)
STEM_RE = re.compile(r"^[\w.\-]+$")


def _service(request: Request) -> PaperService:
    svc = getattr(request.app.state, "papers", None)
    if svc is None:
        svc = PaperService(request.app.state.config, status_api._notes(request), zotero_api._service(request))
        request.app.state.papers = svc
    return svc


class NoteResponse(BaseModel):
    meta: NoteMeta
    zotero_tags: list[str]  # live from Zotero when the item is known, else from the frontmatter
    text: str  # full markdown, LF line endings
    links: dict[str, str | None]  # wikilink target -> note stem when a note exists, else null
    open_url: str | None  # Open in, Linked app: the filled-in link
    open_default: bool  # Open in, Default app: POST /api/papers/{stem}/open
    zotero_url: str | None
    zotero_key: str | None  # the paper's Zotero item now (after a merge, the kept one): Rewrite note
    doi_url: str | None
    attachments_base: str
    mtime: float  # the file's modification time the text was read at (sent back with an edit)
    my_notes: str | None  # the reader's own `## My notes` section (markdown), None when absent
    editable: bool  # notes.allow_write (either mode)
    tags_mode: str  # papers.tags: "topics" | "both"


def _writes(request: Request) -> NoteWrites:
    """One per app, so the run's progress outlives the services rebuilt after a settings change."""
    svc = getattr(request.app.state, "note_writes", None)
    if svc is None:
        svc = NoteWrites(request.app.state.config, zotero_api._service(request), status_api._notes(request))
        request.app.state.note_writes = svc
    svc.notes = status_api._notes(request)
    return svc


def _runner(request: Request):
    from .settings import _job_runner

    return _job_runner(request)


@router.get("", response_model=PapersResponse)
async def list_papers(request: Request):
    writes = _writes(request)
    state = writes.state(_runner(request))
    return _service(request).list(run=state.run).model_copy(update={"write": state})


class WriteBody(BaseModel):
    keys: list[str]
    rewrite: bool = False  # Rewrite note: the papers have a note, written again
    highlights: bool | None = None  # False: this run's passages stay off the PDF
    keep_edits: bool = False  # with rewrite: the note's Key takeaways and tags stay


class RenameBody(BaseModel):
    stems: list[str]
    relinks: list[str] = []  # old citekeys whose links follow the paper's new one


@router.get("/renames", response_model=RenamePlan)
async def renames(request: Request):
    """Notes whose file name differs from the citekey Zotero has now."""
    from ..services.note_rename import plan

    return await asyncio.to_thread(plan, request.app.state.config, status_api._notes(request), zotero_api._service(request))


@router.post("/renames", response_model=RenameResult)
async def apply_renames(body: RenameBody, request: Request):
    """Rename the chosen notes to their citekeys, with their links and images.
    Refused while a job runs; no job starts meanwhile."""
    from ..services.logs import JOB_LABELS
    from ..services.note_rename import apply

    runner = _runner(request)
    if runner is not None:
        busy = runner.hold("notes are being renamed")
        if busy is not None:
            raise HTTPException(409, f"{JOB_LABELS.get(busy, busy)} is running. Rename the notes once it has finished.")
    try:
        return await asyncio.to_thread(apply, request.app.state.config, status_api._notes(request), zotero_api._service(request), body.stems, body.relinks)
    except EditConflict as e:
        raise HTTPException(409, str(e)) from e
    finally:
        if runner is not None:
            runner.release()


@router.get("/candidates", response_model=Candidates)
async def candidates(request: Request, q: str = "", coll: str = "", year: str = "", sort: str = "date"):
    """Show No note: papers of the Zotero library that are not on the list, filtered."""
    return _writes(request).search(q, coll=coll, year=year, sort=sort)


@router.get("/write", response_model=WriteState)
async def write_state(request: Request):
    """Whether notes can be written from the app now, and the last run started here (the note page's Rewrite note)."""
    return _writes(request).state(_runner(request))


@router.post("/write/check", response_model=list[CheckResult])
async def check_write(body: WriteBody, request: Request):
    """Each paper checked with Zotero now, as the run would before the model."""
    if len(body.keys) > 10:
        raise HTTPException(422, "Up to 10 at a time.")
    try:
        return await asyncio.to_thread(_writes(request).check, body.keys, body.rewrite)
    except WriteRefused as e:
        raise HTTPException(e.status, str(e)) from e


@router.post("/write", response_model=WriteState)
async def write_notes(body: WriteBody, request: Request):
    """Start Paper notes for the picked papers (1 to 10). 409 with the reason
    when it cannot start or a paper fails its check."""
    try:
        return await asyncio.to_thread(_writes(request).start, body.keys, _runner(request), body.rewrite, body.highlights, body.keep_edits)
    except WriteRefused as e:
        raise HTTPException(e.status, str(e)) from e


@router.get("/{stem}", response_model=NoteResponse)
async def note(stem: str, request: Request):
    if not STEM_RE.match(stem):
        raise HTTPException(404, "No such note")
    cfg = request.app.state.config
    notes = status_api._notes(request)
    meta = notes.get(stem)
    if meta is None:
        raise HTTPException(404, f"No note {stem}")
    path = cfg.notes_dir / f"{stem}.md"
    text, _nl, mtime = read_note(path)
    stems = notes.stems()
    links = {t.strip(): (t.strip() if t.strip() in stems else None) for t in WIKILINK_RE.findall(text)}
    from ..services.papers import clean_zotero_tags

    zsvc = zotero_api._service(request)
    zit = (zsvc.items.get(meta.zotero_key) if meta.zotero_key and zsvc.available else None) or (
        zsvc.by_doi().get(meta.doi) if meta.doi and zsvc.available else None
    )
    zotero_tags = clean_zotero_tags(set(zit.tags) if zit else {t for t in meta.tags if t not in set(meta.topics)}, cfg)

    return NoteResponse(
        meta=meta,
        zotero_tags=zotero_tags,
        text=text,
        links=links,
        open_url=cfg.note_link(path),
        open_default=cfg.open_in == "default",
        zotero_url=f"zotero://select/library/items/{meta.zotero_key}" if meta.zotero_key else None,
        zotero_key=zit.key if zit else None,
        doi_url=f"https://doi.org/{meta.doi}" if meta.doi else None,
        attachments_base="/attachments/",
        mtime=mtime,
        my_notes=my_notes_of(text),
        editable=cfg.notes_writable,
        tags_mode=cfg.papers.tags,
    )


# ---- edits (takeaways, topics, My notes)---------------------------
class TakeawaysBody(BaseModel):
    bullets: list[str]
    mtime: float


class TopicsBody(BaseModel):
    topics: list[str]
    mtime: float


class MyNotesBody(BaseModel):
    text: str
    mtime: float


def _edit(request: Request, stem: str, body_mtime: float, change):
    cfg = request.app.state.config
    if not cfg.notes_writable:
        raise HTTPException(403, "Editing notes is off: switch it on in Settings → Notes folder.")
    if not STEM_RE.match(stem):
        raise HTTPException(404, "No such note")
    path = cfg.notes_dir / f"{stem}.md"
    if not path.is_file():
        raise HTTPException(404, f"No note {stem}")
    text, nl, mtime = read_note(path)
    if abs(mtime - body_mtime) > 1e-6:
        raise HTTPException(409, "The note changed on disk since you opened it. Reload to see the current text; your edit was not saved.")
    try:
        write_note(path, change(text), nl, mtime)
    except EditConflict as e:
        raise HTTPException(409, str(e)) from e
    except EditRefused as e:
        raise HTTPException(422, str(e)) from e
    log.info("note edited: %s", path.name)


@router.post("/{stem}/open")
async def open_note(stem: str, request: Request):
    """Open in, Default app: the system's app for .md files opens the note, on
    the computer that runs the app. Only a note in the notes folder, only when
    that is the setting."""
    cfg = request.app.state.config
    if cfg.open_in != "default":
        raise HTTPException(409, "Open in is not set to the default app.")
    path = cfg.notes_dir / f"{stem}.md"
    if not STEM_RE.match(stem) or not path.is_file():
        raise HTTPException(404, "No such note")
    try:
        open_with_system(path)
    except OSError as e:
        raise HTTPException(502, f"Could not open the note: {e}") from e
    return {"ok": True}


def open_with_system(path) -> None:
    """The file in the app the system has for its type (Windows, macOS, Linux)."""
    import os
    import platform
    import subprocess

    system = platform.system()
    if system == "Windows":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif system == "Darwin":
        subprocess.Popen(["open", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(["xdg-open", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@router.put("/{stem}/takeaways", response_model=NoteResponse)
async def put_takeaways(stem: str, body: TakeawaysBody, request: Request):
    _edit(request, stem, body.mtime, lambda t: set_takeaways(t, body.bullets))
    return await note(stem, request)


@router.put("/{stem}/topics", response_model=NoteResponse)
async def put_topics(stem: str, body: TopicsBody, request: Request):
    _edit(request, stem, body.mtime, lambda t: set_topics(t, body.topics))
    return await note(stem, request)


@router.put("/{stem}/mynotes", response_model=NoteResponse)
async def put_my_notes(stem: str, body: MyNotesBody, request: Request):
    _edit(request, stem, body.mtime, lambda t: set_my_notes(t, body.text))
    return await note(stem, request)
