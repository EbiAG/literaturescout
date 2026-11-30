"""
Write notes from the Papers page: Show No note, the papers of
the Zotero library that are not on the list yet, the check before a paper
is picked, and the Paper notes run for the picked papers. The run is the
Paper notes job itself (pipeline notes/run.py with `keys`): the same checks,
tags, failure count, lock and log. This module keeps the run's progress for
the list; the log keeps the record across a restart.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from ..config import Config
from ..parsers.digest import norm_doi
from .notes_index import NotesIndex
from .zotero import ZoteroItem, ZoteroService

MAX_PICKS = 10
LIBRARY_TTL = 600  # seconds the check reuses Zotero's collection tree
SEARCH_LIMIT = 25  # papers shown under Show No note; words narrow it down
LABEL = "Paper notes"


class Candidate(BaseModel):
    key: str
    title: str
    authors_short: str
    year: int | None
    doi: str | None
    citekey: str | None


class Candidates(BaseModel):
    total: int  # every match; `items` holds the first SEARCH_LIMIT
    items: list[Candidate]
    collections: list[str]  # the filters' choices: of every paper without a note
    years: list[str]


class CheckResult(BaseModel):
    key: str
    ok: bool
    reason: str | None = None


class WriteItem(BaseModel):
    key: str
    title: str
    citekey: str | None = None
    state: str = "queued"  # queued | in_progress | written | failed
    reason: str | None = None
    stem: str | None = None  # the note, once written


class WriteRun(BaseModel):
    started: str
    finished: str | None = None
    items: list[WriteItem]
    rewrite: bool = False  # Rewrite note: the papers had a note

    @property
    def running(self) -> bool:
        return self.finished is None


class WriteState(BaseModel):
    available: bool  # paper notes on, Zotero connected, the app runs the jobs
    reason: str | None  # why not, when not
    running: bool  # Paper notes is running (started here, by the schedule or by Run now)
    run: WriteRun | None  # the last run started here, since the app started
    pdf_highlights: bool = False  # Highlights is In the note and on the PDF: the Highlight the PDF box starts ticked
    highlights: str = "note"  # the Highlights setting (zotero.highlights): off | note | pdf; the box is offered unless off


class WriteRefused(Exception):
    """A start or a check that cannot go ahead; `status` is the HTTP code."""

    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


class NoteWrites:
    def __init__(self, config: Config, zotero: ZoteroService, notes: NotesIndex):
        self.config = config
        self.zotero = zotero
        self.notes = notes
        self.run: WriteRun | None = None
        self._lock = threading.Lock()
        self._library: tuple[float, Any] | None = None  # (time.time(), Library): the collection tree, reused for LIBRARY_TTL

    # ---- state -----------------------------------------------------------
    def state(self, runner: Any) -> WriteState:
        reason = self._unavailable(runner)
        running = bool(runner is not None and "papernotes" in runner.specs and runner.state["papernotes"].running)
        run = self.run
        if run is not None and run.running and not running:
            self._finish({})  # the job ended without telling (it could not open its log)
        z = self.config.zotero
        return WriteState(available=reason is None, reason=reason, running=running, run=self.run, pdf_highlights=z.highlights_on_pdf, highlights=z.highlights)

    def _unavailable(self, runner: Any) -> str | None:
        if not self.config.notes.enabled:
            return "The Paper notes module is off: switch it on in Settings → General."
        if not self.zotero.available:
            return "Zotero is not connected: enter your user ID and API key in Settings → Zotero."
        if runner is None or "papernotes" not in runner.specs or runner.specs["papernotes"].run is None:
            return f"{LABEL} could not start."  # no job runner (tests, a broken install): the jobs always run inside the app
        return None

    # ---- search ----------------------------------------------------------
    def search(self, q: str = "", coll: str = "", year: str = "", sort: str = "date") -> Candidates:
        """Show No note: papers of the Zotero library that are not on the
        Papers list (no note; not Queued, In progress or Failed; not in the
        run started here), filtered by `q`, a collection and a year. A DOI
        matches exactly, a citekey exactly or by its start (those come
        first), anything else by every word in the title, first author,
        citekey or DOI. `sort`: date (added to Zotero last first), year,
        title. The facets are those of every paper without a note."""
        if not self.zotero.available:
            return Candidates(total=0, items=[], collections=[], years=[])
        from .papers import _year_of, _zotero_authors_short

        q = q.strip()
        listed = self._listed()
        doi = norm_doi(q)
        words = q.lower().split()
        pool = [it for it in self.zotero.items.values() if it.key not in listed]
        collections = sorted({c for it in pool for c in it.collections}, key=str.lower)
        years = sorted({str(y) for it in pool if (y := _year_of(it.date))}, reverse=True)
        hits: list[tuple[int, ZoteroItem]] = []
        for it in pool:
            if coll and coll not in it.collections:
                continue
            if year and str(_year_of(it.date) or "") != year:
                continue
            ck = (it.citekey or "").lower()
            if not q:
                rank = 2
            elif doi:
                if it.doi != doi:
                    continue
                rank = 0
            elif ck and ck == q.lower():
                rank = 0
            elif ck and len(words) == 1 and ck.startswith(words[0]):
                rank = 1
            else:
                hay = f"{it.title} {it.first_author or ''} {ck} {it.doi or ''}".lower()
                if not all(w in hay for w in words):
                    continue
                rank = 2
            hits.append((rank, it))
        if sort == "title":
            hits.sort(key=lambda h: h[1].title.lower())
        elif sort == "year":
            hits.sort(key=lambda h: (_year_of(h[1].date) or 0, h[1].added or ""), reverse=True)
        else:
            hits.sort(key=lambda h: h[1].added or h[1].modified or "", reverse=True)
        hits.sort(key=lambda h: h[0])  # exact citekey or DOI first; a stable sort keeps the order within
        items = [
            Candidate(key=it.key, title=it.title, authors_short=_zotero_authors_short(it), year=_year_of(it.date), doi=it.doi, citekey=it.citekey)
            for _r, it in hits[:SEARCH_LIMIT]
        ]
        return Candidates(total=len(hits), items=items, collections=collections, years=years)

    def _listed(self) -> set[str]:
        """Zotero keys of the papers the Papers list shows already. A note
        belongs to its paper by item key (or a key merged into it), else DOI;
        never by citekey, which can change."""
        z = self.config.zotero
        notes = self.notes.all()
        by_key = {n.zotero_key for n in notes if n.zotero_key}
        by_doi = {n.doi for n in notes if n.doi}
        out = set(by_key)
        for it in self.zotero.items.values():
            tags = set(it.tags)
            if (
                z.tag_queue in tags
                or z.tag_claimed in tags
                or z.tag_failed in tags
                or (it.doi and it.doi in by_doi)
                or by_key.intersection(it.replaces)  # a copy merged into it has the note
            ):
                out.add(it.key)
        run = self.run
        if run is not None:
            out |= {i.key for i in run.items if run.running or i.state != "written"}
        return out

    # ---- check -----------------------------------------------------------
    def check(self, keys: list[str], rewrite: bool = False) -> list[CheckResult]:
        """Each key against Zotero now (fresh tags and attachments): the
        checks the run makes before it calls the model. With `rewrite` the
        paper must have a note."""
        from literaturescout_pipeline.notes.owners import NoteOwners
        from literaturescout_pipeline.notes.run import preflight
        from literaturescout_pipeline.zotero_items import Library

        from .pipeline_jobs import pipeline_settings

        try:
            zot = self.zotero.reader()
        except Exception as e:
            raise WriteRefused(f"Zotero is not connected: {e}.") from e
        settings = pipeline_settings(self.config)
        # one request for the collection tree per 10 minutes, not one per tick (Zotero limits requests per key)
        cached = self._library
        if cached is None or time.time() - cached[0] > LIBRARY_TTL or cached[1].zot is not zot:
            cached = self._library = (time.time(), Library(zot, settings))
        lib = cached[1]
        # which paper each note belongs to (item key, else DOI), from the app's index of the notes
        owners = NoteOwners(settings.reading_suffix)
        for n in self.notes.all():
            owners.add(n.stem, n.zotero_key, n.doi, n.summary)
        out = []
        for key in keys:
            if not rewrite and owners.summary_of(key, None):
                out.append(CheckResult(key=key, ok=False, reason="Has a note"))
                continue
            try:
                item = zot.item(key)
                reason = preflight(zot, item, settings, lib, owners, rewrite=rewrite)
            except Exception as e:  # noqa: BLE001 - one paper's failure is that paper's reason
                reason = _zotero_error(e)
            out.append(CheckResult(key=key, ok=not reason, reason=reason or None))
        return out

    # ---- start -----------------------------------------------------------
    def start(self, keys: list[str], runner: Any, rewrite: bool = False, highlights: bool | None = None, keep_edits: bool = False) -> WriteState:
        keys = list(dict.fromkeys(k.strip() for k in keys if k.strip()))
        if not keys:
            raise WriteRefused("Pick a paper first.", 422)
        if len(keys) > MAX_PICKS:
            raise WriteRefused(f"Up to {MAX_PICKS} at a time.", 422)
        self._refuse_if_busy(runner)
        bad = [c for c in self.check(keys, rewrite) if not c.ok]
        if bad:
            items = self.zotero.items
            first = bad[0]
            title = items[first.key].title if first.key in items else first.key
            raise WriteRefused(first.reason if len(keys) == 1 else f"{title}: {first.reason}")
        with self._lock:
            self._refuse_if_busy(runner)
            items = self.zotero.items
            previous = self.run
            self.run = WriteRun(
                started=_now(),
                items=[WriteItem(key=k, title=items[k].title if k in items else k, citekey=items[k].citekey if k in items else None) for k in keys],
                rewrite=rewrite,
            )
            params = {"keys": keys, "on_item": self._on_item, "on_finish": self._finish, "rewrite": rewrite, "highlights": highlights, "keep_edits": rewrite and keep_edits}
            started = runner.run_now("papernotes", trigger="papers page", params=params)
            if not started:
                self.run = previous
                self._refuse_if_busy(runner)
                raise WriteRefused(f"{LABEL} could not start.")
        return self.state(runner)

    def _refuse_if_busy(self, runner: Any) -> None:
        reason = self._unavailable(runner)
        if reason:
            raise WriteRefused(reason)
        if runner.held is not None:
            raise WriteRefused(f"No job can start while {runner.held}.")
        if runner.state["papernotes"].running:
            raise WriteRefused(f"{LABEL} is running. Try again when it has finished.")

    # ---- progress (called from the job's thread) -------------------------
    def _on_item(self, key: str, status: str, detail: dict) -> None:
        run = self.run
        item = next((i for i in run.items if i.key == key), None) if run else None
        if item is None:
            return
        if status == "in_progress":
            item.state = "in_progress"
        elif status in ("written", "exists"):
            item.state = "written"
            note = detail.get("note")
            item.stem = Path(note).stem if note else _stem(detail.get("citekey") or item.citekey)
            item.reason = "Had a note already" if status == "exists" else None
        elif status == "dry":
            item.state = "queued"
        else:
            item.state = "failed"
            item.reason = _reason(status, detail)

    def _finish(self, report: dict) -> None:
        run = self.run
        if run is None or not run.running:
            return
        why = report.get("error")
        for i in run.items:
            if i.state in ("queued", "in_progress"):
                i.state = "failed"
                i.reason = f"Not written: {why}" if why else "Not written: the run ended first"
        run.finished = _now()
        try:
            self.zotero.refresh()  # the tags the run moved, so the badges catch up
        except Exception:  # noqa: BLE001, S110 - the next refresh catches up
            pass


def _zotero_error(e: Exception) -> str:
    """A check that Zotero did not answer, in a sentence."""
    from literaturescout_pipeline.zotero.polite import ZoteroBusy, rate_limited

    text = str(e)
    if isinstance(e, ZoteroBusy) or rate_limited(e) or "rate-limit" in text.lower():
        return "Zotero asks the app to slow down. Try again in a few minutes."
    return f"Zotero did not answer: {text[:120]}"


def _reason(status: str, detail: dict) -> str:
    if status == "failed":
        return detail.get("error") or "The language model's answer could not be used"
    if status == "no_pdf":
        return detail.get("reason") or "No PDF"
    if status == "excluded":
        return f"In an excluded collection ({detail.get('folder', '')})"
    if status == "claimed":
        return "In progress: another run is writing it"
    if status == "stopped":
        return detail.get("error") or "The run stopped"
    if status == "missing":
        return detail.get("reason") or "Not found in Zotero"
    return status


def _stem(citekey: str | None) -> str | None:
    if not citekey:
        return None
    from literaturescout_pipeline.notes.run import _safe

    return _safe(citekey)


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
