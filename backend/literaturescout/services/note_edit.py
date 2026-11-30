"""
The three edits the app makes to a note (contracts/paper-note.md
"Writing"): the Key takeaways bullets, the frontmatter `topics:` list
(mirrored into `tags:`) and the reader's own `## My notes` section at the
end of the note. Everything else in the file is left byte for byte.

Safety: the caller passes the modification time it loaded the note with; a
newer file on disk means someone else (Obsidian, the pipeline) changed it
and the write is refused (409). Line endings are preserved.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from literaturescout_pipeline.layout import fm_blocks, yaml_tag
from literaturescout_pipeline.textfiles import split_fm

TYPE_TAGS_RE = re.compile(r"^(literature-note|reading-note|[a-z0-9]+-summary)$")


class EditConflict(Exception):
    """The file changed since it was loaded."""


class EditRefused(Exception):
    """Editing is off, or the note has no place to put the edit."""


def read_note(path: Path) -> tuple[str, str, float]:
    """(text with LF, newline used on disk, mtime)."""
    raw = path.read_bytes().decode("utf-8", errors="replace")
    nl = "\r\n" if "\r\n" in raw else "\n"
    return raw.replace("\r\n", "\n"), nl, path.stat().st_mtime


def write_note(path: Path, text: str, nl: str, expected_mtime: float | None) -> float:
    """Atomic replace; refuses when the file's mtime moved past `expected_mtime`,
    and while the notes folder is being moved."""
    from .notes_folder import MOVING

    if MOVING.is_set():
        raise EditConflict("The notes folder is being moved. Try again once the app has restarted.")
    if expected_mtime is not None and abs(path.stat().st_mtime - expected_mtime) > 1e-6:
        raise EditConflict("The note changed on disk since you opened it.")
    data = text.replace("\n", nl).encode("utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return path.stat().st_mtime


# ------------------------------------------------------------ takeaways --
def set_takeaways(text: str, bullets: list[str]) -> str:
    """Replace the bullets under `## Key takeaways` (up to the next `##`)."""
    m = re.search(r"^## Key takeaways[^\n]*\n", text, re.MULTILINE)
    if not m:
        raise EditRefused("The note has no Key takeaways section.")
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.MULTILINE)
    end = m.end() + (nxt.start() if nxt else len(rest))
    clean = [" ".join(b.strip().lstrip("-*").split()) for b in bullets]
    clean = [b for b in clean if b]
    body = "\n" + "\n".join(f"- {b}" for b in clean or [""]) + "\n\n"
    return text[: m.end()] + body + text[end:]


MY_NOTES_RE = re.compile(r"^## My notes[^\n]*\n", re.MULTILINE)


# ------------------------------------------------------------- my notes --
def my_notes_of(text: str) -> str | None:
    """The reader's own section (markdown, no heading), or None when the note has none."""
    m = MY_NOTES_RE.search(text)
    if not m:
        return None
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.MULTILINE)
    return rest[: nxt.start() if nxt else len(rest)].strip("\n")


def set_my_notes(text: str, body: str) -> str:
    """Replace the `## My notes` section (up to the next `##`), or append one at
    the end of the note. Never written by a note writer, never refreshed."""
    body = body.replace("\r\n", "\n").strip("\n")
    m = MY_NOTES_RE.search(text)
    if not m:
        return text.rstrip("\n") + "\n\n## My notes\n\n" + body + "\n"
    rest = text[m.end() :]
    nxt = re.search(r"^## ", rest, re.MULTILINE)
    end = m.end() + (nxt.start() if nxt else len(rest))
    return text[: m.end()] + "\n" + body + "\n" + ("\n" if nxt else "") + text[end:]


def takeaways_of(text: str) -> list[str]:
    m = re.search(r"^## Key takeaways[^\n]*\n(.*?)(?=^## |\Z)", text, re.MULTILINE | re.DOTALL)
    if not m:
        return []
    return [re.sub(r"^[-*]\s+", "", ln).strip() for ln in m.group(1).splitlines() if re.match(r"^[-*]\s+\S", ln)]


# --------------------------------------------------------------- topics --
def norm_topic(t: str) -> str:
    t = str(t).strip().lstrip("#").lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def set_topics(text: str, topics: list[str]) -> str:
    """Rewrite `topics:` and the topic part of `tags:` in the frontmatter.
    Type tags and the reader's other tags (Zotero tags, stars) stay."""
    fm_raw, body = split_fm(text)
    if fm_raw is None:
        raise EditRefused("The note has no properties block at the top.")
    topics = list(dict.fromkeys(t for t in (norm_topic(x) for x in topics) if t))
    order, blocks = fm_blocks(fm_raw)
    old_topics = _yaml_list(blocks.get("topics", []))
    old_tags = _yaml_list(blocks.get("tags", []))
    type_tags = [t for t in old_tags if TYPE_TAGS_RE.match(t)]
    other = [t for t in old_tags if t not in type_tags and t not in old_topics]
    new_tags = type_tags + [t for t in topics if t not in type_tags] + [t for t in other if t not in topics]
    blocks["tags"] = ["tags:"] + [f"  - {yaml_tag(t)}" for t in new_tags]
    if topics:
        blocks["topics"] = ["topics:"] + [f"  - {yaml_tag(t)}" for t in topics]
        if "topics" not in order:
            order.insert(order.index("tags") + 1 if "tags" in order else len(order), "topics")
    else:
        blocks.pop("topics", None)
        order = [k for k in order if k != "topics"]
    if "tags" not in order:
        order.append("tags")
    fm = "\n".join(ln for k in order for ln in blocks[k])
    return f"---\n{fm}\n---\n{body}"


def _yaml_list(lines: list[str]) -> list[str]:
    out = []
    for ln in lines[1:]:
        m = re.match(r"^\s*-\s*(.+?)\s*$", ln)
        if m:
            out.append(m.group(1).strip().strip('"').strip("'"))
    if len(lines) == 1:
        m = re.match(r"^\w+:\s*\[(.*)\]\s*$", lines[0])
        if m:
            out = [x.strip().strip('"').strip("'") for x in m.group(1).split(",") if x.strip()]
    return out
