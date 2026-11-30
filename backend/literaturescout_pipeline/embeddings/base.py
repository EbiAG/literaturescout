"""
Embeddings for the scout's prefilter (contracts/embeddings.md).

An `Embedder` turns texts into unit vectors. Two backends: `local`
(sentence-transformers, model downloaded into the app folder) and
`endpoint` (an OpenAI-compatible `/embeddings` route, e.g. Ollama). `off`
means no prefilter: every new paper goes to the language model.
"""

from __future__ import annotations

import math
from typing import Protocol, runtime_checkable

Vector = list[float]


class EmbedderError(Exception):
    """The embedder could not be used; the message is safe to show."""


class EmbedderUnavailable(EmbedderError):
    """No model, no server or no package: nothing was embedded."""


@runtime_checkable
class Embedder(Protocol):
    label: str  # "Qwen/Qwen3-Embedding-0.6B on cuda" / "nomic-embed-text via Ollama"
    model: str

    def embed(self, texts: list[str], kind: str = "document") -> list[Vector]:
        """Unit vectors, one per text. `kind` is "document" (a paper) or
        "query" (a theme statement): some models want a prefix on queries."""
        ...


def normalise(v: Vector) -> Vector:
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v] if n else list(v)


def dot(a: Vector, b: Vector) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


def paper_text(p: dict) -> str:
    """What gets embedded for a paper: title and abstract, whitespace folded."""
    title = " ".join((p.get("title") or "").split())
    abstract = " ".join((p.get("abstract") or "").split())
    if not abstract:
        return title
    return f"{title}. {abstract}" if title else abstract
