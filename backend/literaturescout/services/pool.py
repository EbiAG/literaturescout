"""
The day's pool (contracts/pool.md), read from `<app_state>/pool/`, where
the scout writes it; a day with two runs shows both. Read-only: days with counts,
one day's papers with filters, one feed's papers across days (the Feeds
page drawer). Files are cached by mtime and size.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from pathlib import Path

from pydantic import BaseModel

from literaturescout_pipeline.scout.scoring import KEEP_MIN, MAYBE_MIN
from literaturescout_pipeline.tag_style import topic_tag

log = logging.getLogger(__name__)
FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})(?:_(\d+))?\.json$")
FATES = ("fetched", "kept", "cut", "audit", "keep", "maybe", "drop", "unscored")


class PoolPaper(BaseModel):
    title: str
    journal: str | None = None
    feed: str | None = None
    feed_name: str | None = None  # the user's display name for the feed, when known
    journal_is_feed: bool = False  # set by the API: `journal` is the feed's RSS title, not a journal
    spot_check: bool = False  # ranked lower but sent to the model anyway; `fate` is then the model's verdict
    doi: str | None = None
    link: str | None = None
    abstract: str | None = None
    title_only: bool = False
    fate: str
    score: int | None = None
    tags: list[str] = []
    relevance: str | None = None
    embed_score: float | None = None
    best_theme: str | None = None
    date: str  # the run's day


class PoolDay(BaseModel):
    date: str
    started: str | None = None
    mode: str
    model: str | None = None
    embed_model: str | None = None
    digest: str | None = None
    counts: dict[str, int]
    files: list[str]


class PoolDayDetail(PoolDay):
    papers: list[PoolPaper]
    feeds: list[dict]  # [{url, name, count}] in the day's order
    fates: list[str]  # the fates that occur, in FATES order


class FeedPapers(BaseModel):
    url: str
    days: int
    since: str
    papers: list[PoolPaper]  # newest day first, pool order within a day
    counts: dict[str, int]
    runs: int  # pool files that listed this feed's papers


class PoolService:
    def __init__(self, pool_dir: Path | list[Path] | None):
        """One folder or several (the app's own first; a folder that does not exist is simply empty)."""
        dirs = [pool_dir] if isinstance(pool_dir, Path) else list(pool_dir or [])
        self.dirs = [Path(d) for d in dirs if d]
        self.pool_dir = self.dirs[0] if self.dirs else None
        self._cache: dict[Path, tuple[tuple[int, int], dict | None]] = {}

    # ---- files -------------------------------------------------------------
    def _files_by_date(self) -> dict[str, list[Path]]:
        out: dict[str, list[Path]] = {}
        for d in self.dirs:
            if not d.is_dir():
                continue
            for p in d.iterdir():
                m = FILE_RE.match(p.name)
                if m and p.is_file():
                    out.setdefault(m.group(1), []).append(p)
        for files in out.values():
            files.sort(key=lambda p: (len(p.name), p.name))  # 2026-11-09.json, _2, _3, ... _10; folder order on ties
        return out

    def _load(self, path: Path) -> dict | None:
        try:
            st = path.stat()
        except OSError:
            return None
        sig = (st.st_mtime_ns, st.st_size)
        hit = self._cache.get(path)
        if hit and hit[0] == sig:
            return hit[1]
        data: dict | None
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict) or not isinstance(data.get("papers"), list):
                data = None
        except (OSError, ValueError) as e:
            log.warning("unreadable pool file %s: %s", path, e)
            data = None
        self._cache[path] = (sig, data)
        return data

    # ---- queries -----------------------------------------------------------
    def days(self) -> list[PoolDay]:
        """Newest first; several runs on one day merge into one entry."""
        out = []
        for day, files in sorted(self._files_by_date().items(), reverse=True):
            s = self._summary(day, files)
            if s is not None:
                out.append(s)
        return out

    def _summary(self, day: str, files: list[Path]) -> PoolDay | None:
        datas = [d for d in (self._load(f) for f in files) if d]
        if not datas:
            return None
        counts: dict[str, int] = {}
        for d in datas:
            for k, v in (d.get("counts") or {}).items():
                counts[k] = counts.get(k, 0) + int(v)
        last = datas[-1]
        return PoolDay(
            date=day,
            started=last.get("started"),
            mode=str(last.get("mode") or "model"),
            model=next((d.get("model") for d in reversed(datas) if d.get("model")), None),
            embed_model=next((d.get("embed_model") for d in reversed(datas) if d.get("embed_model")), None),
            digest=next((d.get("digest") for d in reversed(datas) if d.get("digest")), None),
            counts=counts,
            files=[f.name for f in files],
        )

    def summary(self, day: str) -> PoolDay | None:
        files = self._files_by_date().get(day)
        return self._summary(day, files) if files else None

    def day(self, day: str, names: dict[str, str] | None = None) -> PoolDayDetail | None:
        files = self._files_by_date().get(day)
        if not files:
            return None
        summary = self._summary(day, files)
        if summary is None:
            return None
        papers: list[PoolPaper] = []
        for f in files:
            d = self._load(f)
            if d:
                papers.extend(_paper(p, day, names) for p in d["papers"] if isinstance(p, dict) and p.get("title"))
        feeds: dict[str, dict] = {}
        for p in papers:
            key = p.feed or ""
            f = feeds.setdefault(key, {"url": p.feed, "name": p.feed_name or p.journal, "count": 0})
            f["count"] += 1
        present = {p.fate for p in papers}
        # counts as the page shows them: spot checks under their verdict, plus how many there were
        counts = {"fetched": len(papers), **{f: sum(1 for p in papers if p.fate == f) for f in FATES[1:] if f in present}}
        if any(p.spot_check for p in papers):
            counts["spot_check"] = sum(1 for p in papers if p.spot_check)
        base = summary.model_dump()
        base["counts"] = counts
        return PoolDayDetail(**base, papers=papers, feeds=list(feeds.values()), fates=[f for f in FATES if f in present])

    def for_feed(self, url: str, days: int = 30, names: dict[str, str] | None = None, today: date | None = None) -> FeedPapers:
        today = today or date.today()
        since = (today - timedelta(days=max(1, days))).isoformat()
        papers: list[PoolPaper] = []
        counts: dict[str, int] = {}
        runs = 0
        for day, files in sorted(self._files_by_date().items(), reverse=True):
            if day < since:
                continue
            for f in files:
                d = self._load(f)
                if not d:
                    continue
                mine = [p for p in d["papers"] if isinstance(p, dict) and p.get("feed") == url and p.get("title")]
                if mine:
                    runs += 1
                for p in mine:
                    rec = _paper(p, day, names)
                    papers.append(rec)
                    counts[rec.fate] = counts.get(rec.fate, 0) + 1
        return FeedPapers(url=url, days=days, since=since, papers=papers, counts=counts, runs=runs)


