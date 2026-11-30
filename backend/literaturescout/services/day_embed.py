"""
The digest map's vectors: a pool day embedded by the app
itself, with the configured `[embeddings]` backend and the Interests
themes, into the per-day store the in-app scout also writes
(`<app_state>/embeddings/<date>.json/.vec`, contracts/embeddings.md).

A day with no stored vectors (a run without embeddings, or a day from
before the app ran the scout) is embedded the first time its map is opened: the
app embeds the day in a background thread, one day at a time, and the
page polls. A stored day is reused as long as it came from the same pool
file(s) and the same model; edited themes only re-embed the themes and
recompute the fits from the stored paper vectors.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from literaturescout_pipeline.embeddings import EmbeddingSettings, Theme, make_embedder, rank_pool
from literaturescout_pipeline.embeddings import store as embed_store
from literaturescout_pipeline.embeddings.base import EmbedderError, normalise, paper_text

from .pool import PoolDayDetail, PoolPaper, PoolService

log = logging.getLogger(__name__)

STATUSES = ("ready", "embedding", "none", "stale", "off", "error", "no_pool")
THEMES_CHANGED = "The interests changed since this day was mapped: the fits are updated."
# the map's not-set-up lines (review D19); the page links the last word to its Settings tab
NOT_SET_UP = "The ranking model is not set up: choose where it runs in Settings → Ranking."
NO_INTERESTS = "No interests yet: add some in Settings → Interests."
WHY_STALE = {
    "themes": THEMES_CHANGED,
    "model": "The ranking model changed since this day was mapped.",
    "pool": "The day's fetched papers changed since it was mapped.",
}


class MapTheme(BaseModel):
    name: str
    weight: float = 1.0


class MapPaper(BaseModel):
    index: int  # position in the day's pool
    title: str
    journal: str | None = None
    feed_name: str | None = None
    doi: str | None = None
    link: str | None = None
    fate: str
    spot_check: bool = False  # ranked lower but sent to the model anyway
    score: int | None = None
    tags: list[str] = []
    relevance: str | None = None
    title_only: bool = False
    best_theme: str | None = None
    embed_score: float | None = None  # weighted fit of the best theme
    fits: list[float] = []  # unweighted cosine per theme, theme order


class MapResponse(BaseModel):
    day: str
    status: str  # one of STATUSES
    done: int = 0
    total: int = 0
    message: str | None = None  # for error / off / stale: why, in words
    model: str | None = None  # the embedder's label when ready
    embedded_at: str | None = None
    refit_at: str | None = None
    themes: list[MapTheme] = []
    papers: list[MapPaper] = []
    counts: dict[str, int] = {}


# ---- across days----------------------------------------------
GROUPS = {"keep": "keep", "kept": "keep", "maybe": "maybe", "drop": "drop", "cut": "cut"}  # the lines drawn per day; other fates are "other"
DEFAULT_FATES = frozenset({"keep", "kept", "maybe"})


class RangeDay(BaseModel):
    day: str
    status: str  # ready | missing | stale | embedding
    counts: dict[str, int] = {}
    median_best: dict[str, float] = {}  # group -> median of the papers' best (unweighted) fit
    message: str | None = None


class RangePaper(BaseModel):
    """A paper of the range: what the map's side panel shows, so a paper looks
    the same whether it came from one day or a range."""

    day: str
    index: int
    title: str
    fate: str
    spot_check: bool = False  # ranked lower but sent to the model anyway
    score: int | None = None
    journal: str | None = None
    feed_name: str | None = None
    doi: str | None = None
    link: str | None = None
    tags: list[str] = []
    relevance: str | None = None
    title_only: bool = False
    best_theme: str | None = None
    fits: list[float] = []


class RangeMapResponse(BaseModel):
    start: str
    end: str
    status: str  # ready | off
    message: str | None = None
    model: str | None = None
    themes: list[MapTheme] = []
    days: list[RangeDay] = []
    papers: list[RangePaper] = []
    unmapped: int = 0  # days with a pool whose store is missing or stale


@dataclass
class _Job:
    day: str
    status: str = "embedding"
    done: int = 0
    total: int = 0
    message: str | None = None
    refit_only: bool = False


@dataclass
class DayEmbedService:
    embeddings_dir: Path
    pool: PoolService
    settings_fn: Callable[[], EmbeddingSettings]  # read at every call: the settings can change while the app runs
    embedder_factory: Callable = make_embedder
    names_fn: Callable[[], dict[str, str]] | None = None  # feed URL -> display name
    _jobs: dict[str, _Job] = field(default_factory=dict)
    _queue: list[str] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _worker: threading.Thread | None = None

    # ---- what the page asks -------------------------------------------------
    def map(self, day: str) -> MapResponse:
        job = self._jobs.get(day)
        if job and job.status in ("embedding", "error"):
            return MapResponse(day=day, status=job.status, done=job.done, total=job.total, message=job.message)
        s = self.settings_fn()
        if not s.active:
            msg = NOT_SET_UP if s.mode == "off" else NO_INTERESTS
            return MapResponse(day=day, status="off", message=msg)
        detail = self._detail(day)
        if detail is None:
            return MapResponse(day=day, status="no_pool", message="Nothing was fetched that day.")
        loaded = embed_store.load(self.embeddings_dir, day)
        if loaded is None:
            return MapResponse(day=day, status="none", total=len(detail.papers))
        meta, _vecs = loaded
        why = self._stale(meta, detail, s)
        if why:
            return MapResponse(day=day, status="stale", total=len(detail.papers), message=WHY_STALE[why])
        return self._ready(day, meta, detail)

    def start(self, day: str) -> MapResponse:
        """Queue the day (embed, or refit when only the themes changed) unless it is ready or running."""
        current = self.map(day)
        if current.status not in ("none", "stale", "error"):
            return current
        with self._lock:
            job = self._jobs.get(day)
            if job and job.status == "embedding":
                return current
            self._jobs[day] = _Job(day=day, total=current.total, refit_only=current.message == THEMES_CHANGED)
            if day not in self._queue:
                self._queue.append(day)
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run_queue, name="day-embed", daemon=True)
                self._worker.start()
        return self.map(day)

    def range(self, start: str, end: str, fates: set[str] | None = DEFAULT_FATES, with_papers: bool = True) -> RangeMapResponse:
        """Every pool day in [start, end]: ready days contribute their papers
        (those of the wanted fates; None = all) with fits against the current
        themes, and per-day medians for the lines; the others say why not."""
        s = self.settings_fn()
        if not s.active:
            msg = NOT_SET_UP if s.mode == "off" else NO_INTERESTS
            return RangeMapResponse(start=start, end=end, status="off", message=msg)
        out = RangeMapResponse(start=start, end=end, status="ready", themes=[MapTheme(name=t.name, weight=t.weight) for t in s.themes])
        for pd in sorted((d for d in self.pool.days() if start <= d.date <= end), key=lambda d: d.date):
            day = pd.date
            job = self._jobs.get(day)
            if job and job.status == "embedding":
                out.days.append(RangeDay(day=day, status="embedding"))
                out.unmapped += 1
                continue
            detail = self._detail(day)
            if detail is None:
                continue
            meta = embed_store.load_meta(self.embeddings_dir, day)
            if meta is None:
                out.days.append(RangeDay(day=day, status="missing", counts=dict(detail.counts)))
                out.unmapped += 1
                continue
            why = self._stale(meta, detail, s)
            if why:
                out.days.append(RangeDay(day=day, status="stale", counts=dict(detail.counts), message=WHY_STALE[why]))
                out.unmapped += 1
                continue
            ready = self._ready(day, meta, detail)
            out.model = out.model or ready.model
            groups: dict[str, list[float]] = {}
            for p in ready.papers:
                if p.fits:
                    groups.setdefault(GROUPS.get(p.fate, "other"), []).append(max(p.fits))
                if with_papers and p.fits and (fates is None or p.fate in fates):
                    out.papers.append(RangePaper(day=day, index=p.index, title=p.title, fate=p.fate, spot_check=p.spot_check, score=p.score, journal=p.journal, feed_name=p.feed_name, doi=p.doi, link=p.link, tags=p.tags, relevance=p.relevance, title_only=p.title_only, best_theme=p.best_theme, fits=p.fits))
            out.days.append(RangeDay(day=day, status="ready", counts=ready.counts, median_best={g: round(_median(v), 4) for g, v in groups.items()}))
        return out

    def start_many(self, days: list[str]) -> list[str]:
        """Queue every day of the list that is not ready or running; returns the days queued."""
        queued = []
        for day in days:
            before = self.map(day).status
            if before in ("none", "stale", "error") and self.start(day).status == "embedding":
                queued.append(day)
        return queued

    def wait(self, timeout: float = 60.0) -> None:
        """Tests: block until the queue is empty."""
        w = self._worker
        if w is not None:
            w.join(timeout)

    # ---- the work ------------------------------------------------------------
    def _run_queue(self) -> None:
        while True:
            with self._lock:
                if not self._queue:
                    return
                day = self._queue.pop(0)
            job = self._jobs[day]
            try:
                self._embed_day(job)
                job.status = "done"
            except EmbedderError as e:
                job.status, job.message = "error", str(e)
            except Exception as e:
                log.exception("embedding %s failed", day)
                job.status, job.message = "error", str(e)[:300] or "Mapping failed."

    def _embed_day(self, job: _Job) -> None:
        s = self.settings_fn()
        if not s.active:
            raise EmbedderError("The ranking model is not set up.")
        detail = self._detail(job.day)
        if detail is None:
            raise EmbedderError("No fetched papers for this day.")
        papers = [_as_dict(p) for p in detail.papers]
        job.total = len(papers)
        emb = self.embedder_factory(s)
        loaded = embed_store.load(self.embeddings_dir, job.day) if job.refit_only else None
        if loaded is not None and self._stale(loaded[0], detail, s) == "themes":
            vecs = loaded[1]  # the papers' vectors stand; only the themes are embedded again
            job.done = job.total
            embedded_at, refit_at = loaded[0].get("embedded_at"), _now()
        else:
            vecs = []
            texts = [paper_text(p) for p in papers]
            step = max(1, s.batch_size)
            for i in range(0, len(texts), step):
                vecs.extend(normalise(v) for v in emb.embed(texts[i : i + step], kind="document"))
                job.done = len(vecs)
            embedded_at, refit_at = _now(), None
        ranking, vecs = rank_pool(emb, papers, s.themes, s.top_n, s.audit_sample, s.protect_title_only, s.batch_size, paper_vecs=vecs)
        days = embed_store.days(self.embeddings_dir)
        extra = {
            "embed_model": s.model,
            "pool": {"files": list(detail.files), "count": len(papers)},
            "embedded_at": embedded_at,
            "refit_at": refit_at,
            "source": "app",
        }
        embed_store.save(self.embeddings_dir, job.day, papers, vecs, ranking, emb.label, extra=extra, latest=not days or job.day >= max(days))

    # ---- helpers ---------------------------------------------------------------
    def _detail(self, day: str) -> PoolDayDetail | None:
        detail = self.pool.day(day, self.names_fn() if self.names_fn else None)
        return detail if detail is not None and detail.papers else None

    @staticmethod
    def _stale(meta: dict, detail: PoolDayDetail, s: EmbeddingSettings) -> str | None:
        """Why a stored day cannot be shown as it is: "model", "pool", "themes" or None."""
        if meta.get("embed_model") and meta["embed_model"] != s.model:
            return "model"
        pool = meta.get("pool") or {}
        if pool and (pool.get("files") != list(detail.files) or pool.get("count") != len(detail.papers)):
            return "pool"
        if not pool and len(meta.get("papers") or []) != len(detail.papers):
            return "pool"
        stored = [(t.get("name"), t.get("text"), float(t.get("weight", 1.0))) for t in meta.get("themes") or []]
        if stored != [(t.name, t.text, float(t.weight)) for t in s.themes]:
            return "themes"
        return None

    @staticmethod
    def _ready(day: str, meta: dict, detail: PoolDayDetail) -> MapResponse:
        themes = [Theme(**t) for t in meta.get("themes") or []]
        fits = meta.get("fits") or []
        papers = []
        counts: dict[str, int] = {}
        for i, p in enumerate(detail.papers):
            f = fits[i] if i < len(fits) else {}
            best = f.get("best_theme")
            papers.append(
                MapPaper(
                    index=i,
                    title=p.title,
                    journal=p.journal,
                    feed_name=p.feed_name,
                    doi=p.doi,
                    link=p.link,
                    fate=p.fate,
                    spot_check=p.spot_check,
                    score=p.score,
                    tags=p.tags,
                    relevance=p.relevance,
                    title_only=bool(f.get("title_only", p.title_only)),
                    best_theme=themes[best].name if isinstance(best, int) and best < len(themes) else None,
                    embed_score=f.get("score"),
                    fits=list(f.get("sims") or []),
                )
            )
            counts[p.fate] = counts.get(p.fate, 0) + 1
        return MapResponse(
            day=day,
            status="ready",
            done=len(papers),
            total=len(papers),
            model=meta.get("model"),
            embedded_at=meta.get("embedded_at"),
            refit_at=meta.get("refit_at"),
            themes=[MapTheme(name=t.name, weight=t.weight) for t in themes],
            papers=papers,
            counts=counts,
        )


def _as_dict(p: PoolPaper) -> dict:
    """What the ranking and the store want of a pool paper."""
    return {
        "title": p.title,
        "journal": p.journal,
        "doi": p.doi,
        "link": p.link,
        "abstract": p.abstract or "",
        "abstract_status": "title-only" if p.title_only or not (p.abstract or "").strip() else "ok",
    }


def _median(values: list[float]) -> float:
    v = sorted(values)
    n = len(v)
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2


def _now() -> str:
    return datetime.now().replace(microsecond=0).isoformat()
