"""
Model highlights in Zotero.

Passages the model picks while writing a note are located in the PDF text
with PyMuPDF and become coloured highlight annotations on the paper's PDF in
Zotero: colour of the category, a one-line comment starting with 🤖, the tag
'claude'. Quotes that cannot be found are reported, never guessed.

Comment convention: the 🤖 line is the model's; any other line is the
reader's. Highlights whose comment is still only the 🤖 line count as
untouched and may be deleted by a re-run; anything commented on is kept.

Reads (locate_all, has_annotations, claude_annotations) need no Zotero
permission beyond the API key. Writes (create, remove_untouched) are the
pipeline's only Zotero writes besides tags; the app calls them only behind
the `write_highlights` permission (see `zotero.writes`).
"""

from __future__ import annotations

import difflib
import json
import re
import unicodedata

from .categories import BOT, CATEGORIES, highlight_tag
from .zotero_items import api_base, api_headers
from .zotero.local import web_of

MIN_QUOTE_CHARS = 15  # shorter quotes match too loosely
HYPHENS = ("-", "­", "‐")  # hyphen, soft hyphen, Unicode hyphen


class HighlightError(Exception):
    """Highlights could not be written; the note itself is unaffected."""


# ------------------------------ passages --------------------------------
def clean_passages(raw) -> list[dict]:
    """Keep well-formed passages from the model's JSON list."""
    out = []
    for p in raw if isinstance(raw, list) else []:
        if not isinstance(p, dict):
            continue
        quote = " ".join(str(p.get("quote", "")).split())
        comment = " ".join(str(p.get("comment", "")).split()).lstrip(BOT).strip()
        cat = str(p.get("category", "")).strip().lower()
        try:
            page = int(p.get("page", 0))
        except (TypeError, ValueError):
            page = 0
        if quote:
            out.append({"quote": quote, "page": page, "comment": comment, "category": cat if cat in CATEGORIES else "important"})
    return out


# ---------------------------- PDF matching ------------------------------
def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", s))
    return "".join(c for c in s.lower() if c.isalnum())


def _stream(words):
    """Normalised character stream of a page + char -> word index map."""
    chars, owner = [], []
    for wi, w in enumerate(words):
        for c in _norm(w[4]):
            chars.append(c)
            owner.append(wi)
    return "".join(chars), owner


def locate_words(words, quote: str):
    """Word indices covering the quote, and 'exact' / 'anchored' / 'fuzzy';
    or (None, why). `words` is PyMuPDF's page.get_text("words")."""
    stream, owner = _stream(words)
    q = _norm(quote)
    if len(q) < MIN_QUOTE_CHARS:
        return None, "quote too short"
    i = stream.find(q)
    if i >= 0:
        return list(range(owner[i], owner[i + len(q) - 1] + 1)), "exact"
    # Start and end found, within a sensible distance: tolerates a garbled middle.
    a, b = q[:25], q[-25:]
    i = stream.find(a)
    while i >= 0:
        j = stream.find(b, i + len(a), i + int(len(q) * 1.5) + 25)
        if j >= 0:
            return list(range(owner[i], owner[j + len(b) - 1] + 1)), "anchored"
        i = stream.find(a, i + 1)
    # Garbled anywhere (e.g. broken ligatures): place the quote by any clean
    # 20-character piece, then align it; >= 85% must match.
    for k in range(0, max(len(q) - 20, 0) + 1, 10):
        i = stream.find(q[k : k + 20])
        if i < 0:
            continue
        lo = max(0, i - k - 20)
        win = stream[lo : i - k + len(q) + 20]
        blocks = [m for m in difflib.SequenceMatcher(None, q, win, autojunk=False).get_matching_blocks() if m.size >= 4]
        if blocks and sum(m.size for m in blocks) >= 0.85 * len(q):
            s, e = lo + blocks[0].b, lo + blocks[-1].b + blocks[-1].size - 1
            return list(range(owner[s], owner[e] + 1)), "fuzzy"
    return None, "not found"