def filter_papers(papers: list[PoolPaper], fate: str | None = None, feed: str | None = None, q: str | None = None) -> list[PoolPaper]:
    needle = (q or "").strip().lower()
    out = []
    for p in papers:
        if fate and p.fate != fate:
            continue
        if feed and p.feed != feed:
            continue
        if needle and needle not in f"{p.title}\n{p.journal or ''}\n{p.abstract or ''}\n{p.relevance or ''}".lower():
            continue
        out.append(p)
    return out


DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")


def shown_fate(fate: str, score) -> tuple[str, bool]:
    """The outcome a page shows, and whether the paper was a spot check. A
    spot check (stored as `audit`) is a paper ranked lower but scored anyway;
    what happened to it is the model's verdict, read from its score with the
    scorer's own thresholds."""
    if fate != "audit":
        return fate, False
    if not isinstance(score, (int, float)):
        return "unscored", True
    return ("keep" if score >= KEEP_MIN else "maybe" if score >= MAYBE_MIN else "drop"), True


def _paper(p: dict, day: str, names: dict[str, str] | None) -> PoolPaper:
    feed = p.get("feed")
    tags = p.get("tags")
    score = p.get("score")
    doi = str(p.get("doi") or "").strip()
    fate, spot = shown_fate(str(p.get("fate") or "fetched"), score)
    return PoolPaper(
        title=str(p.get("title") or "Untitled"),
        journal=p.get("journal"),
        feed=feed,
        feed_name=(names or {}).get(feed) if feed else None,
        # only a real DOI is one: a ScienceDirect PII in this field (older pool files) would make a doi.org link that fails,
        # and the paper's `link` already points at its ScienceDirect page
        doi=doi if DOI_RE.match(doi) else None,
        link=p.get("link") if p.get("link") not in (None, "N/A") else None,
        abstract=(p.get("abstract") or None),
        title_only=p.get("abstract_status") == "title-only" or not (p.get("abstract") or "").strip(),
        fate=fate,
        spot_check=spot,
        score=int(score) if isinstance(score, (int, float)) else None,
        tags=[str(t) if str(t) in ("Unsorted", "Unscored") else topic_tag(str(t)) for t in tags] if isinstance(tags, list) else [],
        relevance=p.get("relevance") or None,
        embed_score=p.get("embed_score"),
        best_theme=p.get("best_theme"),
        date=day,
    )
