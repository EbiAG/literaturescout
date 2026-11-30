"""
Feed list parser and editor (contracts/feed-list.md).

The file is kept as a list of lines so that rendering it back is
byte-for-byte identical except for the one line an operation changes.
Line endings (LF or CRLF) and the presence of a trailing newline are
preserved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

HEADER_RE = re.compile(r"^#\s*-{3,}\s*(.*?)\s*-{3,}\s*$")
URL_RE = re.compile(r"^https?://", re.IGNORECASE)
IMPLICIT_SECTION = "Feeds"

Kind = Literal["header", "feed", "paused", "comment", "blank"]


@dataclass
class Line:
    kind: Kind
    raw: str  # without the line ending
    url: str | None = None  # feed / paused
    name: str | None = None  # header


@dataclass
class FeedListDoc:
    lines: list[Line] = field(default_factory=list)
    newline: str = "\n"
    trailing_newline: bool = True

    # ---- parse / render --------------------------------------------------
    @classmethod
    def parse(cls, text: str) -> FeedListDoc:
        newline = "\r\n" if "\r\n" in text else "\n"
        trailing = text.endswith(("\n", "\r\n")) if text else True
        body = text.removesuffix(newline)
        raw_lines = body.split(newline) if body != "" else []
        return cls(lines=[classify(r) for r in raw_lines], newline=newline, trailing_newline=trailing)

    def render(self) -> str:
        out = self.newline.join(line.raw for line in self.lines)
        if self.lines and self.trailing_newline:
            out += self.newline
        return out

    # ---- queries ---------------------------------------------------------
    def sections(self) -> list[tuple[str, int | None]]:
        """(name, header line index) in file order; the implicit section has
        index None and is listed only when it holds a feed."""
        out: list[tuple[str, int | None]] = []
        implicit_has_feed = False
        for i, line in enumerate(self.lines):
            if line.kind == "header":
                break
            if line.kind in ("feed", "paused"):
                implicit_has_feed = True
        if implicit_has_feed:
            out.append((IMPLICIT_SECTION, None))
        out += [(line.name or "", i) for i, line in enumerate(self.lines) if line.kind == "header"]
        return out

    def section_of(self, index: int) -> str:
        name = IMPLICIT_SECTION
        for line in self.lines[: index + 1]:
            if line.kind == "header":
                name = line.name or ""
        return name

    def feeds(self) -> list[tuple[int, str, str, bool]]:
        """(line index, url, section, paused) for every feed line, in file order."""
        out = []
        section = IMPLICIT_SECTION
        for i, line in enumerate(self.lines):
            if line.kind == "header":
                section = line.name or ""
            elif line.kind in ("feed", "paused"):
                out.append((i, line.url or "", section, line.kind == "paused"))
        return out

    def find(self, url: str) -> int:
        for i, line in enumerate(self.lines):
            if line.kind in ("feed", "paused") and line.url == url:
                return i
        raise KeyError(url)

    def has(self, url: str) -> bool:
        return any(line.url == url for line in self.lines if line.kind in ("feed", "paused"))

    # ---- edits (each changes exactly one line, plus structure for add) ---
    def pause(self, url: str) -> None:
        i = self.find(url)
        if self.lines[i].kind == "feed":
            self.lines[i] = Line("paused", f"# {url}", url=url)

    def resume(self, url: str) -> None:
        i = self.find(url)
        if self.lines[i].kind == "paused":
            self.lines[i] = Line("feed", url, url=url)

    def remove(self, url: str) -> None:
        i = self.find(url)
        del self.lines[i]

    def add(self, url: str, section: str, paused: bool = False) -> None:
        """Append a feed at the end of `section` (created at the end of the file
        when it does not exist)."""
        if not URL_RE.match(url):
            raise ValueError("not a URL")
        if self.has(url):
            raise ValueError("already in the list")
        new = Line("paused", f"# {url}", url=url) if paused else Line("feed", url, url=url)
        end = self._section_end(section)
        if end is None:
            if self.lines and self.lines[-1].kind != "blank":
                self.lines.append(Line("blank", ""))
            self.lines.append(Line("header", f"# --- {section} ---", name=section))
            self.lines.append(new)
            return
        self.lines.insert(end, new)

    def move(self, url: str, section: str) -> None:
        i = self.find(url)
        line = self.lines[i]
        del self.lines[i]
        end = self._section_end(section)
        if end is None:
            if self.lines and self.lines[-1].kind != "blank":
                self.lines.append(Line("blank", ""))
            self.lines.append(Line("header", f"# --- {section} ---", name=section))
            self.lines.append(line)
        else:
            self.lines.insert(end, line)

    def rename_section(self, old: str, new: str) -> int:
        """Rename every header with name `old`. Returns the number changed."""
        n = 0
        for i, line in enumerate(self.lines):
            if line.kind == "header" and line.name == old:
                self.lines[i] = Line("header", f"# --- {new} ---", name=new)
                n += 1
        return n

    def _section_end(self, section: str) -> int | None:
        """Index just after the last non-blank line of the *last* block with
        this name; None when no such section exists."""
        start: int | None = None
        if section == IMPLICIT_SECTION and self.sections() and self.sections()[0][1] is None:
            start = 0
        for i, line in enumerate(self.lines):
            if line.kind == "header" and line.name == section:
                start = i + 1
        if start is None:
            return None
        end = start
        for j in range(start, len(self.lines)):
            if self.lines[j].kind == "header":
                break
            if self.lines[j].kind != "blank":
                end = j + 1
        return end


def classify(raw: str) -> Line:
    s = raw.strip()
    if not s:
        return Line("blank", raw)
    if URL_RE.match(s):
        return Line("feed", raw, url=s)
    if s.startswith("#"):
        m = HEADER_RE.match(s)
        if m:
            return Line("header", raw, name=m.group(1))
        rest = s[1:].strip()
        if URL_RE.match(rest):
            return Line("paused", raw, url=rest)
        return Line("comment", raw)
    return Line("comment", raw)
