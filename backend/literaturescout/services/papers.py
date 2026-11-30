"""
Papers: the notes merged with the Zotero queue (items tagged to-check,
in-progress or note-failed that have no note yet), and the papers picked on
the Papers page while their run goes on, as one list. Read-only.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from ..config import Config
from .note_writes import WriteRun, WriteState
from .notes_index import NoteMeta, NotesIndex, authors_short
from .zotero import ZoteroItem, ZoteroService

log = logging.getLogger(__name__)
STAR = "⭐"


class PaperRow(BaseModel):
    id: str  # note stem, else "z:<key>"
    kind: str  # "note" | "queued" | "in_progress" | "failed"
    title: str
    authors_short: str
    publisher: str | None
    year: int | None
    year_raw: str | None
    citekey: str | None
    stem: str | None  # the note's stem (an older `_reading` file when that is all the paper has)
    doi: str | None
    zotero_key: str | None
    in_zotero: bool
    tags: list[str]  # union of the two rows below, for filtering
    zotero_tags: list[str]  # the user's own tags, live from Zotero when the item is known
    topics: list[str]  # the model's topic tags from the note
    collections: list[str]
    stars: int
    summary: bool  # the model's summary is in the note (not: a note made from the reader's highlights alone)
    reading_file: bool = False  # the note is an older `_reading` file (Combine notes first)
    summary_source: str | None
    highlights_total: int
    takeaways: int
    date: str | None  # note created, or Zotero dateModified for queue rows
    date_label: str  # "Note" | "Saved" | "Failed" | "Started" | "Picked"
    failures: int | None  # from note_failures.json, failed rows only
    queued: bool
    in_progress: bool
    failed: bool
    reason: str | None = None  # why the note picked on the Papers page was not written


class PapersDisplay(BaseModel):
    stars: bool  # star ratings recognised (papers.stars)
    tags: str  # "topics" | "both"


class PapersResponse(BaseModel):
    rows: list[PaperRow]
    totals: dict[str, int]
    facets: dict[str, list[str]]  # tags, collections, years, sources
    zotero_state: str
    display: PapersDisplay
    write: WriteState | None = None  # Write notes on the Papers page (set by the API)


class PaperService:
    def __init__(self, config: Config, notes: NotesIndex, zotero: ZoteroService):
        self.config = config
        self.notes = notes
        self.zotero = zotero

    def _failures(self) -> dict[str, int]:
        path: Path = self.config.state_dir / "note_failures.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return {str(k): int(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def list(self, run: WriteRun | None = None) -> PapersResponse:
        z = self.config.zotero
        zstatus = self.zotero.status()
        zotero_state = "unavailable" if not zstatus.available else ("stale" if zstatus.stale else "ok")
        zitems = self.zotero.items if zstatus.available else {}
        z_by_doi = {it.doi: it for it in zitems.values() if it.doi}
        z_merged = {old: it for it in zitems.values() for old in it.replaces}  # a note of a copy merged into `it` is its
        failures = self._failures()

        # 1. group notes by paper (a note and an older `_reading` file share citekey / key / doi)
        notes = self.notes.all()
        groups: dict[str, list[NoteMeta]] = {}
        for n in notes:
            key = n.citekey or n.zotero_key or n.doi or n.stem
            groups.setdefault(key, []).append(n)

        rows: list[PaperRow] = []
        used_keys: set[str] = set()
        for members in groups.values():
            main = next((m for m in members if m.summary), None) or next((m for m in members if not m.reading_file), None) or members[0]
            zit = (zitems.get(main.zotero_key) or z_merged.get(main.zotero_key) if main.zotero_key else None) or (z_by_doi.get(main.doi) if main.doi else None)
            if zit:
                used_keys.add(zit.key)
            ztags = set(zit.tags) if zit else set()
            topics = list(dict.fromkeys(t for m in members for t in m.topics))
            stars = max(m.stars for m in members) if self.config.papers.stars else 0
            if zit:
                zotero_tags = clean_zotero_tags(ztags, self.config)
            else:  # offline: the Zotero tags the note writer copied into the frontmatter
                raw = [t for m in members for t in m.tags if t not in set(topics)]
                if not self.config.papers.stars:  # stars are ordinary tags then
                    raw += [STAR * m.stars for m in members if m.stars]
                zotero_tags = clean_zotero_tags(set(raw), self.config)
            tags = list(dict.fromkeys([*zotero_tags, *topics]))
            rows.append(
                PaperRow(
                    id=main.stem,
                    kind="note",
                    title=main.title or main.stem,
                    authors_short=main.authors_short,
                    publisher=main.publisher,
                    year=main.year,
                    year_raw=main.year_raw,
                    citekey=main.citekey,
                    stem=main.stem,
                    doi=main.doi,
                    zotero_key=zit.key if zit else main.zotero_key,
                    in_zotero=zit is not None,
                    tags=tags,
                    zotero_tags=zotero_tags,
                    topics=topics,
                    collections=main.collections or (zit.collections if zit else []),
                    stars=stars,
                    summary=main.summary,
                    reading_file=main.reading_file,
                    summary_source=main.summary_source if main.summary else None,
                    highlights_total=max(m.highlights_total for m in members),
                    takeaways=len(main.takeaways),
                    date=max((m.created for m in members if m.created), default=None),
                    date_label="Note",
                    failures=None,
                    queued=z.tag_queue in ztags,
                    in_progress=z.tag_claimed in ztags,
                    failed=z.tag_failed in ztags,
                )
            )

        # 2. Zotero queue items without a note
        def zotero_row(it: ZoteroItem, queued: bool, claimed: bool, failed: bool) -> PaperRow:
            tags = set(it.tags)
            kind = "failed" if failed else "in_progress" if claimed else "queued"
            return PaperRow(
                    id=f"z:{it.key}",
                    kind=kind,
                    title=it.title,
                    authors_short=_zotero_authors_short(it),
                    publisher=None,
                    year=_year_of(it.date),
                    year_raw=it.date,
                    citekey=None,
                    stem=None,
                    doi=it.doi,
                    zotero_key=it.key,
                    in_zotero=True,
                    tags=clean_zotero_tags(tags, self.config),
                    zotero_tags=clean_zotero_tags(tags, self.config),
                    topics=[],
                    collections=it.collections,
                    stars=max((len(t) for t in tags if t and set(t) == {STAR}), default=0) if self.config.papers.stars else 0,
                    summary=False,
                    summary_source=None,
                    highlights_total=0,
                    takeaways=0,
                    date=_iso_date(it.modified),
                    date_label="Failed" if failed else "Started" if claimed else "Saved",
                    failures=failures.get(it.key) if failed else None,
                    queued=queued,
                    in_progress=claimed,
                    failed=failed,
                )

        for it in zitems.values():
            if it.key in used_keys:
                continue
            tags = set(it.tags)
            queued, claimed, failed = z.tag_queue in tags, z.tag_claimed in tags, z.tag_failed in tags
            if queued or claimed or failed:
                rows.append(zotero_row(it, queued, claimed, failed))

        # 3. the papers picked on the Papers page: their progress, before Zotero's tags catch up
        if run is not None:
            by_key = {r.zotero_key: r for r in rows if r.zotero_key and r.kind != "note"}
            own = {r.zotero_key: r for r in rows if r.zotero_key and r.kind == "note" and not r.summary and not r.reading_file}  # Write summary
            for w in run.items:
                if w.state == "written":
                    continue  # the note is on the list by itself
                if w.key in used_keys:
                    if w.key in own:
                        o = own[w.key]
                        o.queued, o.in_progress, o.failed, o.reason = w.state == "queued", w.state == "in_progress", w.state == "failed", w.reason
                    continue
                r = by_key.get(w.key)
                if r is None:
                    if w.key not in zitems:
                        continue
                    r = zotero_row(zitems[w.key], False, False, False)
                    rows.append(r)
                r.queued, r.in_progress, r.failed = w.state == "queued", w.state == "in_progress", w.state == "failed"
                r.kind = w.state
                r.reason = w.reason
                r.date = (run.finished if w.state == "failed" else None) or run.started
                r.date_label = {"queued": "Picked", "in_progress": "Started", "failed": "Failed"}[w.state]

        rows.sort(key=lambda r: (r.date or "", r.title), reverse=True)
        totals = {
            "notes": sum(r.kind == "note" for r in rows),
            "queued": sum(r.kind == "queued" for r in rows),
            "in_progress": sum(r.kind == "in_progress" for r in rows),
            "failed": sum(r.kind == "failed" for r in rows),
            "no_summary": sum(r.kind == "note" and not r.summary for r in rows),
        }
        facets = {
            "tags": sorted({t for r in rows for t in r.tags}, key=str.lower),
            "collections": sorted({c for r in rows for c in r.collections}, key=str.lower),
            "years": sorted({str(r.year) for r in rows if r.year}, reverse=True),
            "sources": sorted({r.summary_source for r in rows if r.summary_source}),
        }
        return PapersResponse(rows=rows, totals=totals, facets=facets, zotero_state=zotero_state, display=PapersDisplay(stars=self.config.papers.stars, tags=self.config.papers.tags))


def hidden_tags(config: Config) -> set[str]:
    """Tags never shown as Zotero tags: the workflow tags plus the configured housekeeping list."""
    z = config.zotero
    return {z.tag_queue, z.tag_claimed, z.tag_done, z.tag_failed, z.highlight_tag, *config.papers.hidden_zotero_tags}


def clean_zotero_tags(tags: set[str], config: Config) -> list[str]:
    """Zotero tags minus the hidden ones; star ratings too when stars are read as ratings."""
    hide = hidden_tags(config)
    return sorted(
        (t for t in tags if t and t not in hide and not (config.papers.stars and t.startswith(STAR))),
        key=str.lower,
    )


def _clean_zotero_tags(tags: set[str]) -> list[str]:  # older name, default config
    return clean_zotero_tags(tags, Config())


def _zotero_authors_short(it: ZoteroItem) -> str:
    if not it.first_author:
        return ""
    if it.n_creators == 1:
        return it.first_author
    if it.n_creators == 2:
        return f"{it.first_author} and {it.second_author or 'co-author'}"
    return authors_short([it.first_author, "x y", "x z"])  # "<first> et al."


def _year_of(date: str | None) -> int | None:
    if not date:
        return None
    import re

    m = re.search(r"(1[89]\d\d|20\d\d)", date)
    return int(m.group(1)) if m else None


def _iso_date(stamp: str | None) -> str | None:
    if not stamp:
        return None
    try:
        return datetime.fromisoformat(stamp).date().isoformat()
    except ValueError:
        return stamp[:10]
