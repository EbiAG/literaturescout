"""
Assemble the daily digest markdown from scored papers (contracts/digest.md).

The layout is fixed by the contract, so the app, the e-mail renderer and
Obsidian all read the same file. It includes an italic line under the
heading naming the model and the counts, and unscored papers listed at the
end of the Maybe section with the tag #Unscored.
"""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from ..tag_style import topic_tag
from .scoring import Scored, ScoreRun

if TYPE_CHECKING:
    from ..embeddings.profile import Ranking

TITLE_ONLY_LINE = "- **⚠️ Title only**: no abstract retrieved — assessed from the title; verify manually before use."
NO_ABSTRACT = "_(no abstract available)_"
UNSCORED_NOTE = (
    "Not scored: the model's answer for this paper could not be read after a retry; "
    "judge it manually."
)


def render_digest(day: date | str, run: ScoreRun, model_label: str = "") -> str:
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    keep, maybe = run.bucket("keep"), run.bucket("maybe")
    out = [f"# Daily Literature Scout — {day_s}", ""]
    if model_label:
        c = run.counts
        out.append(
            f"_Scored by {model_label}: {c['candidates']} candidates, {c['keep']} kept, "
            f"{c['maybe']} maybe, {c['unscored']} unscored._"
        )
        out.append("")
    for s in keep:
        out.extend(_entry(s, "Relevance"))
    if maybe or run.unscored:
        if keep:
            out.append("---")
        out.extend(["## Maybe / Borderline", ""])
        for s in maybe:
            out.extend(_entry(s, "On the fence"))
        for p in run.unscored:
            out.extend(_unscored_entry(p))
    if not keep and not maybe and not run.unscored:
        out.append("_No paper reached the shortlist today._")
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def render_ranked_digest(day: date | str, pool: list[dict], ranking: Ranking, embed_label: str) -> str:
    """Scout mode `embeddings`: the kept papers, best fit first, the
    theme as the tag and the reason. One section only: a fit rank has no
    second class, so there is no Maybe."""
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    out = [f"# Daily Literature Scout — {day_s}", ""]
    out.append(
        f"_Ranked by {embed_label or 'embeddings'}, no language model: {len(pool)} candidates, "
        f"{len(ranking.kept)} kept by theme fit._"
    )
    out.append("")
    for i in ranking.kept:
        p = pool[i]
        fit = ranking.fits[i]
        theme = ranking.themes[fit.best_theme].name if ranking.themes else ""
        title_only = p.get("abstract_status") == "title-only" or not (p.get("abstract") or "").strip()
        tags = [f"#{theme_tag(theme)}"] if theme else ["#Unsorted"]
        if title_only:
            tags.append("#TitleOnly")
        out.extend(
            [
                f"### {_one_line(p.get('title') or 'Untitled')}",
                f"- **Journal**: {_one_line(p.get('journal') or 'Unknown')} | **DOI**: {p.get('doi') or 'N/A'}",
                f"- **Link**: {p.get('link') or 'N/A'}",
                f"- **Tags**: {' '.join(tags)}",
            ]
        )
        if title_only:
            out.append(TITLE_ONLY_LINE)
        why = f"Closest to theme “{theme}” (fit {fit.score:.2f})." if theme else f"Fit {fit.score:.2f}."
        out.append(f"- **Relevance**: {why}")
        out.append(f"- **Abstract**: {NO_ABSTRACT if title_only else _one_line(p.get('abstract') or '')}")
        out.append("")
    if not ranking.kept:
        out.append("_No paper reached the shortlist today._")
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def theme_tag(name: str) -> str:
    """A theme name as one digest tag, in the app's tag style ("Collective behaviour" -> "collective-behavior")."""
    return topic_tag(name) or "theme"


def digest_path_for(feeds_dir: Path, day: date | str) -> Path:
    """Never overwrite: a second run the same day gets _2, _3, ..."""
    day_s = day.isoformat() if isinstance(day, date) else str(day)
    path = Path(feeds_dir) / f"Daily_Digest_{day_s}.md"
    n = 2
    while path.exists():
        path = Path(feeds_dir) / f"Daily_Digest_{day_s}_{n}.md"
        n += 1
    return path


def write_digest(feeds_dir: Path, day: date | str, text: str) -> Path:
    path = digest_path_for(feeds_dir, day)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)
    return path


# ---------------------------------------------------------------- private --
def _entry(s: Scored, why_label: str) -> list[str]:
    p = s.paper
    tags = [f"#{t}" for t in s.tags] or ["#Unsorted"]
    if s.title_only:
        tags.append("#TitleOnly")
    lines = [
        f"### {_one_line(p.get('title') or 'Untitled')}",
        f"- **Journal**: {_one_line(p.get('journal') or 'Unknown')} | **DOI**: {p.get('doi') or 'N/A'}",
        f"- **Link**: {p.get('link') or 'N/A'}",
        f"- **Tags**: {' '.join(tags)}",
    ]
    if s.title_only:
        lines.append(TITLE_ONLY_LINE)
    lines.append(f"- **{why_label}**: {_one_line(s.relevance) or 'No reason given.'}")
    lines.append(f"- **Abstract**: {NO_ABSTRACT if s.title_only else _one_line(p.get('abstract') or '')}")
    lines.append("")
    return lines


def _unscored_entry(p: dict) -> list[str]:
    title_only = p.get("abstract_status") == "title-only" or not (p.get("abstract") or "").strip()
    tags = ["#Unscored"] + (["#TitleOnly"] if title_only else [])
    lines = [
        f"### {_one_line(p.get('title') or 'Untitled')}",
        f"- **Journal**: {_one_line(p.get('journal') or 'Unknown')} | **DOI**: {p.get('doi') or 'N/A'}",
        f"- **Link**: {p.get('link') or 'N/A'}",
        f"- **Tags**: {' '.join(tags)}",
    ]
    if title_only:
        lines.append(TITLE_ONLY_LINE)
    lines.append(f"- **On the fence**: {UNSCORED_NOTE}")
    lines.append(f"- **Abstract**: {NO_ABSTRACT if title_only else _one_line(p.get('abstract') or '')}")
    lines.append("")
    return lines


def _one_line(s: str) -> str:
    return " ".join(str(s).split())
