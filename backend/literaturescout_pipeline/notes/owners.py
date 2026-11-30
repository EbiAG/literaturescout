"""
Which paper each note belongs to.

A note belongs to a Zotero item by the item key in its frontmatter
(`zotero://select/library/items/<KEY>`), else by its DOI. The file name is
the citekey the note was written under, and a citekey can change (a merge,
a fix of the authors or the year), so "does this paper have a note" never
looks at the file name, and a new note never takes a file name that another
paper's note has.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ..layout import has_summary
from ..textfiles import read, split_fm

KEY_RE = re.compile(r"items/([A-Z0-9]+)")
DOI_RE = re.compile(r"^doi:\s*\"?([^\"\n]*)\"?\s*$", re.MULTILINE)


def replaced_keys(item: dict) -> list[str]:
    """Item keys this item replaced when Zotero merged duplicates into it
    (`relations["dc:replaces"]`: one URI or a list, ending in /items/<KEY>)."""
    rel = ((item.get("data") or {}).get("relations") or {}).get("dc:replaces") or []
    uris = [rel] if isinstance(rel, str) else list(rel)
    return [m.group(1) for u in uris if (m := KEY_RE.search(str(u)))]


def norm_doi(raw: str | None) -> str | None:
    d = (raw or "").strip().strip("<>").lower()
    d = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", d).removeprefix("doi:").strip().rstrip("/.")
    return d if d.startswith("10.") else None


@dataclass
class Owner:
    key: str | None
    doi: str | None
    reading: bool  # an older `<citekey>_reading.md` (Combine notes merges it): never written to
    summary: bool = True  # the model's summary is in it (a note made from the reader's highlights alone has none yet)


@dataclass
class NoteOwners:
    """Note file stem -> its paper. Built once per run; `add` keeps it current."""

    reading_suffix: str = "_reading"
    by_stem: dict[str, Owner] = field(default_factory=dict)

    @classmethod
    def scan(cls, notes_dir: Path, reading_suffix: str = "_reading") -> NoteOwners:
        out = cls(reading_suffix)
        for path in Path(notes_dir).glob("*.md") if Path(notes_dir).is_dir() else []:
            try:
                fm, _ = split_fm(read(path)[0])
            except (OSError, UnicodeDecodeError):
                continue
            m, d = KEY_RE.search(fm or ""), DOI_RE.search(fm or "")
            out.add(path.stem, m.group(1) if m else None, d.group(1) if d else None, has_summary(fm))
        return out

    def add(self, stem: str, key: str | None, doi: str | None, summary: bool = True) -> None:
        reading = stem.endswith(self.reading_suffix)
        self.by_stem[stem] = Owner(key, norm_doi(doi), reading, summary and not reading)

    def summary_of(self, key: str | None, doi: str | None, also: list[str] | tuple = ()) -> str | None:
        """The stem of this paper's summary note (by item key, or a key it
        replaced in a merge (`also`), else DOI), or None. A note without the
        summary does not count: the paper still gets one."""
        return self._find(key, doi, also, lambda o: o.summary)

    def note_of(self, key: str | None, doi: str | None, also: list[str] | tuple = ()) -> str | None:
        """The stem of this paper's note, with or without the summary (the
        older `_reading` file aside), or None: the file the summary goes in."""
        return self.summary_of(key, doi, also) or self._find(key, doi, also, lambda o: not o.reading)

    def _find(self, key: str | None, doi: str | None, also, ok) -> str | None:
        doi = norm_doi(doi)
        keys = {k for k in (key, *also) if k}
        by_doi = None
        for stem, o in self.by_stem.items():
            if not ok(o):
                continue
            if o.key and o.key in keys:
                return stem
            if doi and o.doi == doi and by_doi is None:
                by_doi = stem
        return by_doi

    def free_stem(self, stem: str, key: str | None, doi: str | None, exists=None) -> str:
        """`stem`, or the next free name when a note of another paper has it:
        `smith_2019` -> `smith_2019b`, `smith_2019a` -> `smith_2019b`."""
        exists = exists or (lambda s: s in self.by_stem)

        def mine(s: str) -> bool:
            o = self.by_stem.get(s)
            return o is not None and ((key and o.key == key) or (norm_doi(doi) and o.doi == norm_doi(doi)))

        if not exists(stem) or mine(stem):
            return stem
        m = re.search(r"(\d{4})([a-y])$", stem)
        base, start = (stem[:-1], ord(m.group(2)) + 1) if m else (stem, ord("b"))
        for c in range(start, ord("z") + 1):
            cand = f"{base}{chr(c)}"
            if not exists(cand) or mine(cand):
                return cand
        return f"{stem}_{key or 'x'}"
