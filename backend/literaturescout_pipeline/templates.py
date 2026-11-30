"""
Editable prompt texts. Each of the two prompts has an
instruction layer, a template with named placeholders the app fills in, and
a format layer, the system line and the JSON schema the digest writer and
the note renderer parse. The user may replace the instruction layer
with a text of their own, in Settings or as a file; the placeholders must
stay, because that is where the screening criteria, the papers and the paper go.
"""

from __future__ import annotations

from pathlib import Path
from string import Formatter

# Older placeholder names, still accepted: {rubric} is {criteria} since 2026-11-29
ALIASES = {"rubric": "criteria"}


def placeholders(text: str) -> list[str]:
    """The named fields of a template, sorted, old names read as the new ones. Raises ValueError on a lone brace."""
    return sorted({ALIASES.get(name, name) for _, name, _, _ in Formatter().parse(text) if name})


def check(text: str, default: str) -> str | None:
    """None when `text` can stand in for `default`; otherwise one phrase saying why."""
    if not text.strip():
        return "the text is empty"
    wanted = set(placeholders(default))
    try:
        got = set(placeholders(text))
    except ValueError:
        return "a single { or } in the text: write {{ or }} to include braces"
    missing = sorted(wanted - got)
    if missing:
        return "missing " + ", ".join("{" + m + "}" for m in missing)
    extra = sorted(got - wanted)
    if extra:
        return "unknown " + ", ".join("{" + x + "}" for x in extra) + ": only " + ", ".join("{" + w + "}" for w in sorted(wanted)) + " are filled in"
    return None


def resolve(custom: str, file: str, base: Path | None, default: str) -> tuple[str, str]:
    """(text, source): the text saved in the app, else the file named in the config,
    else the default. `source` is "custom", "file" or "default"."""
    if custom.strip():
        return custom, "custom"
    if file:
        p = Path(file)
        if not p.is_absolute() and base is not None:
            p = base / p
        try:
            return p.read_text(encoding="utf-8"), "file"
        except OSError:
            pass
    return default, "default"
