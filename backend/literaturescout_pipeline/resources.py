"""
What the machine offers a run, and where a model landed.

The app never manages the GPU. It reads and reports, so that the morning
after a slow night the run report says why: the GPU's free memory when the
run started (the NVIDIA tool, when it is installed), and for an Ollama
server where it placed the embedding model (GPU, CPU or split between the
two), which Ollama reports about its loaded models. Everything here is best
effort: no tool, no server or an unexpected answer gives None, never an
error, and the run proceeds unchanged.
"""

from __future__ import annotations

import json
import subprocess
import urllib.request
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

OLLAMA_PORT = 11434


# ------------------------------------------------------------------- GPU --
def gpu_memory(run: Callable | None = None) -> list[dict] | None:
    """Per GPU `{"name", "free_gb", "total_gb"}` from `nvidia-smi`; None when
    the tool is not there, fails, or prints nothing usable."""
    run = run or subprocess.run
    try:
        r = run(
            ["nvidia-smi", "--query-gpu=name,memory.free,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:  # noqa: BLE001 - no tool, no GPU, a hung driver: all the same here
        return None
    if getattr(r, "returncode", 1) != 0:
        return None
    out = []
    for line in (r.stdout or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        try:
            out.append({"name": parts[0], "free_gb": round(float(parts[1]) / 1024, 1), "total_gb": round(float(parts[2]) / 1024, 1)})
        except ValueError:
            continue
    return out or None


def gpu_line(gpus: list[dict] | None) -> str | None:
    """'GPU: NVIDIA GeForce RTX 4090, 22.2 of 24.6 GB free' (the first GPU; '+1 more' for others)."""
    if not gpus:
        return None
    g = gpus[0]
    more = f" (+{len(gpus) - 1} more)" if len(gpus) > 1 else ""
    return f"GPU: {g['name']}, {g['free_gb']} of {g['total_gb']} GB free{more}"


# ---------------------------------------------------------------- Ollama --
def ollama_root(base_url: str) -> str | None:
    """The Ollama server behind an OpenAI-compatible base URL (`http://host:11434/v1`), else None."""
    try:
        u = urlparse(base_url or "")
        if u.scheme not in ("http", "https") or not u.hostname or u.port != OLLAMA_PORT:
            return None
        return f"{u.scheme}://{u.netloc}"
    except ValueError:
        return None


def _get_json(url: str, timeout: float = 5.0) -> Any:
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def ollama_placement(base_url: str, model: str, get: Callable[[str], Any] | None = None) -> dict | None:
    """Where Ollama holds `model` right now, from its `/api/ps`:
    `{"model", "where": "gpu" | "cpu" | "split", "size_gb", "vram_gb"}`.
    None when the server is not Ollama, is unreachable, or has not got the model loaded."""
    root = ollama_root(base_url)
    if not root:
        return None
    try:
        data = (get or _get_json)(f"{root}/api/ps")
    except Exception:  # noqa: BLE001 - best effort
        return None
    for m in (data or {}).get("models") or []:
        name = m.get("name") or m.get("model") or ""
        if not _same_model(name, model):
            continue
        size, vram = int(m.get("size") or 0), int(m.get("size_vram") or 0)
        where = "gpu" if size and vram >= size * 0.95 else "cpu" if vram <= 0 else "split"
        return {"model": name, "where": where, "size_gb": round(size / 1e9, 1), "vram_gb": round(vram / 1e9, 1)}
    return None


def _same_model(loaded: str, wanted: str) -> bool:
    loaded, wanted = loaded.lower(), wanted.lower()
    if loaded == wanted:
        return True
    # "qwen3-embedding:8b" asked as "qwen3-embedding" (Ollama's default tag), or the reverse
    return loaded.split(":")[0] == wanted.split(":")[0] and (":" not in wanted or ":" not in loaded)


def embedder_placement(settings, embedder, get: Callable[[str], Any] | None = None) -> dict | None:
    """Where the prefilter's model ran: the local embedder knows its device; an
    Ollama server is asked; any other server gives None."""
    mode = getattr(settings, "mode", "off")
    if mode == "local":
        device = getattr(embedder, "device", None)
        if not device:
            return None
        return {"model": getattr(embedder, "model", settings.model), "where": "gpu" if device == "cuda" else "cpu"}
    if mode == "endpoint":
        return ollama_placement(settings.base_url, settings.model, get)
    return None


def placement_line(p: dict | None, gpus: list[dict] | None = None) -> str | None:
    """One log line: 'Embedding model qwen3-embedding:8b on the GPU (4.7 GB)' or
    '... on the CPU: it did not fit in the GPU's free memory (1.2 GB)'."""
    if not p:
        return None
    free = f" ({gpus[0]['free_gb']} GB free)" if gpus else ""
    model = p.get("model", "?")
    if p.get("where") == "gpu":
        vram = f" ({p['vram_gb']} GB)" if p.get("vram_gb") else ""
        return f"Embedding model {model} on the GPU{vram}"
    if p.get("where") == "split":
        return f"Embedding model {model} split between the GPU ({p.get('vram_gb', '?')} GB) and the CPU: it did not fit in the GPU's free memory{free}"
    return f"Embedding model {model} on the CPU: it did not fit in the GPU's free memory{free}" if gpus else f"Embedding model {model} on the CPU"
