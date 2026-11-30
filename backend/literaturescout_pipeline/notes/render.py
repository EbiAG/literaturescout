"""
The note JSON -> the note template (contracts/paper-note.md): plain `##` headings, `###`
headings with their emojis and `%% fold %%`, each section's bullet
character (`$ ? € % ¿ ! @ ^`), TAB-nested bullets under Experiment details.
`body()` returns the Key takeaways bullets and the rest separately, which
is what `layout.summary_note` takes.
"""

from __future__ import annotations

import re

from ..categories import CATEGORIES
from ..tag_style import british_name, british_tag
from . import evidence, prompts

# A key issue starts with one of these; the app shows them as badges.
CAN = "**[Correctable]**"
CANNOT = "**[Not correctable]**"


class NoteShapeError(ValueError):
    """The model's JSON lacks a section the note cannot do without."""


def _s(v) -> str:
    return " ".join(str(v or "").split()).replace("—", ", ").replace(" , ", ", ")


def _list(v) -> list:
    return v if isinstance(v, list) else []


def _dict(v) -> dict:
    return v if isinstance(v, dict) else {}


def norm_tag(t: str) -> str:
    t = str(t).strip().lstrip("#").lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def check(note: dict) -> list[str]:
    """Names of required sections that are missing or empty."""
    missing = []
    for k in prompts.REQUIRED:
        v = note.get(k)
        if v is None or (isinstance(v, (str, list, dict)) and not v):
            missing.append(k)
    if "methods" not in missing and not _s(_dict(note.get("methods")).get("summary")):
        missing.append("methods.summary")
    if "methods_assessment" not in missing and not _list(_dict(note.get("methods_assessment")).get("items")):
        missing.append("methods_assessment.items")
    return missing


NOT_STATED = "Not stated in the answer."


def fill(note: dict, missing: list[str]) -> dict:
    """The note with each missing sub-part from `check` (`methods.summary`,
    `methods_assessment.items`) set to NOT_STATED in the shape `body` reads:
    a string for a text field, one item for a list. Whole sections are left
    alone."""
    out = dict(note)
    for name in missing:
        section, _, part = name.partition(".")
        if not part:
            continue
        sub = dict(_dict(out.get(section)))
        sub[part] = [{"label": "", "text": NOT_STATED}] if part == "items" else NOT_STATED
        out[section] = sub
    return out


def tags(note: dict) -> list[str]:
    out = []
    for t in _list(note.get("tags")):
        n = british_tag(norm_tag(t))  # British spelling whatever the model wrote (tag_style)
        if n and n not in out and n not in ("literature-note", "claude-summary", "gemini-summary"):
            out.append(n)
    return out[:6]


def takeaways(note: dict) -> str:
    items = [_s(x) for x in _list(note.get("key_takeaways")) if _s(x)]
    return "\n".join(f"- {x.lstrip('- ')}" for x in items) or "- (no takeaways given)"


