"""
Highlight colour categories, shared by the Zotero import template, the note
layout and the app's reader (contracts/paper-note.md "Symbols and colours").
"""

from __future__ import annotations

DEFAULT_TAG = "model-highlight"  # Zotero tag on highlights the model wrote (an install from before 2026-11-22 keeps "claude")
_tag = DEFAULT_TAG


def highlight_tag() -> str:
    """The Zotero tag that marks the model's highlights (config `zotero.highlight_tag`)."""
    return _tag


def set_highlight_tag(name: str | None) -> None:
    """Set from the config when the app starts and when pipeline settings are built."""
    global _tag
    _tag = (name or "").strip() or DEFAULT_TAG

BOT = "\U0001f916"  # 🤖 marks the model's line in a highlight comment

# category -> (Zotero colour, emoji, heading), in the order the note shows them
CATEGORIES: dict[str, tuple[str, str, str]] = {
    "main": ("#5fb236", "💡", "Main ideas and conclusions"),
    "question": ("#2ea8e5", "❔", "Questions and hypotheses"),
    "result": ("#e56eee", "⚡", "Results"),
    "important": ("#ffd400", "⭐", "Important"),
    "caveat": ("#ff6666", "⛔", "Weaknesses and caveats"),
    "definition": ("#a28ae5", "🧩", "Definitions and concepts"),
    "future": ("#f19837", "📣", "Future directions and project ideas"),
    "method": ("#aaaaaa", "⚙️", "Methods"),
}

# The template's line-leading symbol per category (a vault's CSS can turn them into icons)
SYMBOLS: dict[str, str] = {
    "main": "$",
    "question": "?",
    "result": "€",
    "important": "&",
    "caveat": "!",
    "definition": "~",
    "future": "@",
    "method": "%",
}


def category(colour: str | None) -> str:
    """Zotero colour -> category key, 'other' for colours outside the scheme."""
    colour = (colour or "").lower()
    return next((k for k, v in CATEGORIES.items() if v[0] == colour), "other")
