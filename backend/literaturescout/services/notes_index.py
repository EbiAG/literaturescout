"""
Index of the paper notes in `02-Papers/` (contracts/paper-note.md).

Each note is parsed once per mtime: frontmatter plus a few cheap body
facts (collections from the Zotero header, key takeaways, highlight counts
per category, which generated sections exist). Session 3 uses it for the
Has note badge; session 4 for the Papers list.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel

from ..parsers.digest import norm_doi

log = logging.getLogger(__name__)
FM_RE = re.compile(r"\A﻿?---\r?\n(.*?)\r?\n---\r?\n", re.DOTALL)
ZOTERO_KEY_RE = re.compile(r"items/([A-Z0-9]{8})")
COLLECTIONS_RE = re.compile(r"^>\s*\*\*Collections\*\*:\s*(.*)$", re.MULTILINE)
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
QUOTE_BOX_RE = re.compile(r"^>\s*\[!quote\][-+]?\s*(\S+)\s+(.+?)\s*\((\d+)\)\s*$", re.MULTILINE)
HEADING_RE = re.compile(r"^(#{1,3})\s+(.+?)\s*(?:%%\s*fold\s*%%)?\s*$", re.MULTILINE)
READING_SUFFIX = "_reading"
WORKFLOW_TAGS = {"literature-note", "claude-summary", "gemini-summary", "reading-note"}
STAR_RE = re.compile(r"^⭐+$")


class NoteMeta(BaseModel):
    stem: str
    citekey: str | None
    title: str | None
    doi: str | None  # normalised
    zotero_key: str | None
    tags: list[str]  # frontmatter tags minus workflow tags and stars
    topics: list[str]
    stars: int
    year: int | None
    year_raw: str | None
    publisher: str | None
    authors: list[str]
    authors_short: str
    item_type: str | None
    created: str | None
    summary_source: str | None
    summary_model: str | None
    summary: bool  # the model's summary is in the note (not: a note made from the reader's highlights alone)
    reading_file: bool  # an older `<citekey>_reading.md`, until Combine notes merges it
    collections: list[str]
    takeaways: list[str]
    highlights: dict[str, int]  # category name -> count
    highlights_total: int
    has_report: bool  # "## What the paper reports"
    has_assessment: bool  # "## Critical assessment"
    modified: float
    size: int


@dataclass
class _Cached:
    # mtime alone misses a rewrite on Windows, where it often stays the same for a few ms;
    # size and the file id catch those (a save replaces the file, so the id changes)
    stamp: tuple[int, int, int]
    meta: NoteMeta | None


class NotesIndex:
    def __init__(self, papers_dir: Path | None):
        self.papers_dir = papers_dir
        self._cache: dict[Path, _Cached] = {}

    def all(self) -> list[NoteMeta]:
        if self.papers_dir is None or not self.papers_dir.is_dir():
            return []
        out = []
        for p in sorted(self.papers_dir.glob("*.md")):
            m = self._meta(p)
            if m is not None:
                out.append(m)
        return out

    def get(self, stem: str) -> NoteMeta | None:
        if self.papers_dir is None:
            return None
        p = self.papers_dir / f"{stem}.md"
        return self._meta(p) if p.is_file() else None

    def by_doi(self) -> dict[str, NoteMeta]:
        out: dict[str, NoteMeta] = {}
        for m in self.all():
            if m.doi and (m.doi not in out or not m.reading_file):
                out[m.doi] = m  # the paper's note over an older `_reading` file
        return out

    def by_zotero_key(self) -> dict[str, NoteMeta]:
        out: dict[str, NoteMeta] = {}
        for m in self.all():
            if m.zotero_key and (m.zotero_key not in out or not m.reading_file):
                out[m.zotero_key] = m
        return out

    def stems(self) -> set[str]:
        if self.papers_dir is None or not self.papers_dir.is_dir():
            return set()
        return {p.stem for p in self.papers_dir.glob("*.md")}

    def _meta(self, path: Path) -> NoteMeta | None:
        try:
            st = path.stat()
        except OSError:
            return None
        hit = self._cache.get(path)
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
        if hit and hit.stamp == stamp:
            return hit.meta
        meta = None
        try:
            text = path.read_bytes().decode("utf-8", errors="replace")
            meta = parse_note(path.stem, text, st.st_mtime, st.st_size)
        except (OSError, ValueError) as e:
            log.warning("could not read note %s: %s", path, e)
        self._cache[path] = _Cached(stamp, meta)
        return meta


# ---- parsing -----------------------------------------------------------------
def parse_frontmatter(stem: str, text: str, mtime: float) -> NoteMeta | None:
    return parse_note(stem, text, mtime, len(text))


def parse_note(stem: str, text: str, mtime: float, size: int) -> NoteMeta | None:
    m = FM_RE.match(text)
    if not m:
        return None
    try:
        data = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return None
    if not isinstance(data, dict):
        return None
    body = text[m.end() :]

    zot = str(data.get("zotero") or "")
    km = ZOTERO_KEY_RE.search(zot)
    raw_tags = _as_list(data.get("tags"))
    stars = max((len(t) for t in raw_tags if STAR_RE.match(t)), default=0)
    # any "<model>-summary" tag is a note-type tag (in-app notes name their model family)
    tags = [t for t in raw_tags if t not in WORKFLOW_TAGS and not t.endswith("-summary") and not STAR_RE.match(t)]
    authors = _as_list(data.get("authors"))
    year_raw = data.get("year")
    try:
        year = int(year_raw) if year_raw is not None else None
    except (TypeError, ValueError):
        year = None

    cm = COLLECTIONS_RE.search(body)
    collections = WIKILINK_RE.findall(cm.group(1)) if cm else []
    takeaways = _section_bullets(body, "Key takeaways")
    highlights = {name.strip(): int(n) for _emoji, name, n in QUOTE_BOX_RE.findall(body)}
    headings = {h.strip().lower() for _lvl, h in HEADING_RE.findall(body)}

    return NoteMeta(
        stem=stem,
        citekey=str(data["citekey"]) if data.get("citekey") else None,
        title=str(data["title"]) if data.get("title") else None,
        doi=norm_doi(str(data.get("doi") or "")),
        zotero_key=km.group(1) if km else None,
        tags=tags,
        topics=_as_list(data.get("topics")),
        stars=stars,
        year=year,
        year_raw=str(year_raw) if year_raw is not None else None,
        publisher=str(data["publisher"]) if data.get("publisher") else None,
        authors=authors,
        authors_short=authors_short(authors),
        item_type=str(data["item-type"]) if data.get("item-type") else None,
        created=str(data["created"]) if data.get("created") else None,
        summary_source=str(data["summary_source"]) if data.get("summary_source") else None,
        summary_model=str(data["summary_model"]) if data.get("summary_model") else None,
        summary=not (stem.endswith(READING_SUFFIX) or "reading-note" in raw_tags or str(data.get("summary_source") or "") == "manual"),
        reading_file=stem.endswith(READING_SUFFIX),
        collections=collections,
        takeaways=takeaways,
        highlights=highlights,
        highlights_total=sum(highlights.values()),
        has_report="what the paper reports" in headings,
        has_assessment="critical assessment" in headings,
        modified=mtime,
        size=size,
    )


def authors_short(authors: list[str]) -> str:
    """'Kay et al.', 'Schmickl and Karsai', 'Michener' from full names."""
    surnames = [surname(a) for a in authors if a.strip()]
    if not surnames:
        return ""
    if len(surnames) == 1:
        return surnames[0]
    if len(surnames) == 2:
        return f"{surnames[0]} and {surnames[1]}"
    return f"{surnames[0]} et al."


def surname(name: str) -> str:
    name = name.strip()
    if "," in name:
        return name.split(",", 1)[0].strip()
    parts = name.split()
    if len(parts) == 1:
        return parts[0]
    # keep particles with the surname: "De Gasperin", "van der Berg"
    i = len(parts) - 1
    while i > 1 and parts[i - 1].lower().strip("'") in PARTICLES:
        i -= 1
    return " ".join(parts[i:])


PARTICLES = {
    "de", "van", "von", "der", "den", "del", "della", "di", "da", "du", "la", "le", "dos", "das", "do",
    "ter", "ten", "t", "af", "av", "zu", "zur", "y", "e", "mac", "st.", "saint", "bin", "ibn", "al",
}


def _as_list(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [v]
    if isinstance(v, list):
        return [str(x) for x in v if x is not None]
    return [str(v)]


def _section_bullets(body: str, heading: str) -> list[str]:
    """Top-level bullets under `## <heading>` up to the next `##`."""
    m = re.search(rf"^##\s+{re.escape(heading)}\s*$", body, re.MULTILINE)
    if not m:
        return []
    rest = body[m.end() :]
    nxt = re.search(r"^##\s", rest, re.MULTILINE)
    section = rest[: nxt.start()] if nxt else rest
    out = []
    for line in section.splitlines():
        if re.match(r"^[-*]\s+\S", line):
            out.append(re.sub(r"^[-*]\s+", "", line).strip())
    return out
