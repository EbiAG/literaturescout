"""
One-time clean-up of notes written before 2026-11-21: the labels the note
template renamed, and the key issues with their label first, correctable ones
before the others.

Only the template's own lines change: a heading, or a bold label at the start
of a model-written line. Nothing under '## My notes' is touched. A key-issues
section whose lines don't all have the old shape is left as it is.
`relabel(text)` returns the new text and what changed; the caller writes it.
"""

from __future__ import annotations

import re

from .render import CAN, CANNOT

# (pattern on one line, replacement, name for the report)
LINE_RULES: list[tuple[re.Pattern, str, str]] = [
    (re.compile(r"^(- \$ \*\*)Synthesis(\*\*:)"), r"\1Authors' conclusions\2", "Synthesis"),
    (re.compile(r"^(- \? \*\*)Foundational evidence(\*\*:)"), r"\1Background\2", "Foundational evidence"),
    (re.compile(r"^(- % \*\*)Implicit aims(\*\*:)"), r"\1Unstated aims\2", "Implicit aims"),
    (re.compile(r"^(- % \*\*)Sound(\*\*:)"), r"\1Strengths\2", "Sound"),
    (re.compile(r"^(###\s+\S+\s+)Results against methods\b"), r"\1Inconsistencies", "Results against methods"),
    (re.compile(r"^(###\s+\S+\s+)Inferences\b"), r"\1Claims", "Inferences"),
    (re.compile(r"^(###\s+\S+\s+)Questions/Hypothesis\b"), r"\1Questions and hypotheses", "Questions/Hypothesis"),
    (re.compile(r"^(> \[!quote\][+-]?\s+\S+\s+)Questions/Hypothesis\b"), r"\1Questions and hypotheses", "Questions/Hypothesis"),
    (re.compile(r"^(\s*- \*\*)Species/Model(\*\*:)"), r"\1Species or model\2", "Species/Model"),
    (re.compile(r"^(\s*- \*\*)Sample Size(\*\*:)"), r"\1Sample size\2", "Sample Size"),
    (re.compile(r"^(\s*- \*\*)Observation Type(\*\*:)"), r"\1Observation type\2", "Observation Type"),
    (re.compile(r"^(\s*- \*\*)Sampling Effort(\*\*:)"), r"\1Sampling effort\2", "Sampling Effort"),
    (re.compile(r"^(- @ \*\*)Open Questions(\*\*:)"), r"\1Open questions\2", "Open Questions"),
    (re.compile(r"^(###\s+\S+\s+)Important Citations\b"), r"\1Important citations", "Important Citations"),
]

KEY_ISSUES = re.compile(r"^###\s+\S+\s+Key issues\b")
# "- ! 2. <text>" then " **[Not correctable]**." with an optional new study, or " *Fix*: <fix>", or nothing
OLD_ISSUE = re.compile(
    r"^- ! \d+\. (?P<text>.*?)"
    r"(?: \*\*\[Not correctable\]\*\*\.?(?: \*A new study would need\*: (?P<new>.*))?(?P<nc>)| \*Fix\*: (?P<fix>.*))?$"
)
MY_NOTES = re.compile(r"^## My notes\s*$", re.MULTILINE)


def _issues(lines: list[str]) -> list[str] | None:
    """The key-issue lines in the new shape, or None when one isn't in the old shape."""
    out_can, out_cannot = [], []
    for ln in lines:
        m = OLD_ISSUE.match(ln)
        if not m:
            return None
        text = m.group("text").strip()
        if "[Not correctable]" in text or "*Fix*:" in text:
            return None  # a shape this doesn't know: leave the section as it is
        if m.group("nc") is not None:
            new = m.group("new")
            out_cannot.append(f"- ! {CANNOT} {text}" + (f" *A new study would need*: {new.strip()}" if new else ""))
        else:
            fix = m.group("fix")
            out_can.append(f"- ! {CAN} {text}" + (f" *Fix*: {fix.strip()}" if fix else ""))
    return out_can + out_cannot


def relabel(text: str) -> tuple[str, list[str]]:
    """(the new text, the names of what changed). Line endings are kept."""
    crlf = "\r\n" in text
    body = text.replace("\r\n", "\n")
    m = MY_NOTES.search(body)
    head, tail = (body[: m.start()], body[m.start() :]) if m else (body, "")
    lines = head.split("\n")
    changed: list[str] = []
    for i, ln in enumerate(lines):
        for pat, rep, name in LINE_RULES:
            new = pat.sub(rep, ln, count=1)
            if new != ln:
                lines[i] = ln = new
                changed.append(name)
                break
    # key issues: the block of '- ! ' lines under the heading
    for i, ln in enumerate(lines):
        if not KEY_ISSUES.match(ln):
            continue
        j = i + 1
        while j < len(lines) and lines[j].startswith("- ! "):
            j += 1
        block = lines[i + 1 : j]
        if block and not all(b.startswith(f"- ! {CAN}") or b.startswith(f"- ! {CANNOT}") for b in block):
            new_block = _issues(block)
            if new_block is not None:
                lines[i + 1 : j] = new_block
                changed.append("Key issues")
    new_text = "\n".join(lines) + tail
    if crlf:
        new_text = new_text.replace("\n", "\r\n")
    return new_text, changed
