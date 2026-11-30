"""
Embeddings from an OpenAI-compatible `/embeddings` route: Ollama
(`ollama pull nomic-embed-text`, `qwen3-embedding:0.6b`, ...), LM Studio,
vLLM, or a cloud provider with a key. Same request shape everywhere:
`POST {base_url}/embeddings {"model": ..., "input": [...]}`.
"""

from __future__ import annotations

import json
from typing import Any

from ..llm.keys import redact, resolve_key
from .base import EmbedderError, EmbedderUnavailable, Vector
from .settings import EmbeddingSettings, curated


class EndpointEmbedder:
    def __init__(self, settings: EmbeddingSettings, http: Any = None, key: str | None = None):
        self.settings = settings
        self.model = settings.model
        self._http = http
        self._key = key if key is not None else resolve_key(settings.api_key_env, settings.provider)
        info = curated(settings.model)
        self.query_prefix = info.query_prefix if info else _prefix_for(settings.model)
        from ..llm.settings import server_name

        self.server = server_name(settings.provider)  # the proper name, for the label and the messages
        self.label = f"{self.model} via {self.server}"

    @property
    def http(self):
        if self._http is None:
            import requests

            self._http = requests.Session()
        return self._http

    def embed(self, texts: list[str], kind: str = "document") -> list[Vector]:
        if not texts:
            return []
        if kind == "query" and self.query_prefix:
            texts = [self.query_prefix + t for t in texts]
        elif kind == "document" and (dp := document_prefix_for(self.model)):
            texts = [dp + t for t in texts]
        headers = {"Content-Type": "application/json"}
        if self._key:
            headers["Authorization"] = f"Bearer {self._key}"
        url = f"{self.settings.base_url}/embeddings"
        try:
            r = self.http.post(url, headers=headers, data=json.dumps({"model": self.model, "input": texts}), timeout=self.settings.timeout_seconds)
        except Exception as e:
            raise EmbedderUnavailable(f"Could not reach {self.settings.base_url}: {redact(str(e)[:200], self._key)}. Is the server running?") from e
        if r.status_code == 404 and "11434" in url:
            raise EmbedderUnavailable(f"Ollama does not have the model {self.model}: download it first (see Help).")
        if r.status_code != 200:
            raise EmbedderError(f"{self.server} failed ({r.status_code}): {redact((r.text or '')[:300], self._key)}")
        try:
            data = r.json()["data"]
            data = sorted(data, key=lambda d: d.get("index", 0))
            vecs = [list(map(float, d["embedding"])) for d in data]
        except (KeyError, TypeError, ValueError) as e:
            raise EmbedderError(f"Unexpected answer from {self.server}: {redact((r.text or '')[:200], self._key)}") from e
        if len(vecs) != len(texts):
            raise EmbedderError(f"Unexpected answer from {self.server}: {len(vecs)} results for {len(texts)} papers.")
        return vecs


def _prefix_for(model: str) -> str:
    m = model.lower()
    if "qwen3-embedding" in m:
        from .settings import QWEN_PREFIX

        return QWEN_PREFIX
    if "nomic-embed" in m:
        return "search_query: "
    if "bge" in m and "v1.5" in m:
        from .settings import BGE_PREFIX

        return BGE_PREFIX
    return ""


def document_prefix_for(model: str) -> str:
    """Some models want a prefix on documents too (nomic)."""
    return "search_document: " if "nomic-embed" in model.lower() else ""
