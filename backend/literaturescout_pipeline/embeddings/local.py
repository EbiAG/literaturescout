"""
Local embeddings with sentence-transformers (optional extra
`[local-embeddings]`: torch and sentence-transformers). Models are
downloaded into `models_dir` (`<app_state>/models`), never into the user's
profile, by setting HF_HOME before the libraries import.

Device: `auto` takes the GPU when it is present and has the free memory the
curated list says the model needs, else the CPU; a CUDA failure mid-run
(out of memory, a cuBLAS error) retries the batch on the CPU once, with the
same model.
"""

from __future__ import annotations

import gc
import os
from pathlib import Path
from typing import Any

from .base import EmbedderUnavailable, Vector
from .settings import EmbeddingSettings, curated


def prepare_env(models_dir: Path | None) -> None:
    """Point Hugging Face at the app folder. Must run before torch/transformers import."""
    if models_dir is not None:
        os.environ["HF_HOME"] = str(models_dir)
        os.environ.setdefault("HF_HUB_CACHE", str(Path(models_dir) / "hub"))
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def available() -> bool:
    try:
        import sentence_transformers  # noqa: F401

        return True
    except ImportError:
        return False


class LocalEmbedder:
    def __init__(self, settings: EmbeddingSettings, offline: bool = True, loader: Any = None):
        """`loader(model_id, device)` replaces SentenceTransformer in tests."""
        self.settings = settings
        self.model = settings.model
        self.info = curated(settings.model)
        self.query_prefix = self.info.query_prefix if self.info else ""
        self._loader = loader
        self._offline = offline
        self._st = None
        self.device = "cpu"
        self.label = f"{self.model} (local, not loaded)"

    # ------------------------------------------------------------- loading --
    def _load(self):
        if self._st is not None:
            return self._st
        prepare_env(self.settings.models_dir)
        if self._offline:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")  # never download during a run
        self.device = self._pick_device()
        if self._loader is not None:
            self._st = self._loader(self.model, self.device)
        else:
            try:
                from sentence_transformers import SentenceTransformer
            except ImportError as e:
                raise EmbedderUnavailable("The local-embeddings add-on is not installed.") from e
            try:
                kw = {"torch_dtype": "float16"} if self.device == "cuda" else {}
                self._st = SentenceTransformer(self.model, device=self.device, model_kwargs=kw)
            except Exception as e:
                msg = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
                raise EmbedderUnavailable(f"Could not load {self.model}: {msg}. Is it downloaded?") from e
            if self.info:
                self._st.max_seq_length = self.info.max_seq_length
        self.label = f"{self.model} on {self.device}"
        return self._st

    def _pick_device(self) -> str:
        want = self.settings.device
        if want in ("cpu", "cuda"):
            return want
        try:
            import torch

            if not torch.cuda.is_available():
                return "cpu"
            free, _total = torch.cuda.mem_get_info()
            need = (self.info.vram_gb if self.info else 2.0) * 1024**3
            return "cuda" if free >= need else "cpu"
        except Exception:  # noqa: BLE001
            return "cpu"

    # --------------------------------------------------------------- embed --
    def embed(self, texts: list[str], kind: str = "document") -> list[Vector]:
        if not texts:
            return []
        st = self._load()
        if kind == "query" and self.query_prefix:
            texts = [self.query_prefix + t for t in texts]
        try:
            out = st.encode(texts, normalize_embeddings=True, batch_size=self.settings.batch_size, convert_to_numpy=True)
        except Exception as e:
            if self.device != "cuda" or not _is_gpu_failure(e):
                raise
            # the GPU is full or unhappy: finish on the CPU
            self._st = None
            gc.collect()
            self.settings.device = "cpu"
            st = self._load()
            out = st.encode(texts, normalize_embeddings=True, batch_size=self.settings.batch_size, convert_to_numpy=True)
        return [list(map(float, row)) for row in out]


def _is_gpu_failure(err: Exception) -> bool:
    msg = str(err).lower()
    return "out of memory" in msg or "cuda" in msg or "cublas" in msg