def _rects(page, words, idxs):
    """One rectangle per text line, in PDF coordinates (origin bottom-left)."""
    import pymupdf

    lines = {}
    for wi in idxs:
        x0, y0, x1, y1, _t, block, line, _n = words[wi]
        r = pymupdf.Rect(x0, y0, x1, y1)
        key = (block, line)
        lines[key] = lines[key] | r if key in lines else r
    inv = ~page.transformation_matrix
    out = []
    for key in sorted(lines, key=lambda k: (lines[k].y0, lines[k].x0)):
        r = (lines[key] * inv).normalize()
        out.append([round(r.x0, 3), round(r.y0, 3), round(r.x1, 3), round(r.y1, 3)])
    return out


def pdf_text(words, idxs) -> str:
    """The highlighted words, with words hyphenated across lines rejoined."""
    parts = []
    for n, wi in enumerate(idxs):
        w = words[wi][4]
        nxt = words[idxs[n + 1]] if n + 1 < len(idxs) else None
        if nxt and w.endswith(HYPHENS) and (nxt[5], nxt[6]) != (words[wi][5], words[wi][6]):
            parts.append(w[:-1])  # line-end hyphen: join with the next word
        else:
            parts.append(w + " ")
    return "".join(parts).strip()


def locate_all(pdf_path: str, passages: list[dict]) -> list[dict]:
    """Find each passage in the PDF. Returns one dict per passage with
    'found' and, when found, the annotation fields."""
    import pymupdf

    # ligatures expanded, no dehyphenation; and the font's own character codes where
    # the font carries no unicode map: old scanned papers came out as U+FFFD throughout
    # and no quote could match, while those codes are the right letters
    word_flags = pymupdf.TEXT_MEDIABOX_CLIP | pymupdf.TEXT_USE_CID_FOR_UNKNOWN_UNICODE
    results, seen = [], set()
    with pymupdf.open(pdf_path) as doc:
        cache: dict[int, list] = {}

        def words_of(pi: int):
            if pi not in cache:
                cache[pi] = doc[pi].get_text("words", flags=word_flags)
            return cache[pi]

        for p in passages:
            want = p["page"] - 1
            order = [i for i in (want, want - 1, want + 1) if 0 <= i < len(doc)]
            order += [i for i in range(len(doc)) if i not in order]
            res = {**p, "found": False, "why": "not found"}
            for pi in order:
                words = words_of(pi)
                idxs, how = locate_words(words, p["quote"])
                if not idxs:
                    if how == "quote too short":
                        res["why"] = how
                        break
                    continue
                if (pi, idxs[0]) in seen:
                    res["why"] = "duplicate of another passage"
                    break
                seen.add((pi, idxs[0]))
                page = doc[pi]
                rects = _rects(page, words, idxs)
                offset = sum(len(w[4]) + 1 for w in words[: idxs[0]])
                top = max(int(page.rect.height - rects[0][3]), 0)
                res.update(
                    {
                        "found": True,
                        "how": how,
                        "page_index": pi,
                        "page_label": page.get_label() or str(pi + 1),
                        # Garbled PDF text: keep the model's clean quote instead.
                        "text": pdf_text(words, idxs) if how == "exact" else re.sub(r"(\w)- (\w)", r"\1\2", p["quote"]),
                        "rects": rects,
                        "sort_index": f"{pi:05d}|{offset:06d}|{top:05d}",
                    }
                )
                break
            results.append(res)
    return results


# ------------------------------ Zotero ----------------------------------
def is_untouched(comment: str | None) -> bool:
    """True when the comment holds nothing but the model's 🤖 line(s)."""
    lines = [ln.strip() for ln in (comment or "").splitlines() if ln.strip()]
    return all(ln.startswith(BOT) for ln in lines)


def claude_annotations(zot, attachment_key: str) -> list[dict]:
    return [
        a["data"]
        for a in zot.everything(zot.children(attachment_key))
        if a["data"].get("itemType") == "annotation" and any(t.get("tag") == highlight_tag() for t in a["data"].get("tags", []))
    ]