def body(note: dict, att_key: str | None = None) -> tuple[str, str]:
    """(Key takeaways bullets, the rest of the note from 'What the paper reports' on).
    Each finding and inference claim gets its source line underneath (evidence.py);
    `att_key` makes its page a link to the PDF in Zotero."""
    missing = check(note)
    if missing:
        raise NoteShapeError("the model's answer lacks " + ", ".join(missing))
    L: list[str] = []
    m = _dict(note.get("methods"))
    ma = _dict(note.get("methods_assessment"))
    inf = _dict(note.get("inferences"))

    L += ["## What the paper reports", ""]
    L += ["### 💡 Main ideas and conclusions %% fold %%", f"- $ **Authors' conclusions**: {_s(note.get('synthesis'))}", ""]
    L += [f"### ❔ {CATEGORIES['question'][2]} %% fold %%", f"- ? **Hypothesis**: {_s(note.get('hypothesis'))}"]
    if _s(note.get("foundational_evidence")):
        L.append(f"- ? **Background**: {_s(note.get('foundational_evidence'))}")
    L.append("")
    L.append("### ⚡ Results %% fold %%")
    results = [_dict(r) for r in _list(note.get("results"))[:6]]
    for r in results:
        label = _s(r.get("label")) or "Finding"
        line = f"- € **{label}**: {_s(r.get('finding'))}".rstrip()
        L.append(f"{line} {evidence.marker(r, att_key)}".rstrip())
    sources = evidence.box(results, lambda r: _s(r.get("label")) or "Finding", att_key)
    L += ["", *sources] if sources else []
    L.append("")
    L += ["### ⚙️ Methods %% fold %%", "- % **Experiment details**:"]
    for key, label in (("species_model", "Species or model"), ("sample_size", "Sample size"), ("setup", "Setup"), ("observation_type", "Observation type"), ("sampling_effort", "Sampling effort")):
        L.append(f"\t\t- **{label}**: {_s(m.get(key)) or 'not reported'}")
    L += [f"- % **Summary**: {_s(m.get('summary'))}", ""]

    L += ["## Critical assessment", ""]
    L.append("### 🧪 Methods assessment %% fold %%")
    if _s(ma.get("implicit_aims")):
        L.append(f"- % **Unstated aims**: {_s(ma.get('implicit_aims'))}")
    for it in _list(ma.get("items"))[:12]:
        it = _dict(it)
        L.append(f"- % **{_s(it.get('label')) or 'Design'}**: {_s(it.get('text'))}")
    if _s(ma.get("statistics")):
        L.append(f"- % **Statistics**: {_s(ma.get('statistics'))}")
    if _s(ma.get("sound")):
        L.append(f"- % **Strengths**: {_s(ma.get('sound'))}")
    L += [f"- % **Verdict**: {_s(ma.get('verdict')) or 'Not stated.'}", ""]
    L.append("### 📊 Inconsistencies %% fold %%")
    ram = [_s(x) for x in _list(note.get("results_against_methods")) if _s(x)]
    L += [f"- € {x}" for x in ram] or ["- € No inconsistencies found."]
    L.append("")
    L.append("### 🧠 Claims %% fold %%")
    claims = [_dict(c) for c in _list(inf.get("claims"))]
    for c in claims:
        rests = f" (rests on {_s(c.get('rests_on'))})" if _s(c.get("rests_on")) else ""
        verdict = _s(c.get("verdict")) or "unsupported"
        line = f"- ¿ **{_s(c.get('claim'))}**{rests}: {verdict}. {_s(c.get('reasoning'))}".rstrip()
        L.append(f"{line} {evidence.marker(c, att_key, claim=True)}".rstrip())
    L.append(f"- ¿ **Verdict**: {_s(inf.get('verdict')) or 'Not stated.'}")
    sources = evidence.box(claims, lambda c: _s(c.get("claim")) or "Claim", att_key)
    L += ["", *sources] if sources else []
    L.append("")
    L.append("### ⛔ Key issues %% fold %%")
    # the label first; correctable issues, then not correctable ones, each group in the model's ranking
    issues = [_dict(k) for k in _list(note.get("key_issues"))[:5]]
    for k in sorted(issues, key=lambda k: bool(k.get("not_correctable"))):
        if k.get("not_correctable"):
            line = f"- ! {CANNOT} {_s(k.get('text'))}"
            if _s(k.get("new_study")):
                line += f" *A new study would need*: {_s(k.get('new_study'))}"
        else:
            line = f"- ! {CAN} {_s(k.get('text'))}"
            if _s(k.get("fix")):
                line += f" *Fix*: {_s(k.get('fix'))}"
        L.append(line)
    L.append("")
    L.append("### 📣 Future directions and project ideas %% fold %%")
    oq = [_s(x) for x in _list(note.get("open_questions")) if _s(x)]
    L += [f"- @ **Open questions**: {' '.join(oq) if oq else 'None stated.'}", ""]

    L += ["## Keywords & References"]
    kws = [_dict(k) for k in _list(note.get("keywords")) if _s(_dict(k).get("concept"))]
    L += [f"- [[{_concept(k['concept'])}]]: {_s(k.get('text'))}" for k in kws[:6]] or ["- (none)"]
    L.append("")
    L.append("### 🔖 Important citations %% fold %%")
    cits = [_dict(c) for c in _list(note.get("citations")) if _s(_dict(c).get("citekey")) or _s(_dict(c).get("title"))]
    L += [f"- ^ {_cited(c)}: {_s(c.get('text'))}" for c in cits[:4]] or ["- ^ (none)"]
    return takeaways(note), "\n".join(L).rstrip() + "\n"


def meta_from_note(note: dict, citekey_hint: str = "") -> dict | None:
    """Metadata the model read off the first page, for a PDF not in Zotero."""
    m = _dict(note.get("meta"))
    if not _s(m.get("title")):
        return None
    authors = [_s(a) for a in _list(m.get("authors")) if _s(a)]
    year = m.get("year") if isinstance(m.get("year"), int) and m.get("year") > 1800 else None
    return {"title": _s(m.get("title")), "authors": authors, "year": year, "publisher": _s(m.get("journal")), "doi": _s(m.get("doi")), "item_type": "journalArticle", "citekey": citekey_hint}


def _concept(name: str) -> str:
    """A concept link's name, in British spelling whatever the model wrote (tag_style)."""
    return british_name(re.sub(r"[\[\]|#]", "", _s(name)).strip()) or "Concept"


def _cited(c: dict) -> str:
    """A citation as the note writes it: a link to the library's paper, or plain
    text when the library does not have it (references.py sets `_ref`)."""
    ref = _dict(c.get("_ref"))
    if _s(ref.get("plain")):
        return _s(ref["plain"])
    return f"[[{_citekey(ref.get('citekey') or c.get('citekey'))}]]"


def _citekey(k: str) -> str:
    k = re.sub(r"[\[\]|#\s]", "", str(k)).lower()
    return k or "unknown"
