"""
Tolerant JSON reading for model output (contracts/llm.md, "Repair rules").

Small local models and prompt-only JSON mode produce the same handful of
faults: prose around the value, a Markdown code fence, trailing commas,
Python literals, curly quotes, or an answer cut off by the token limit. Each
repair is tried in order and the first parse that succeeds wins; nothing is
guessed beyond closing what was left open. Anything else raises.
"""

from __future__ import annotations

import json
import re
from typing import Any

FENCE_RE = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*\n?(.*?)\n?\s*```\s*$", re.DOTALL)
TRAILING_COMMA_RE = re.compile(r",(\s*[}\]])")
PY_LITERALS = ((r"\bTrue\b", "true"), (r"\bFalse\b", "false"), (r"\bNone\b", "null"))
SMART_QUOTES = {"“": '"', "”": '"', "‘": "'", "’": "'"}


class JSONRepairError(ValueError):
    pass


def parse_json(text: str, want: type | tuple[type, ...] | None = None) -> Any:
    """Parse the model's answer, repairing the usual faults. `want` (dict,
    list) rejects a value of the wrong shape after parsing."""
    if text is None:
        raise JSONRepairError("empty answer")
    candidates = _candidates(text)
    last: Exception | None = None
    for cand in candidates:
        for variant in _variants(cand):
            try:
                val = json.loads(variant)
            except ValueError as e:
                last = e
                continue
            if want is not None and not isinstance(val, want):
                last = JSONRepairError(f"expected {want}, got {type(val).__name__}")
                continue
            return val
    raise JSONRepairError(f"could not read JSON from the answer: {last}") from last


# ---------------------------------------------------------------------------
def _candidates(text: str) -> list[str]:
    """The raw text, the fenced body, and the outermost {...} / [...] span."""
    t = text.lstrip("﻿").strip()
    out = [t]
    m = FENCE_RE.match(t)
    if m:
        out.append(m.group(1).strip())
    # anything before the first bracket is prose ("Here is the JSON:")
    for opener in ("{", "["):
        i = t.find(opener)
        if i > 0:
            out.append(t[i:])
    # an inner fence after prose
    m2 = re.search(r"```[a-zA-Z0-9_-]*\s*\n(.*?)\n\s*```", t, re.DOTALL)
    if m2:
        out.append(m2.group(1).strip())
    seen: set[str] = set()
    uniq = []
    for c in out:
        if c and c not in seen:
            seen.add(c)
            uniq.append(c)
    return uniq


def _variants(s: str):
    yield s
    s2 = _strip_trailing_prose(s)
    if s2 != s:
        yield s2
    s3 = _fix_literals(s2)
    if s3 != s2:
        yield s3
    s4 = TRAILING_COMMA_RE.sub(r"\1", s3)
    if s4 != s3:
        yield s4
    s5 = _close_open(s4)
    if s5 != s4:
        yield s5
        yield TRAILING_COMMA_RE.sub(r"\1", s5)


def _strip_trailing_prose(s: str) -> str:
    """Cut after the bracket that closes the first opener, if there is one."""
    if not s or s[0] not in "{[":
        return s
    depth, in_str, esc = 0, False, False
    for i, c in enumerate(s):
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c in "{[":
            depth += 1
        elif c in "}]":
            depth -= 1
            if depth == 0:
                return s[: i + 1]
    return s


def _fix_literals(s: str) -> str:
    for a, b in PY_LITERALS:
        s = re.sub(a, b, s)
    for a, b in SMART_QUOTES.items():
        s = s.replace(a, b)
    return s


def _close_open(s: str) -> str:
    """An answer cut off mid-way: close the open string, drop a dangling
    partial member, close the brackets in order."""
    if not s or s[0] not in "{[":
        return s
    stack: list[str] = []
    in_str, esc = False, False
    for c in s:
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            continue
        if c == '"':
            in_str = True
        elif c in "{[":
            stack.append("}" if c == "{" else "]")
        elif c in "}]" and stack:
            stack.pop()
    if not stack and not in_str:
        return s
    out = s + ('"' if in_str else "")
    # inside an object: drop a trailing `"key`, `"key":` or `"key": value` fragment
    # that was cut off (the retry fetches the missing answer)
    if stack and stack[-1] == "}":
        out = re.sub(r',?\s*"[^"]*"\s*(:\s*("[^"]*"|[\w.\-]*)?)?\s*$', "", out)
    out = re.sub(r",\s*$", "", out)
    return out + "".join(reversed(stack))
