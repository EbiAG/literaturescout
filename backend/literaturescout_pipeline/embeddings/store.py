"""
A day's pool vectors and fits on disk, under `<app_state>/embeddings/`, so
the Settings preview and the charts re-rank without re-embedding.
Two files per day: `<date>.json` (papers, themes, fits,
model, dimension) and `<date>.vec` (float32 little-endian, pool order).
Written atomically; the newest is also `latest.json` / `latest.vec`.
"""

from __future__ import annotations

import array
import json
import os
from datetime import date
from pathlib import Path

from .base import Vector
from .profile import PaperFit, Ranking
from .settings import Theme

PAPER_KEYS = ("title", "journal", "doi", "link", "abstract_status")


def save(dir_: Path, day: date | str, papers: list[dict], vecs: list[Vector], ranking: Ranking, model_label: str, extra: dict | None = None, latest: bool = True) -> Path:
    """`extra` goes into the meta as it is (the app records where the pool came
    from); `latest=False` leaves `latest.*` alone (a day embedded after newer ones)."""
    dir_ = Path(dir_)
    dir_.mkdir(parents=True, exist_ok=True)
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    dim = len(vecs[0]) if vecs else 0
    meta = {
        "schema": 1,
        "date": day_s,
        "model": model_label,
        "dim": dim,
        "themes": [{"name": t.name, "text": t.text, "weight": t.weight} for t in ranking.themes],
        "top_n": ranking.top_n,
        "cutoff": ranking.cutoff,
        "kept": ranking.kept,
        "cut": ranking.cut,
        "audit": ranking.audit,
        "protected": ranking.protected,
        "papers": [{k: p.get(k) for k in PAPER_KEYS} for p in papers],
        "fits": [{"sims": [round(s, 5) for s in f.sims], "best_theme": f.best_theme, "score": round(f.score, 5), "title_only": f.title_only} for f in ranking.fits],
        **(extra or {}),
    }
    flat = array.array("f")
    for v in vecs:
        flat.extend(v)
    if os.sys.byteorder != "little":  # pragma: no cover
        flat.byteswap()
    for stem in ((day_s, "latest") if latest else (day_s,)):
        _atomic_bytes(dir_ / f"{stem}.vec", flat.tobytes())
        _atomic_text(dir_ / f"{stem}.json", json.dumps(meta, ensure_ascii=False))
    return dir_ / f"{day_s}.json"


def load(dir_: Path, day: date | str = "latest") -> tuple[dict, list[Vector]] | None:
    """(meta, vectors) or None when there is nothing saved."""
    dir_ = Path(dir_)
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    jp, vp = dir_ / f"{day_s}.json", dir_ / f"{day_s}.vec"
    if not jp.is_file() or not vp.is_file():
        return None
    meta = json.loads(jp.read_text(encoding="utf-8"))
    flat = array.array("f")
    flat.frombytes(vp.read_bytes())
    if os.sys.byteorder != "little":  # pragma: no cover
        flat.byteswap()
    dim = meta.get("dim") or 0
    vecs = [flat[i : i + dim].tolist() for i in range(0, len(flat), dim)] if dim else []
    return meta, vecs


def load_meta(dir_: Path, day: date | str = "latest") -> dict | None:
    """The day's meta alone (papers, themes, fits), without reading the vectors."""
    dir_ = Path(dir_)
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    jp, vp = dir_ / f"{day_s}.json", dir_ / f"{day_s}.vec"
    if not jp.is_file() or not vp.is_file():
        return None
    return json.loads(jp.read_text(encoding="utf-8"))


def fits_from_meta(meta: dict) -> list[PaperFit]:
    return [PaperFit(index=i, sims=f["sims"], best_theme=f["best_theme"], score=f["score"], title_only=f.get("title_only", False)) for i, f in enumerate(meta.get("fits", []))]


def themes_from_meta(meta: dict) -> list[Theme]:
    return [Theme(**t) for t in meta.get("themes", [])]


def days(dir_: Path) -> list[str]:
    dir_ = Path(dir_)
    if not dir_.is_dir():
        return []
    return sorted(p.stem for p in dir_.glob("????-??-??.json"))


def prune(dir_: Path, keep_days: int = 90) -> int:
    """Delete day files older than `keep_days` (latest.* stay). Returns the count."""
    from datetime import datetime, timedelta

    cutoff = (datetime.now() - timedelta(days=keep_days)).date().isoformat()
    n = 0
    for d in days(dir_):
        if d < cutoff:
            for ext in ("json", "vec"):
                try:
                    (Path(dir_) / f"{d}.{ext}").unlink()
                    n += 1
                except OSError:
                    pass
    return n


def _atomic_bytes(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _atomic_text(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)
