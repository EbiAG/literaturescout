"""
The digest sidecar: `Daily_Digest_<date>.json` next to the markdown
(contracts/digest.md "Sidecar"), written by the in-app scout with what the
markdown cannot carry: the model's score, the embed score and per-theme fits,
which papers the prefilter cut, and the miss audit.

In `embeddings` mode there is no model run: the sidecar lists the
kept papers with their fits, `score` null, and `ranked_only` true.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

from ..embeddings.profile import Ranking
from .digest_write import theme_tag
from .scoring import ScoreRun


def build_sidecar(
    day: date | str,
    run: ScoreRun | None,
    model_label: str,
    pool: list[dict] | None = None,
    ranking: Ranking | None = None,
    embed_label: str = "",
    audit_scored: dict[int, int] | None = None,
) -> dict:
    """`pool` is the full day's pool in the ranking's order; `audit_scored`
    maps a pool index from `ranking.audit` to the LLM score it got. With
    `run` None the digest was ranked by embeddings only (`pool` and
    `ranking` required)."""
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    fits = {}
    if ranking is not None and pool is not None:
        for f in ranking.fits:
            fits[_key(pool[f.index])] = f.as_record(ranking.themes)
    papers = []
    if run is not None:
        for s in sorted(run.scored, key=lambda s: -s.score):
            rec = {
                "title": s.paper.get("title"),
                "doi": s.paper.get("doi"),
                "bucket": s.bucket,
                "score": s.score,
                "tags": s.tags,
                "title_only": s.title_only,
            }
            rec.update(fits.get(_key(s.paper), {}))
            papers.append(rec)
        for p in run.unscored:
            rec = {"title": p.get("title"), "doi": p.get("doi"), "bucket": "unscored", "score": None, "tags": [], "title_only": p.get("abstract_status") == "title-only"}
            rec.update(fits.get(_key(p), {}))
            papers.append(rec)
        counts = run.counts
    else:
        if ranking is None or pool is None:
            raise ValueError("a ranked-only sidecar needs the pool and the ranking")
        for i in ranking.kept:
            p = pool[i]
            rec = {
                "title": p.get("title"),
                "doi": p.get("doi"),
                "bucket": "keep",
                "score": None,
                "tags": [theme_tag(ranking.themes[ranking.fits[i].best_theme].name)] if ranking.themes else [],
                "title_only": p.get("abstract_status") == "title-only",
            }
            rec.update(fits.get(_key(p), {}))
            papers.append(rec)
        counts = {"candidates": len(pool), "keep": len(ranking.kept), "maybe": 0, "drop": 0, "unscored": 0}
    out = {
        "schema": 1,
        "date": day_s,
        "model": model_label,
        "ranked_only": run is None,
        "counts": counts,
        "calls": run.calls if run else 0,
        "retries": run.retries if run else 0,
        "prompt_tokens": run.prompt_tokens if run else 0,
        "completion_tokens": run.completion_tokens if run else 0,
        "json_enforced": run.json_enforced if run else None,
        "errors": run.errors if run else [],
        "papers": papers,
    }
    if ranking is not None and pool is not None:
        audit_scored = audit_scored or {}
        audited = [
            {
                "title": pool[i].get("title"),
                "doi": pool[i].get("doi"),
                **ranking.fits[i].as_record(ranking.themes),
                "llm_score": audit_scored.get(i),
                "would_keep": (audit_scored.get(i) or 0) >= 7,
                "would_maybe": 5 <= (audit_scored.get(i) or 0) < 7,
            }
            for i in ranking.audit
        ]
        out["prefilter"] = {
            "model": embed_label,
            "pool": len(pool),
            "kept": len(ranking.kept),
            "cut": len(ranking.cut),
            "protected_title_only": len(ranking.protected),
            "top_n": ranking.top_n,
            "cutoff": ranking.cutoff,
            "themes": [t.name for t in ranking.themes],
            "audit": audited,
            "misses": sum(1 for a in audited if a["would_keep"]),
            "near_misses": [{"title": pool[i].get("title"), "doi": pool[i].get("doi"), **ranking.fits[i].as_record(ranking.themes)} for i in ranking.near_misses()],
        }
    return out


def write_sidecar(digest_path: Path, data: dict) -> Path:
    path = Path(digest_path).with_suffix(".json")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return path


def _key(p: dict) -> str:
    return (p.get("doi") or "").lower() or " ".join((p.get("title") or "").lower().split())
