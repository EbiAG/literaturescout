"""
The relevance profile as themes, and the recall-first ranking of a day's
pool.

Every paper is compared with every theme statement. A paper's score is its
best weighted theme match, so it only has to fit one interest. The top_n
go to the language model; a random sample of the cut papers goes too, as
the miss audit; title-only papers are never cut on their weak vector.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .base import Embedder, Vector, dot, normalise, paper_text
from .settings import Theme

# How an interest is written, one from each of five fields: shown on the
# Interests page as examples, never filled in for the user.
INTEREST_EXAMPLES: list[dict] = [
    {
        "field": "Neuroscience",
        "name": "Sleep and memory",
        "text": "How sleep supports learning and memory: memory consolidation, hippocampal replay, sleep stages and oscillations, sleep deprivation, in humans and animal models.",
    },
    {
        "field": "Ecology",
        "name": "Plant and pollinator networks",
        "text": "Interactions between flowering plants and their pollinators: network structure, specialisation, pollinator decline, and how land use and climate change alter pollination.",
    },
    {
        "field": "Cell biology",
        "name": "Autophagy and ageing",
        "text": "How cells recycle their own components and how this changes with age: autophagy pathways, mitochondrial quality control, lysosomes, links to neurodegeneration and lifespan.",
    },
    {
        "field": "Computational methods",
        "name": "Machine learning for microscopy",
        "text": "Deep learning for biological images: segmentation, cell tracking, denoising, self-supervised models, and benchmarks and tools for microscopy data.",
    },
    {
        "field": "Public health",
        "name": "Antimicrobial resistance",
        "text": "How resistance to antibiotics emerges and spreads: surveillance, transmission in hospitals and communities, antibiotic stewardship, genomic epidemiology of resistant bacteria.",
    },
]


@dataclass
class PaperFit:
    index: int  # position in the pool
    sims: list[float]  # unweighted cosine similarity per theme, in theme order
    best_theme: int  # index into themes of the best weighted match
    score: float  # weight * sim of that theme
    title_only: bool = False

    def as_record(self, themes: list[Theme]) -> dict:
        return {
            "embed_score": round(self.score, 4),
            "best_theme": themes[self.best_theme].name if themes else None,
            "theme_fits": {t.name: round(s, 4) for t, s in zip(themes, self.sims, strict=False)},
        }


@dataclass
class Ranking:
    themes: list[Theme]
    fits: list[PaperFit]  # pool order
    kept: list[int] = field(default_factory=list)  # pool indices, best first
    cut: list[int] = field(default_factory=list)  # pool indices, best first
    audit: list[int] = field(default_factory=list)  # random sample of `cut`
    protected: list[int] = field(default_factory=list)  # title-only papers kept regardless
    top_n: int = 0

    @property
    def cutoff(self) -> float | None:
        """The lowest kept score: where the line fell."""
        scores = [self.fits[i].score for i in self.kept if i not in self.protected]
        return round(min(scores), 4) if scores else None

    def near_misses(self, n: int = 10) -> list[int]:
        return [i for i in self.cut if i not in self.audit][:n]

    def histogram(self, bins: int = 20) -> list[dict]:
        """Counts of pool scores per bin, for the Settings chart."""
        scores = [f.score for f in self.fits]
        if not scores:
            return []
        lo, hi = min(scores), max(scores)
        width = (hi - lo) / bins or 1.0
        out = [{"from": round(lo + k * width, 4), "to": round(lo + (k + 1) * width, 4), "count": 0, "kept": 0} for k in range(bins)]
        kept = set(self.kept)
        for i, s in enumerate(scores):
            k = min(int((s - lo) / width), bins - 1)
            out[k]["count"] += 1
            if i in kept:
                out[k]["kept"] += 1
        return out


# ------------------------------------------------------------------ steps --
def embed_themes(embedder: Embedder, themes: list[Theme]) -> list[Vector]:
    return [normalise(v) for v in embedder.embed([t.text for t in themes], kind="query")]


def embed_papers(embedder: Embedder, papers: list[dict], batch_size: int = 16) -> list[Vector]:
    out: list[Vector] = []
    texts = [paper_text(p) for p in papers]
    for i in range(0, len(texts), batch_size):
        out.extend(normalise(v) for v in embedder.embed(texts[i : i + batch_size], kind="document"))
    return out


def fit_papers(paper_vecs: list[Vector], theme_vecs: list[Vector], themes: list[Theme], papers: list[dict]) -> list[PaperFit]:
    """Cosine similarity of every paper with every theme; best weighted match wins."""
    fits = []
    for i, sims in enumerate(sims_matrix(paper_vecs, theme_vecs)):
        weighted = [t.weight * s for t, s in zip(themes, sims, strict=False)]
        best = max(range(len(weighted)), key=weighted.__getitem__) if weighted else 0
        p = papers[i] if i < len(papers) else {}
        status = p.get("abstract_status")
        title_only = status == "title-only" if status else not (p.get("abstract") or "").strip()
        fits.append(PaperFit(index=i, sims=sims, best_theme=best, score=weighted[best] if weighted else 0.0, title_only=title_only))
    return fits


def sims_matrix(paper_vecs: list[Vector], theme_vecs: list[Vector]) -> list[list[float]]:
    """Cosine of every paper with every theme (unit vectors in, so a dot
    product). numpy when present: a day against a handful of themes at a
    4096-wide model is a second of pure-Python dot products, milliseconds here."""
    if not paper_vecs or not theme_vecs:
        return [[dot(pv, tv) for tv in theme_vecs] for pv in paper_vecs]
    try:
        import numpy as np
    except ImportError:  # pragma: no cover - numpy is a dependency; the pure path is the reference
        return [[dot(pv, tv) for tv in theme_vecs] for pv in paper_vecs]
    p = np.asarray(paper_vecs, dtype=np.float64)
    t = np.asarray(theme_vecs, dtype=np.float64)
    return (p @ t.T).tolist()


def rank(
    fits: list[PaperFit],
    themes: list[Theme],
    top_n: int,
    audit_sample: int = 5,
    protect_title_only: bool = True,
    rng: random.Random | None = None,
) -> Ranking:
    order = sorted(range(len(fits)), key=lambda i: -fits[i].score)
    protected = [i for i in order if protect_title_only and fits[i].title_only]
    ranked = [i for i in order if i not in protected]
    kept = ranked[:top_n]
    cut = ranked[top_n:]
    rng = rng or random.Random()
    audit = sorted(rng.sample(cut, min(audit_sample, len(cut))), key=lambda i: -fits[i].score) if audit_sample > 0 else []
    return Ranking(themes=themes, fits=fits, kept=kept + protected, cut=cut, audit=audit, protected=protected, top_n=top_n)


def rank_pool(
    embedder: Embedder,
    papers: list[dict],
    themes: list[Theme],
    top_n: int,
    audit_sample: int = 5,
    protect_title_only: bool = True,
    batch_size: int = 16,
    rng: random.Random | None = None,
    paper_vecs: list[Vector] | None = None,
) -> tuple[Ranking, list[Vector]]:
    """Embed (or reuse `paper_vecs`), fit, rank. Returns the ranking and the
    paper vectors so the caller can store them for previews."""
    if not themes:
        raise ValueError("no interests to rank against")
    theme_vecs = embed_themes(embedder, themes)
    if paper_vecs is None:
        paper_vecs = embed_papers(embedder, papers, batch_size)
    fits = fit_papers(paper_vecs, theme_vecs, themes, papers)
    return rank(fits, themes, top_n, audit_sample, protect_title_only, rng), paper_vecs
