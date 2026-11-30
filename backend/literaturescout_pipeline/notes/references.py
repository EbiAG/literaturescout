"""
A note's important citations, matched against the reader's library.

The model copies each citation off the paper's reference list (authors as cited,
title, year, DOI) and guesses a citekey from it. The guess alone is often
wrong: the library may have several works with that base (purcell.etal_2014a
and b), or the work under a different key. So each citation is looked up in
the library, by DOI, then by title:

- found: the note links the paper's real citekey, `[[purcell.etal_2014b]]`;
- not found: the note names it in plain text, `Purcell et al. (2014), Title`,
  the title linked to its DOI when it has one, so nothing points at the wrong
  paper;
- no library to look in (a run outside the app), or an answer without a
  title (written before 2026-11-22): the guessed citekey, as before.
"""

from __future__ import annotations

import difflib
import re
from collections.abc import Iterable
from dataclasses import dataclass

TITLE_MATCH = 0.92  # similarity of two folded titles counted as the same work (punctuation, subtitles cut short)


def fold(title: str) -> str:
    """Lowercase letters and digits only, for comparing titles."""
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def norm_doi(doi: str | None) -> str:
    d = (doi or "").strip().lower()
    for p in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        d = d.removeprefix(p)
    d = d.strip().rstrip(".")
    return d if d.startswith("10.") else ""


@dataclass(frozen=True)
class LibraryPaper:
    citekey: str
    title: str
    doi: str = ""
    year: str = ""


class References:
    def __init__(self, papers: Iterable[LibraryPaper]):
        self.by_doi: dict[str, LibraryPaper] = {}
        self.by_title: dict[str, LibraryPaper] = {}
        self.by_year: dict[str, list[tuple[str, LibraryPaper]]] = {}
        for p in papers:
            if not p.citekey:
                continue
            if d := norm_doi(p.doi):
                self.by_doi.setdefault(d, p)
            if t := fold(p.title):
                self.by_title.setdefault(t, p)
                self.by_year.setdefault(p.year, []).append((t, p))

    def __len__(self) -> int:
        return len(self.by_title)

    def find(self, title: str, doi: str = "", year: int | str | None = None) -> LibraryPaper | None:
        if (d := norm_doi(doi)) and d in self.by_doi:
            return self.by_doi[d]
        t = fold(title)
        if len(t) < 12:  # too short to tell works apart
            return None
        if t in self.by_title:
            return self.by_title[t]
        # near matches, among the works of that year (all when the year is unknown)
        pool = self.by_year.get(str(year), []) if year else [x for xs in self.by_year.values() for x in xs]
        best, score = None, 0.0
        for ft, p in pool:
            if abs(len(ft) - len(t)) > 0.3 * max(len(ft), len(t)):
                continue
            r = difflib.SequenceMatcher(None, t, ft, autojunk=False).ratio()
            if r > score:
                best, score = p, r
        return best if score >= TITLE_MATCH else None


def resolve(citation: dict, refs: References | None) -> dict:
    """How the note writes one citation: {"citekey": ...} (a link) or {"plain": ...}."""
    guess = str(citation.get("citekey") or "")
    title = " ".join(str(citation.get("title") or "").split())
    if refs is None or not title:
        return {"citekey": guess}
    year = citation.get("year") or ""
    hit = refs.find(title, str(citation.get("doi") or ""), year if year else None)
    if hit:
        return {"citekey": hit.citekey}
    name = " ".join(str(citation.get("authors") or "").split())  # as cited in the text: Seeley; Beshers and Fewell; Oxley et al.
    when = f" ({year})" if year else ""
    doi = norm_doi(str(citation.get("doi") or ""))
    shown = f"[{title}](https://doi.org/{doi})" if doi else title
    return {"plain": f"{name}{when}, {shown}" if name else f"{shown}{when}"}