MARKUP = {"Highlight", "Underline", "StrikeOut", "Squiggly", "Text", "FreeText", "Ink", "Square", "Circle", "Line", "Polygon", "PolyLine", "Caret"}


def has_annotations(zot, attachment_key: str, pdf_path: str | None) -> str:
    """Where the PDF already carries annotations other than the model's:
    'zotero' (yours, in Zotero), 'pdf' (embedded in the file) or ''."""
    try:
        for a in zot.everything(zot.children(attachment_key)):
            d = a["data"]
            if d.get("itemType") == "annotation" and not any(t.get("tag") == highlight_tag() for t in d.get("tags", [])):
                return "zotero"
    except Exception:  # noqa: BLE001 - when in doubt, leave the PDF alone
        return "zotero (could not check)"
    if pdf_path:
        try:
            import pymupdf

            with pymupdf.open(pdf_path) as doc:
                if any(a.type[1] in MARKUP for page in doc for a in page.annots()):
                    return "pdf"
        except Exception:  # noqa: BLE001, S110 - unreadable PDF: treat as unannotated
            pass
    return ""


def remove_untouched(zot, attachment_key: str, http=None) -> tuple[int, int]:
    """WRITE. Delete the model's highlights nobody has commented on. Returns (deleted, kept)."""
    import requests

    http = http or requests
    anns = claude_annotations(web_of(zot), attachment_key)  # zotero.org's: the desktop app lists no annotations as children
    doomed = [a["key"] for a in anns if is_untouched(a.get("annotationComment"))]
    for i in range(0, len(doomed), 50):
        version = str(web_of(zot).last_modified_version())  # zotero.org's: the delete is checked against it
        r = http.delete(
            f"{api_base(zot)}/items",
            headers=api_headers(zot, {"If-Unmodified-Since-Version": version}),
            params={"itemKey": ",".join(doomed[i : i + 50])},
            timeout=60,
        )
        if r.status_code not in (204, 200):
            raise HighlightError(f"Zotero refused the delete ({r.status_code}): {r.text[:150]}")
    return len(doomed), len(anns) - len(doomed)


def annotation_payload(attachment_key: str, r: dict) -> dict:
    """The Zotero annotation object for one located passage."""
    return {
        "itemType": "annotation",
        "parentItem": attachment_key,
        "annotationType": "highlight",
        "annotationText": r["text"],
        "annotationComment": f"{BOT} {r['comment']}".strip(),
        "annotationColor": CATEGORIES[r["category"]][0],
        "annotationPageLabel": r["page_label"],
        "annotationSortIndex": r["sort_index"],
        "annotationPosition": json.dumps({"pageIndex": r["page_index"], "rects": r["rects"]}),
        "tags": [{"tag": highlight_tag()}],
    }


def create(zot, attachment_key: str, located: list[dict], http=None) -> list[dict]:
    """WRITE. Create highlights for the located passages; adds 'key' to each result."""
    import requests

    http = http or requests
    todo = [r for r in located if r["found"]]
    for i in range(0, len(todo), 50):
        batch = todo[i : i + 50]
        payload = [annotation_payload(attachment_key, r) for r in batch]
        resp = http.post(f"{api_base(zot)}/items", headers=api_headers(zot), json=payload, timeout=60)
        if resp.status_code != 200:
            raise HighlightError(f"Zotero refused the highlights ({resp.status_code}): {resp.text[:150]}")
        res = resp.json()
        for idx, key in res.get("success", {}).items():
            batch[int(idx)]["key"] = key
        for idx, err in res.get("failed", {}).items():
            batch[int(idx)].update(found=False, why=f"Zotero: {err.get('message', err)}"[:120])
    return located


def summary(results: list[dict]) -> str:
    made = sum(1 for r in results if r.get("key"))
    return f"{made}/{len(results)} highlights written to Zotero"
