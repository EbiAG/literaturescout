"""
The day's pool: every paper a Fetch feeds run fetched, with what happened to it
(contracts/pool.md). One JSON file per fetch under `<app_state>/pool/`, the
newest also as `latest.json`, pruned after `pool_days`. The fetch writes every
paper as `fetched`; the digest that later ranks or screens them writes its
results back into the same file (`apply_fates`).

The digest is the shortlist; this is the whole day, so the app can show
what a feed delivered, what the prefilter cut and what the model dropped,
and so module 1 (feeds only) has something to show without any model.
"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from ..embeddings.profile import Ranking
from .scoring import ScoreRun

FATES = ("fetched", "kept", "cut", "audit", "keep", "maybe", "drop", "unscored")
PAPER_KEYS = ("title", "journal", "feed", "doi", "pii", "link", "abstract", "abstract_status")


def build_pool(
    day: date | str,
    started: datetime | str,
    mode: str,
    pool: list[dict],
    *,
    model: str = "",
    embed_label: str = "",
    digest: str | None = None,
    ranking: Ranking | None = None,
    run: ScoreRun | None = None,
    cut: set[int] | None = None,  # pool indices cut without a ranking (the cap when the prefilter failed)
) -> dict:
    """`pool` in fetch order. `ranking` (pool indices) when a prefilter ran;
    `run` when the model scored. Fates:

    - mode fetch: every paper `fetched`
    - mode embeddings: `kept` (in the digest) or `cut`
    - mode model: `cut` (never shown to the model), `audit` (cut but scored
      for the audit; `score` says how the model saw it), else the model's
      bucket `keep` / `maybe` / `drop`, or `unscored` when its answer could
      not be read."""
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    started_s = started.isoformat(timespec="seconds") if isinstance(started, datetime) else str(started)
    kept = set(ranking.kept) if ranking else None
    audit = set(ranking.audit) if ranking else set()
    scored = {}
    unscored = set()
    if run is not None:
        scored = {_key(s.paper): s for s in run.scored}
        unscored = {_key(p) for p in run.unscored}

    papers = []
    for i, p in enumerate(pool):
        rec = {k: p.get(k) for k in PAPER_KEYS}
        if ranking is not None:
            fit = ranking.fits[i].as_record(ranking.themes)
            rec["embed_score"], rec["best_theme"] = fit["embed_score"], fit["best_theme"]
        k = _key(p)
        if mode == "fetch":
            rec["fate"] = "fetched"
        elif mode == "embeddings":
            rec["fate"] = "kept" if kept is not None and i in kept else "cut"
        else:
            s = scored.get(k)
            if s is not None:
                rec.update(score=s.score, tags=list(s.tags), relevance=s.relevance)
                rec["fate"] = "audit" if i in audit else s.bucket
            elif k in unscored:
                rec["fate"] = "audit" if i in audit else "unscored"
            elif (kept is not None and i not in kept) or (cut and i in cut):
                rec["fate"] = "cut"
            else:
                rec["fate"] = "unscored"
        papers.append(rec)

    return {
        "schema": 1,
        "date": day_s,
        "started": started_s,
        "mode": mode,
        "model": model or None,
        "embed_model": embed_label or None,
        "digest": digest,
        "counts": _counts(papers),
        "papers": papers,
    }


def _counts(papers: list[dict]) -> dict:
    counts = {"fetched": len(papers)}
    for f in FATES[1:]:
        n = sum(1 for r in papers if r.get("fate") == f)
        if n:
            counts[f] = n
    return counts


# what a digest adds to a fetched paper's record
RESULT_KEYS = ("fate", "embed_score", "best_theme", "score", "tags", "relevance")


def apply_fates(dir_: Path, sources: list[str | None], data: dict) -> list[Path]:
    """Write a digest's results back into the pool files its papers came from.

    `data` is `build_pool(...)` over the digest's papers, `sources[i]` the pool
    file name paper i was fetched into (None: an entry without one, nothing
    to update). Records are matched by DOI, else title; each file gets the
    digest's mode, models and digest name and fresh counts, and is rewritten
    in place (temp file + replace), `latest.json` too when it holds the same
    file. Files gone (pruned) or unreadable are skipped. Returns the files
    written."""
    dir_ = Path(dir_)
    groups: dict[str, dict[str, dict]] = {}
    for src, rec in zip(sources, data["papers"], strict=False):
        if src and Path(src).name == src and src.endswith(".json") and src != "latest.json":
            groups.setdefault(src, {})[_key(rec)] = rec
    written = []
    latest = dir_ / "latest.json"
    for name, recs in groups.items():
        path = dir_ / name
        try:
            before = path.read_bytes()
            pool = json.loads(before.decode("utf-8-sig"))
        except (OSError, ValueError):
            continue
        if not isinstance(pool, dict) or not isinstance(pool.get("papers"), list):
            continue
        for p in pool["papers"]:
            r = recs.get(_key(p))
            if r is None:
                continue
            for k in RESULT_KEYS:
                p.pop(k, None)
            p.update({k: r[k] for k in RESULT_KEYS if k in r})
        pool.update(mode=data["mode"], model=data.get("model"), embed_model=data.get("embed_model"), digest=data.get("digest"))
        pool["counts"] = _counts(pool["papers"])
        text = json.dumps(pool, ensure_ascii=False, indent=1)
        try:
            same = latest.is_file() and latest.read_bytes() == before
        except OSError:
            same = False
        _replace(path, text)
        if same:
            _replace(latest, text)
        written.append(path)
    return written


def _replace(path: Path, text: str) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def pool_path_for(dir_: Path, day: date | str) -> Path:
    """Never overwrite: a second run the same day gets _2, _3, ..."""
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    path = Path(dir_) / f"{day_s}.json"
    n = 2
    while path.exists():
        path = Path(dir_) / f"{day_s}_{n}.json"
        n += 1
    return path


def write_pool(dir_: Path, data: dict) -> Path:
    dir_ = Path(dir_)
    dir_.mkdir(parents=True, exist_ok=True)
    path = pool_path_for(dir_, data["date"])
    text = json.dumps(data, ensure_ascii=False, indent=1)
    for p in (path, dir_ / "latest.json"):
        _replace(p, text)
    return path


def prune_pool(dir_: Path, days: int, now: datetime | None = None) -> int:
    """Remove pool files older than `days`; `latest.json` stays. Returns the count removed."""
    dir_ = Path(dir_)
    if not dir_.is_dir() or days <= 0:
        return 0
    cutoff = ((now or datetime.now()) - timedelta(days=days)).strftime("%Y-%m-%d")
    n = 0
    for p in dir_.glob("????-??-??*.json"):
        if p.name[:10] < cutoff:
            p.unlink(missing_ok=True)
            n += 1
    return n


def load_pool(path: Path) -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _key(p: dict) -> str:
    return (p.get("doi") or "").lower() or " ".join((p.get("title") or "").lower().split())
