"""
Daily digest parser (contracts/digest.md).

The same reading as `literaturescout_pipeline.digest_render.parse_digest`,
with a typed record instead of a dict. Tolerates CRLF, a missing `---` rule
before the Maybe heading, and two fields sharing one line (`A | B`).
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel

from literaturescout_pipeline.tag_style import topic_tag

DIGEST_FILE_RE = re.compile(r"^Daily_Digest_(\d{4}-\d{2}-\d{2})(?:_(\d+))?\.md$")
MAYBE_HEADING_RE = re.compile(r"^##\s+.*(maybe|borderline|rejected)", re.IGNORECASE)
FIELD_RE = re.compile(r"\*\*([^*]+?)\*\*:\s*(.*?)(?=\s*\|\s*\*\*[^*]+?\*\*:|$)")
TITLE_TAGS_RE = re.compile(r"(\s+#[\w-]+)+\s*$")
TAG_RE = re.compile(r"#([\w-]+)")
MARKS = {"Unsorted", "Unscored"}  # what a digest adds, not topics: kept as written
ABSTRACT_PREFIX_RE = re.compile(r"^abstract[\s:.]+", re.IGNORECASE)
NO_ABSTRACT_RE = re.compile(r"^_?\(?no abstract", re.IGNORECASE)
DOI_PREFIXES = (
    "https://doi.org/",
    "http://doi.org/",
    "https://dx.doi.org/",
    "http://dx.doi.org/",
    "doi:",
)

Bucket = Literal["keep", "maybe"]


class DigestPaper(BaseModel):
    title: str
    bucket: Bucket
    journal: str = ""
    doi: str | None = None
    link: str = ""
    tags: list[str] = []
    relevance: str = ""
    abstract: str | None = None
    title_only: bool = False
    score: float | None = None        # reserved for the sidecar
    embed_score: float | None = None  # reserved for the sidecar
    best_theme: str | None = None     # sidecar: the profile theme the paper fits best
    theme_fits: dict[str, float] | None = None  # sidecar: unweighted similarity per theme
    feed_name: str | None = None      # set by the API: the user's name for the feed the paper came from
    journal_is_feed: bool = False     # set by the API: `journal` is the feed's RSS title, not a journal


def norm_doi(raw: str | None) -> str | None:
    """Bare lowercase DOI ('10.xxx/...') or None if not a real DOI."""
    if not raw:
        return None
    d = raw.strip().strip("<>").lower()
    for prefix in DOI_PREFIXES:
        d = d.removeprefix(prefix)
    d = d.strip().rstrip("/.")
    return d if d.startswith("10.") else None


def norm_title(title: str) -> str:
    """Lowercase alphanumerics only, for matching papers without a DOI."""
    return re.sub(r"[^a-z0-9]+", "", title.lower())


def parse_entry(block: str, bucket: Bucket) -> DigestPaper:
    """One '### Title' block -> DigestPaper."""
    lines = block.strip().splitlines()
    title = lines[0].lstrip("#").strip()
    title = TITLE_TAGS_RE.sub("", title)
    if title.startswith("[") and title.endswith("]"):
        title = title[1:-1].strip()

    fields: dict[str, str] = {}
    title_only = False
    for line in lines[1:]:
        stripped = line.strip()
        if not stripped.startswith("-"):
            continue
        for key, val in FIELD_RE.findall(stripped):
            key_l = key.strip().lower()
            if "title only" in key_l:
                title_only = True
                continue
            fields[key_l] = val.strip()

    tags = TAG_RE.findall(fields.get("tags", ""))
    if any(t.lower() == "titleonly" for t in tags):
        title_only = True
    tags = [t if t in MARKS else topic_tag(t) for t in tags if t.lower() != "titleonly"]

    abstract: str | None = fields.get("abstract") or None
    if abstract:
        abstract = ABSTRACT_PREFIX_RE.sub("", abstract).strip() or None
    if abstract and NO_ABSTRACT_RE.match(abstract):
        abstract = None
    if title_only:
        abstract = None

    return DigestPaper(
        title=title,
        bucket=bucket,
        journal=fields.get("journal", ""),
        doi=norm_doi(fields.get("doi")),
        link=fields.get("link", ""),
        tags=tags,
        relevance=fields.get("relevance") or fields.get("on the fence") or "",
        abstract=abstract,
        title_only=title_only,
    )


def parse_digest(text: str) -> list[DigestPaper]:
    """Whole digest -> papers in file order, KEEP first then MAYBE."""
    keep_lines: list[str] = []
    maybe_lines: list[str] = []
    in_maybe = False
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not in_maybe and MAYBE_HEADING_RE.match(line):
            in_maybe = True
            continue
        (maybe_lines if in_maybe else keep_lines).append(line)

    def blocks(lines: list[str]) -> list[str]:
        out: list[list[str]] = []
        cur: list[str] | None = None
        for line in lines:
            if line.startswith("### "):
                if cur:
                    out.append(cur)
                cur = [line]
            elif cur is not None:
                cur.append(line)
        if cur:
            out.append(cur)
        return ["\n".join(b) for b in out]

    papers = [parse_entry(b, "keep") for b in blocks(keep_lines)]
    papers += [parse_entry(b, "maybe") for b in blocks(maybe_lines)]
    return papers


def digest_heading_date(text: str) -> str | None:
    """The date in the `# Daily Literature Scout — YYYY-MM-DD` line, if any."""
    first = text.lstrip("﻿").split("\n", 1)[0].strip()
    m = re.search(r"(\d{4}-\d{2}-\d{2})", first) if first.startswith("#") else None
    return m.group(1) if m else None
