"""
The `[embeddings]` configuration block and the curated model list.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

MODES = ("off", "local", "endpoint")

# Servers with an OpenAI-compatible /embeddings route, as Settings → Ranking offers them
# (the language model's presets, llm/settings.py, are the same idea). "local": on this
# computer or in the lab, no key; "api": a cloud account, with a key.
PRESETS: dict[str, dict[str, str]] = {
    "ollama": {"mode": "local", "base_url": "http://localhost:11434/v1", "model": "qwen3-embedding:8b"},
    "lmstudio": {"mode": "local", "base_url": "http://localhost:1234/v1", "model": ""},
    "openai": {"mode": "api", "base_url": "https://api.openai.com/v1", "model": "text-embedding-3-small"},
    "mistral": {"mode": "api", "base_url": "https://api.mistral.ai/v1", "model": "mistral-embed"},
    "gemini": {"mode": "api", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-embedding-001"},
    "voyage": {"mode": "api", "base_url": "https://api.voyageai.com/v1", "model": "voyage-3.5"},
}
OLLAMA_URL = PRESETS["ollama"]["base_url"]


@dataclass
class Theme:
    """One interest statement of the relevance profile."""

    name: str
    text: str
    weight: float = 1.0

    @classmethod
    def from_mapping(cls, d: dict[str, Any]) -> Theme:
        return cls(name=str(d.get("name", "")).strip(), text=str(d.get("text", "")).strip(), weight=float(d.get("weight", 1.0)))


@dataclass
class ModelInfo:
    """A curated model: what the Settings page offers before a custom id."""

    repo_id: str
    size_mb: int  # download size, approximate
    dim: int
    vram_gb: float  # free VRAM needed to run on the GPU; 0 = CPU is fine
    note: str
    query_prefix: str = ""  # prepended to theme statements (not to papers)
    max_seq_length: int = 1024


QWEN_TASK = "Given a researcher's interest profile, retrieve newly published papers relevant to it."
QWEN_PREFIX = f"Instruct: {QWEN_TASK}\nQuery:"
BGE_PREFIX = "Represent this sentence for searching relevant passages: "

CURATED: list[ModelInfo] = [
    ModelInfo("BAAI/bge-small-en-v1.5", 130, 384, 0, "small and quick on a CPU; the default", BGE_PREFIX, 512),
    ModelInfo("BAAI/bge-base-en-v1.5", 440, 768, 0, "better than small, still fine on a CPU", BGE_PREFIX, 512),
    ModelInfo("Qwen/Qwen3-Embedding-0.6B", 1200, 1024, 3.0, "strong; GPU with 3 GB free, or a slow CPU", QWEN_PREFIX),
    ModelInfo("Qwen/Qwen3-Embedding-4B", 8000, 2560, 10.0, "GPU with 10 GB free", QWEN_PREFIX),
    ModelInfo("Qwen/Qwen3-Embedding-8B", 16000, 4096, 18.0, "the pipeline's first tier; GPU with 18 GB free", QWEN_PREFIX),
]


def curated(repo_id: str) -> ModelInfo | None:
    for m in CURATED:
        if m.repo_id.lower() == repo_id.lower():
            return m
    return None


@dataclass
class EmbeddingSettings:
    mode: str = "off"  # off | local | endpoint
    model: str = "BAAI/bge-small-en-v1.5"  # local: Hugging Face id; endpoint: the server's model name
    device: str = "auto"  # local: auto | cpu | cuda
    models_dir: Path | None = None  # local: where downloads go (<app_state>/models)
    base_url: str = "http://localhost:11434/v1"  # endpoint
    api_key_env: str = "LITERATURESCOUT_EMBED_KEY"  # endpoint: env var holding a key, if the server wants one
    timeout_seconds: int = 300
    batch_size: int = 16

    top_n: int = 100  # candidates kept for the language model
    audit_sample: int = 5  # cut papers also scored, to measure misses
    protect_title_only: bool = True  # never cut a paper on its weak title-only vector
    themes: list[Theme] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"embeddings.mode must be one of {MODES}, not {self.mode!r}")
        if self.models_dir is not None:
            self.models_dir = Path(self.models_dir)
        # TOML and forms may hand over strings
        self.top_n, self.audit_sample = int(self.top_n), int(self.audit_sample)
        self.batch_size, self.timeout_seconds = int(self.batch_size), int(self.timeout_seconds)
        self.protect_title_only = bool(self.protect_title_only) if not isinstance(self.protect_title_only, str) else self.protect_title_only.lower() in ("1", "true", "yes")
        self.base_url = self.base_url.rstrip("/")

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> EmbeddingSettings:
        data = dict(data or {})
        themes = [Theme.from_mapping(t) for t in data.pop("themes", []) or [] if isinstance(t, dict)]
        known = set(cls.__dataclass_fields__)
        return cls(themes=[t for t in themes if t.text], **{k: v for k, v in data.items() if k in known and k != "themes"})

    @property
    def active(self) -> bool:
        """A prefilter runs only with a backend and at least one theme."""
        return self.mode != "off" and bool(self.themes)

    @property
    def provider(self) -> str:
        return urlparse(self.base_url).netloc or self.base_url

    @property
    def info(self) -> ModelInfo | None:
        return curated(self.model)
