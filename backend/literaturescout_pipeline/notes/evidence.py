"""
The source of each finding and claim in a note.

The note's JSON gives each result a `source` (text / table / figure / none),
a `quote` and a `page`, and each inference claim a `quote` and a `page`.
`locate` finds the quotes in the PDF with the highlight matcher (in a
separate call from the highlight passages, so a claim may quote a
highlighted sentence) and stores where each one is under `_where`.

In the note, each item ends with a short marker: the page as a link to the
PDF in Zotero, or why there is none. The quotes themselves go in a folded
"Sources" box under the section, so the note reads as before and the
sentences are there to check. The box is titled "Sources", or "Sources
(5 of 6 found)" when some quotes were not found. Nothing is dropped: an item
whose quote is not found stays, with its warning.
"""

from __future__ import annotations

import re

from .. import highlights as hl

WARN = "⚠"


def items(note: dict) -> list[dict]:
    """The note's items that carry a source: the results, then the inference claims."""
    res = [r for r in (note.get("results") or [])[:6] if isinstance(r, dict)]
    inf = note.get("inferences") if isinstance(note.get("inferences"), dict) else {}
    claims = [c for c in (inf.get("claims") or []) if isinstance(c, dict)]
    return res + claims


def _quote(it: dict) -> str:
    q = it.get("quote")
    return " ".join(q.split()) if isinstance(q, str) else ""


def _page(it: dict) -> int:
    try:
        return max(int(it.get("page") or 1), 1)
    except (TypeError, ValueError):
        return 1


def _has_source(it: dict) -> bool:
    """False for an item from before sources (no source fields at all)."""
    return any(k in it for k in ("quote", "source", "_where"))


def _found(it: dict) -> bool:
    return bool((it.get("_where") or {}).get("found"))


ELLIPSIS = re.compile(r"\s*(?:\[\s*(?:\.\.\.|…)\s*\]|\.\.\.|…)\s*")


def _parts(quote: str) -> list[str]:
    """A quote cut short with '...' (some models do, though told not to): the
    pieces on either side, each long enough to look for. One piece otherwise."""
    pieces = [p.strip() for p in ELLIPSIS.split(quote) if p.strip()]
    if len(pieces) < 2:
        return [quote]
    return [p for p in pieces if len(hl._norm(p)) >= hl.MIN_QUOTE_CHARS] or [quote]


def _joined(found: list[dict]) -> dict:
    """The pieces of one quote as one place: found when every piece is, in order,
    on one page or the next; the text is the pieces joined by ' … '."""
    first = found[0]
    if len(found) == 1:
        return first
    ok = all(r["found"] for r in found)
    if ok:
        keys = [r["sort_index"] for r in found]
        ok = keys == sorted(keys) and found[-1]["page_index"] - first["page_index"] <= 1
    if not ok:
        return {**first, "found": False, "why": "not found"}
    return {**first, "text": " … ".join(r["text"] for r in found), "rects": [x for r in found for x in r["rects"]]}


def locate(pdf_path: str, note: dict) -> tuple[int, int]:
    """Find each item's quote in the PDF and set `_where` on the item.
    Returns (found, checked): the quotes found, and the items that gave one."""
    asked = [it for it in items(note) if _quote(it)]
    if not asked:
        return 0, 0
    pieces = [_parts(_quote(it)) for it in asked]
    # each distinct piece looked up once: a claim often quotes the sentence a result
    # quotes, and the matcher would take the second for a duplicate highlight
    unique: dict[str, dict] = {}
    for it, ps in zip(asked, pieces):
        for p in ps:
            unique.setdefault(hl._norm(p), {"quote": p, "page": _page(it), "category": "result", "comment": ""})
    where = dict(zip(unique, hl.locate_all(pdf_path, list(unique.values()))))
    for it, ps in zip(asked, pieces):
        it["_where"] = _joined([where[hl._norm(p)] for p in ps])
    return sum(1 for it in asked if it["_where"]["found"]), len(asked)


def page_link(it: dict, att_key: str | None) -> str:
    """'[(p. 5)](zotero://…?page=5)', or '(p. 5)' without an attachment."""
    where = it["_where"]
    page = f"(p. {where.get('page_label') or where['page_index'] + 1})"
    return f"[{page}](zotero://open-pdf/library/items/{att_key}?page={where['page_index'] + 1})" if att_key else page


def marker(it: dict, att_key: str | None, claim: bool = False) -> str:
    """What ends a finding or claim line: its page, or why it has none.
    '' for an item from before sources."""
    if not _has_source(it):
        return ""
    if _found(it):
        return page_link(it, att_key)
    if _quote(it):
        return f"{WARN} not found in the PDF"
    src = it.get("source")
    if src in ("table", "figure"):
        return f"(from a {src})"
    return f"{WARN} not stated by the authors" if claim else f"{WARN} not stated directly in the paper"


def box(its: list[dict], label, att_key: str | None) -> list[str]:
    """The folded Sources box under a section: one line per found quote.
    `label(item)` names the item. [] when no quote was found."""
    given = [it for it in its if _quote(it)]
    found = [it for it in given if _found(it)]
    if not found:
        return []
    title = "Sources" if len(found) == len(given) else f"Sources ({len(found)} of {len(given)} found)"
    lines = [f"> [!quote]- {title}"]
    for it in found:
        text = " ".join(str(it["_where"].get("text") or _quote(it)).replace("­", "").split())  # soft hyphens from the PDF's line breaks
        lines.append(f"> - **{label(it)}** {page_link(it, att_key)}: “{text}”")
    return lines
