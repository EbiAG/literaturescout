"""
Embeddings for the scout's prefilter (contracts/embeddings.md).

    from literaturescout_pipeline.embeddings import EmbeddingSettings, make_embedder, rank_pool
    settings = EmbeddingSettings.from_mapping(config["embeddings"])
    if settings.active:
        ranking, vecs = rank_pool(make_embedder(settings), papers, settings.themes, settings.top_n)
"""

from __future__ import annotations

from .base import Embedder, EmbedderError, EmbedderUnavailable, paper_text
from .profile import INTEREST_EXAMPLES, PaperFit, Ranking, fit_papers, rank, rank_pool
from .settings import CURATED, EmbeddingSettings, ModelInfo, Theme, curated


def make_embedder(settings: EmbeddingSettings, **kwargs) -> Embedder:
    if settings.mode == "off":
        raise EmbedderUnavailable("The ranking model is not set up: choose where it runs.")
    if settings.mode == "endpoint":
        from .endpoint import EndpointEmbedder

        return EndpointEmbedder(settings, **kwargs)
    from .local import LocalEmbedder

    return LocalEmbedder(settings, **kwargs)


__all__ = [
    "CURATED",
    "INTEREST_EXAMPLES",
    "Embedder",
    "EmbedderError",
    "EmbedderUnavailable",
    "EmbeddingSettings",
    "ModelInfo",
    "PaperFit",
    "Ranking",
    "Theme",
    "curated",
    "fit_papers",
    "make_embedder",
    "paper_text",
    "rank",
    "rank_pool",
]
