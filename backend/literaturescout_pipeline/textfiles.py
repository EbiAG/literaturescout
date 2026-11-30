"""
Note files on disk.

- read/write with the original line endings kept (OneDrive and Obsidian may
  have written CRLF), through a temp file and a retried `os.replace`
- frontmatter split
- metadata helpers shared by the note writers: YAML quoting, title cleaning,
  aliases, DOI normalisation and short-DOI expansion
- wikilink rewriting for renames
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable, Iterable
from pathlib import Path

FM_RE = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.DOTALL)
WIKILINK_RE = re.compile(r"\[\[([^\]|#]+?)(\.md)?((?:[#|][^\]]*)?)\]\]")


# ----------------------------- metadata --------------------------------
def yaml_quote(s: str | None) -> str:
    return json.dumps(s or "", ensure_ascii=False)  # a JSON string is valid YAML


def clean_title(s: str | None) -> str:
    s = re.sub(r"<[^>]+>", "", s or "")  # Zotero stores <i>species</i>
    return re.sub(r"\s+", " ", s).strip()


def make_alias(citekey: str, title: str | None) -> str:
    return f"{citekey} {clean_title(title)}".strip()


def norm_doi(s: str | None) -> str:
    s = (s or "").strip()
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", s, flags=re.IGNORECASE)


_doi_cache: dict[str, str] = {}


def expand_doi(doi: str | None, fetch_json: Callable[[str], dict] | None = None) -> str:
    """Short DOI (10/abcd) -> full DOI via the doi.org handle API; anything
    else is returned normalised and lowercased. `fetch_json(url)` is
    injectable for tests; the default uses requests."""
    doi = norm_doi(doi)
    if not doi.startswith("10/"):
        return doi.lower()
    if doi not in _doi_cache:
        full = ""
        try:
            data = (fetch_json or _requests_json)(f"https://doi.org/api/handles/{doi}")
            vals = data.get("values", [])
            full = next((v["data"]["value"] for v in vals if v.get("type") == "HS_ALIAS"), "")
        except Exception as e:  # noqa: BLE001 - network: fall back to the short form
            print(f"    [doi] could not expand {doi}: {e}")
        _doi_cache[doi] = full.lower() or doi
    return _doi_cache[doi]


def _requests_json(url: str) -> dict:
    import requests

    r = requests.get(url, timeout=20)
    return r.json()


# ------------------------------- files ---------------------------------
def read(path: Path | str) -> tuple[str, bool]:
    """(text with LF endings, had_crlf)."""
    raw = Path(path).read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), "\r\n" in raw


def replace(tmp: Path | str, path: Path | str, tries: int = 20) -> None:
    """os.replace, retried: on Windows it fails while OneDrive or Obsidian has
    the target open, which happens for a moment after every change."""
    for i in range(tries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.5)


def write(path: Path | str, text: str, crlf: bool = False) -> None:
    path = Path(path)
    if crlf:
        text = text.replace("\n", "\r\n")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    replace(tmp, path)


def split_fm(text: str) -> tuple[str | None, str]:
    m = FM_RE.match(text)
    return (m.group(1), m.group(2)) if m else (None, text)


def md_files(root: Path, skip_parts: Iterable[str] = (".git", ".obsidian", ".venv", "_tools")) -> Iterable[Path]:
    skip = set(skip_parts)
    for p in Path(root).rglob("*.md"):
        if not any(part in skip for part in p.parts):
            yield p


def rewrite_links(text: str, rename: dict[str, str]) -> tuple[str, list[tuple[str, str]]]:
    """Rewrite [[old]] / [[old.md]] / [[old|alias]] / [[old#heading]] for every
    stem in `rename` (old stem -> new stem). Returns (new_text, [(old, new), ...])."""
    changes: list[tuple[str, str]] = []

    def sub(m: re.Match) -> str:
        prefix, _, base = m.group(1).rpartition("/")
        if base not in rename:
            return m.group(0)
        target = f"{prefix}/{rename[base]}" if prefix else rename[base]
        new = f"[[{target}{m.group(3)}]]"
        changes.append((m.group(0), new))
        return new

    return WIKILINK_RE.sub(sub, text), changes


def rewrite_links_in_tree(root: Path, rename: dict[str, str], apply: bool = False) -> dict[str, list[tuple[str, str]]]:
    """{relative path: [(old, new), ...]} for every note under root; writes only if apply."""
    out: dict[str, list[tuple[str, str]]] = {}
    for p in md_files(root):
        text, crlf = read(p)
        new, changes = rewrite_links(text, rename)
        if changes:
            out[str(p.relative_to(root))] = changes
            if apply:
                write(p, new, crlf)
    return out
