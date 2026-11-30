"""
Digest service: finds `Daily_Digest_*.md` files in the feeds folder, parses
them on demand (cached by path, mtime and size) and merges same-day `_N`
files in order. Read-only.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel

from ..parsers.digest import DIGEST_FILE_RE, DigestPaper, norm_title, parse_digest

log = logging.getLogger(__name__)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class DigestSummary(BaseModel):
    date: str
    keep: int
    maybe: int
    title_only: int
    files: list[str]
    pool_only: bool = False  # a day the in-app scout fetched (pool) but wrote no digest (fetch mode)
    ranked_only: bool = False  # ranked by embeddings, no language model (sidecar `ranked_only`): no Maybe


class Digest(DigestSummary):
    papers: list[DigestPaper]
    journals: list[str]
    tags: list[str]
    model: str | None = None  # sidecar: the model label that scored the day (in-app scout)
    prefilter: dict | None = None  # sidecar: pool, kept, cutoff, misses
    scored: bool = False  # True when a sidecar gave the papers scores


class DigestIndex(BaseModel):
    days: list[DigestSummary]  # newest first
    latest: str | None
    first: str | None


@dataclass
class _Cached:
    mtime_ns: int
    size: int
    papers: list[DigestPaper]
    sidecar_sig: tuple[int, int] | None = None  # (mtime_ns, size) of the .json, if any
    sidecar: dict | None = None  # the sidecar's run-level data (model, counts, prefilter)


def _sidecar_sig(path: Path) -> tuple[int, int] | None:
    side = path.with_suffix(".json")
    try:
        st = side.stat()
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _paper_key(doi: str | None, title: str) -> str:
    return (doi or "").lower() or "t:" + norm_title(title)


def _apply_sidecar(path: Path, papers: list[DigestPaper]) -> dict | None:
    """Merge the in-app scout's sidecar (contracts/digest.md "Sidecar") into
    the parsed papers: model score, embed score, best theme, theme fits.
    Returns the run-level part, or None when there is no sidecar."""
    side = path.with_suffix(".json")
    if not side.is_file():
        return None
    try:
        data = json.loads(side.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        log.warning("unreadable digest sidecar %s: %s", side, e)
        return None
    by_key = {_paper_key(p.get("doi"), p.get("title") or ""): p for p in data.get("papers", []) if isinstance(p, dict)}
    for p in papers:
        s = by_key.get(_paper_key(p.doi, p.title))
        if not s:
            continue
        p.score = s.get("score")
        p.embed_score = s.get("embed_score")
        p.best_theme = s.get("best_theme")
        p.theme_fits = s.get("theme_fits")
    return {k: data.get(k) for k in ("model", "counts", "prefilter", "date", "ranked_only") if k in data}


class DigestService:
    def __init__(self, feeds_dir: Path | None):
        self.feeds_dir = feeds_dir
        self._cache: dict[Path, _Cached] = {}

    # ---- files -----------------------------------------------------------
    def _files_by_date(self) -> dict[str, list[Path]]:
        if self.feeds_dir is None or not self.feeds_dir.is_dir():
            return {}
        by_date: dict[str, list[tuple[int, Path]]] = {}
        for p in self.feeds_dir.iterdir():
            m = DIGEST_FILE_RE.match(p.name)
            if not m or not p.is_file():
                continue
            seq = int(m.group(2)) if m.group(2) else 1
            by_date.setdefault(m.group(1), []).append((seq, p))
        return {d: [p for _, p in sorted(v)] for d, v in by_date.items()}

    def _parse(self, path: Path) -> list[DigestPaper]:
        st = path.stat()
        sig = _sidecar_sig(path)
        hit = self._cache.get(path)
        if hit and hit.mtime_ns == st.st_mtime_ns and hit.size == st.st_size and hit.sidecar_sig == sig:
            return hit.papers
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        papers = parse_digest(text)
        side = _apply_sidecar(path, papers) if sig else None
        self._cache[path] = _Cached(st.st_mtime_ns, st.st_size, papers, sig, side)
        return papers

    def sidecar(self, path: Path) -> dict | None:
        """Run-level sidecar data for one digest file (parses on demand)."""
        self._parse(path)
        hit = self._cache.get(path)
        return hit.sidecar if hit else None

    # ---- queries ---------------------------------------------------------
    def _merged(self, files: list[Path]) -> list[DigestPaper]:
        """Papers of one day: every file's KEEPs first, then MAYBEs, each
        paper once (by DOI, else normalised title; KEEP wins over MAYBE)."""
        papers = [p for f in files for p in self._parse(f)]
        ordered = [p for p in papers if p.bucket == "keep"] + [
            p for p in papers if p.bucket == "maybe"
        ]
        seen: set[str] = set()
        out: list[DigestPaper] = []
        for p in ordered:
            key = p.doi or "t:" + norm_title(p.title)
            if key in seen:
                continue
            seen.add(key)
            out.append(p)
        return out

    def _summary(self, day: str, files: list[Path]) -> DigestSummary:
        papers = self._merged(files)
        return DigestSummary(
            date=day,
            keep=sum(p.bucket == "keep" for p in papers),
            maybe=sum(p.bucket == "maybe" for p in papers),
            title_only=sum(p.title_only for p in papers),
            files=[f.name for f in files],
            ranked_only=any(bool((self.sidecar(f) or {}).get("ranked_only")) for f in files),
        )

    def index(self) -> DigestIndex:
        by_date = self._files_by_date()
        days = [self._summary(d, by_date[d]) for d in sorted(by_date, reverse=True)]
        return DigestIndex(
            days=days,
            latest=days[0].date if days else None,
            first=days[-1].date if days else None,
        )

    def get(self, day: str) -> Digest | None:
        if not DATE_RE.match(day):
            return None
        files = self._files_by_date().get(day)
        if not files:
            return None
        papers = self._merged(files)
        summary = self._summary(day, files)
        journals = sorted({p.journal for p in papers if p.journal}, key=str.lower)
        tags = sorted({t for p in papers for t in p.tags}, key=str.lower)
        side = next((s for s in (self.sidecar(f) for f in files) if s), None)
        return Digest(
            **summary.model_dump(),
            papers=papers,
            journals=journals,
            tags=tags,
            model=side.get("model") if side else None,
            prefilter=side.get("prefilter") if side else None,
            scored=any(p.score is not None for p in papers),
        )

    def latest(self) -> Digest | None:
        idx = self.index()
        return self.get(idx.latest) if idx.latest else None

    def neighbours(self, day: str) -> tuple[str | None, str | None]:
        """(previous digest date, next digest date) around `day`."""
        dates = sorted(self._files_by_date())
        prev = max((d for d in dates if d < day), default=None)
        nxt = min((d for d in dates if d > day), default=None)
        return prev, nxt
