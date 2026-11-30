"""
Paper text for a model that cannot open files: PyMuPDF text per page, with page markers so the model can report
the page of each passage it wants highlighted, trimmed to a token budget.

Trimming order when the paper does not fit: the reference list goes first
(found by its heading), then the text is cut from the end, and the note's
frontmatter records that the model saw a truncated paper.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CHARS_PER_TOKEN = 4
REFS_RE = re.compile(r"^\s*(references|literature cited|bibliography|works cited)\s*$", re.IGNORECASE | re.MULTILINE)


@dataclass
class PaperText:
    pages: list[str]  # text per page, in order (the full extraction)
    text: str  # what goes to the model, with "[page N]" markers
    page_count: int
    chars_total: int
    truncated: bool = False
    references_dropped: bool = False
    notes: list[str] = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return len(self.text) // CHARS_PER_TOKEN


def extract(pdf_path: str, max_tokens: int = 24000) -> PaperText:
    import pymupdf

    pages: list[str] = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            pages.append(_clean(page.get_text("text")))
    total = sum(len(p) for p in pages)
    marked = [f"[page {i + 1}]\n{p}" for i, p in enumerate(pages) if p.strip()]
    text = "\n\n".join(marked)
    out = PaperText(pages=pages, text=text, page_count=len(pages), chars_total=total)
    budget = max_tokens * CHARS_PER_TOKEN
    if len(text) <= budget:
        return out
    # 1. drop the reference list (keep the heading so the model knows it was there)
    m = REFS_RE.search(text)
    if m and m.start() > len(text) * 0.4:
        text = text[: m.end()] + "\n[reference list omitted to fit the model's context]"
        out.references_dropped = True
        out.notes.append("reference list omitted")
    # 2. cut from the end
    if len(text) > budget:
        cut = text[:budget]
        cut = cut[: cut.rfind("\n")] if "\n" in cut[-2000:] else cut
        text = cut + "\n[text truncated to fit the model's context]"
        out.truncated = True
        out.notes.append(f"text truncated at about {max_tokens} tokens")
    out.text = text
    return out


def _clean(s: str) -> str:
    s = s.replace("­", "")  # soft hyphens
    s = re.sub(r"-\n(?=[a-z])", "", s)  # words broken across lines
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()
