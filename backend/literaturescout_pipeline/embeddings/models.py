"""
Download manager for local models: what is installed
under `models_dir`, how big a curated model is, download with progress,
remove. Uses `huggingface_hub` (small, pure Python) lazily; no account is
needed for the curated models.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .base import EmbedderUnavailable
from .settings import CURATED, ModelInfo, curated

Progress = Callable[[str], None]


@dataclass
class Installed:
    repo_id: str
    path: Path
    size_mb: int
    curated: ModelInfo | None


def hub_cache(models_dir: Path) -> Path:
    return Path(models_dir) / "hub"


def installed(models_dir: Path | None) -> list[Installed]:
    """Models present in the app's Hugging Face cache (folder `models--org--name`)."""
    if models_dir is None:
        return []
    cache = hub_cache(models_dir)
    if not cache.is_dir():
        return []
    out = []
    for d in sorted(cache.glob("models--*")):
        repo_id = d.name[len("models--") :].replace("--", "/", 1)
        if not (d / "snapshots").is_dir() or not any((d / "snapshots").iterdir()):
            continue  # a download that never finished
        out.append(Installed(repo_id=repo_id, path=d, size_mb=_dir_mb(d), curated=curated(repo_id)))
    return out


def is_installed(models_dir: Path | None, repo_id: str) -> bool:
    return any(m.repo_id.lower() == repo_id.lower() for m in installed(models_dir))


def remote_size_mb(repo_id: str) -> int | None:
    """Download size from the Hub, or None offline / unknown."""
    try:
        from huggingface_hub import HfApi

        info = HfApi().model_info(repo_id, files_metadata=True)
        total = sum((s.size or 0) for s in info.siblings or [] if not _skip(s.rfilename))
        return int(total / 1024**2) if total else None
    except Exception:  # noqa: BLE001
        c = curated(repo_id)
        return c.size_mb if c else None


def download(models_dir: Path, repo_id: str, progress: Progress = lambda s: None) -> Path:
    """Fetch the model into the app folder. Blocks; call from a thread in the app."""
    try:
        from huggingface_hub import snapshot_download
    except ImportError as e:
        raise EmbedderUnavailable("The local-embeddings add-on is not installed.") from e
    cache = hub_cache(models_dir)
    cache.mkdir(parents=True, exist_ok=True)
    progress(f"downloading {repo_id} into {cache}")
    # safetensors only: skip duplicate pytorch_model.bin / onnx / tf weights
    path = snapshot_download(repo_id, cache_dir=str(cache), ignore_patterns=["*.bin", "*.h5", "*.msgpack", "onnx/*", "*.onnx", "openvino/*"])
    progress(f"done: {repo_id} ({_dir_mb(Path(path).parent.parent)} MB)")
    return Path(path)


def remove(models_dir: Path, repo_id: str) -> bool:
    d = hub_cache(models_dir) / f"models--{repo_id.replace('/', '--')}"
    if not d.is_dir():
        return False
    shutil.rmtree(d, ignore_errors=True)
    return True


def catalogue(models_dir: Path | None) -> list[dict]:
    """The curated list with an `installed` flag, for the Settings page."""
    have = {m.repo_id.lower() for m in installed(models_dir)}
    return [
        {"repo_id": m.repo_id, "size_mb": m.size_mb, "dim": m.dim, "vram_gb": m.vram_gb, "note": m.note, "installed": m.repo_id.lower() in have}
        for m in CURATED
    ]


def _dir_mb(d: Path) -> int:
    total = 0
    for p in d.rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                total += p.stat().st_size
        except OSError:
            pass
    return int(total / 1024**2)


def _skip(name: str) -> bool:
    return name.endswith((".bin", ".h5", ".msgpack", ".onnx")) or name.startswith(("onnx/", "openvino/"))
