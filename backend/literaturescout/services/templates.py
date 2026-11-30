"""
Import and export (Settings → General): settings files with interests, screening
criteria, prompts and starting tags, taken up only on purpose.

A settings file is TOML (no page names the type). The app ships one example per
file in `literaturescout/templates/`; a user can import a file, or export their
own. Nothing applies by itself: the panel shows a preview of every part that
would change, the user ticks the parts, and `apply` copies their text into the
user's own settings (the same store the pages save to), so later edits are the
user's and an update never changes them. Before it writes, `apply` keeps the
values it replaces (`<app_state>/template_undo.json`) and `undo` puts them back.
`<app_state>/template_origin.json` remembers what came from which file or
example, so the panel can say so until the user edits it.

    id = "social-insects"            # optional; from the file name
    name = "Social insects"          # an example's name; an exported file has none
    field = "Animal behaviour"       # optional, not shown
    description = "One line."        # an example's line
    credit = "Shared by ..."         # optional
    starting_tags = ["Ants", ...]    # optional
    screening_instructions = "..."   # optional: Custom screening criteria (Settings → Interests)
    scoring_prompt = "..."           # optional: Settings → Language model → Prompts
    note_prompt = "..."              # optional
    [[interests]]                    # optional
    name = "..."
    text = "..."
    weight = 1.0                     # the priority: about 1.15 High, 1 Normal, 0.85 Low
"""

from __future__ import annotations

import hashlib
import json
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

from ..config import Config
from .settings_store import SettingsError, SettingsStore

BUILT_IN = Path(__file__).resolve().parent.parent / "templates"
MAX_BYTES = 200_000

# part -> (settings section, key, label)
PARTS: dict[str, tuple[str, str, str]] = {
    "interests": ("embeddings", "themes", "Interests"),
    "screening_instructions": ("scout", "rubric", "Screening criteria"),
    "scoring_prompt": ("scout", "prompt", "Screening prompt"),
    "note_prompt": ("notes", "prompt", "Note prompt"),
    "starting_tags": ("scout", "starting_tags", "Starting tags"),
}


class TemplateError(Exception):
    """The file is not a settings file, or a part cannot be used (422)."""


class NothingToExport(TemplateError):
    pass


NOT_SETTINGS = "This file is not a LiteratureScout settings file."
OTHER_VERSION = "Made for another version of the app: cannot be imported"


# ---- reading ------------------------------------------------------------------
def parse(text: str, default_id: str = "loaded", source: str = "") -> dict[str, Any]:
    """A settings file from its TOML text, checked for shape; unknown keys are ignored.
    `source` is what the panel calls it after an import (the file's name)."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise TemplateError(NOT_SETTINGS)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise TemplateError(NOT_SETTINGS) from e
    name = str(data.get("name") or "").strip()
    out: dict[str, Any] = {
        "id": str(data.get("id") or default_id).strip(),
        "name": name,
        "source": source or name or "a file",
        "field": str(data.get("field") or "").strip(),
        "description": str(data.get("description") or "").strip(),
        "credit": str(data.get("credit") or "").strip(),
    }
    interests = []
    for t in data.get("interests") or []:
        if not isinstance(t, dict):
            raise TemplateError(NOT_SETTINGS)
        n, x = str(t.get("name") or "").strip(), str(t.get("text") or "").strip()
        if not (n or x):
            continue
        try:
            w = float(t.get("weight", 1.0))
        except (TypeError, ValueError) as e:
            raise TemplateError(NOT_SETTINGS) from e
        interests.append({"name": n, "text": x, "weight": w})
    if interests:
        out["interests"] = interests
    for key in ("screening_instructions", "scoring_prompt", "note_prompt"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            out[key] = v.strip() + "\n"
    from literaturescout_pipeline.tag_style import topic_tag

    tags = list(dict.fromkeys(t for t in (topic_tag(x) for x in data.get("starting_tags") or []) if t))
    if tags:
        out["starting_tags"] = tags
    if not any(k in out for k in PARTS):
        raise TemplateError(NOT_SETTINGS)
    return out


def built_in() -> list[dict[str, Any]]:
    """The examples the app ships; each is called "the {name} example" after an import."""
    out = []
    for path in sorted(BUILT_IN.glob("*.toml")):
        try:
            t = parse(path.read_text(encoding="utf-8"), path.stem)
        except (OSError, TemplateError):
            continue  # a broken file is left out, never applied
        t["name"] = t["name"] or path.stem
        t["source"] = f"the {t['name']} example"
        out.append(t)
    return out


def find(template_id: str) -> dict[str, Any]:
    t = next((t for t in built_in() if t["id"] == template_id), None)
    if t is None:
        raise TemplateError(f"No example {template_id!r}")
    return t


def summary(t: dict[str, Any]) -> dict[str, Any]:
    return {k: t[k] for k in ("id", "name", "source", "field", "description", "credit")} | {"parts": [p for p in PARTS if p in t]}


# ---- comparing and applying ------------------------------------------------------
def _current(config: Config, part: str) -> Any:
    section, key, _ = PARTS[part]
    value = getattr(getattr(config, section), key)
    if part == "interests":
        return [{"name": t.name, "text": t.text, "weight": t.weight} for t in value]
    return list(value) if isinstance(value, list) else (value or "")


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _problem(part: str, value: Any) -> str | None:
    """Why a part cannot be used as it is: a prompt whose placeholders this version of the app does not have."""
    from literaturescout_pipeline.templates import check

    if part == "scoring_prompt":
        from literaturescout_pipeline.scout import prompts

        why = check(value, prompts.INSTRUCTIONS)
    elif part == "note_prompt":
        from literaturescout_pipeline.notes import prompts

        why = check(value, prompts.INSTRUCTIONS)
    else:
        return None
    return OTHER_VERSION if why else None  # the placeholders `why` names are for developers


def preview(config: Config, t: dict[str, Any]) -> dict[str, Any]:
    """Every part the template has: what it would set, what is there now, and whether it can be used.
    Starting tags are compared with the tags in use: once the user's digests have tags of their own,
    those are used instead, so imported starting tags would change nothing (`unused`)."""
    parts = []
    for part, (_section, _key, label) in PARTS.items():
        if part not in t:
            continue
        now = _current(config, part)
        same = _digest(now) == _digest(t[part])
        unused = False
        if part == "starting_tags":
            from literaturescout_pipeline.scout.prompts import digest_tags

            own = digest_tags(config.digests_dir)
            unused = bool(own)
            now = own or now
            same = set(now) == set(t[part])
        parts.append({"part": part, "label": label, "value": t[part], "current": now, "same": same, "unused": unused and not same, "problem": _problem(part, t[part])})
    return {"template": summary(t), "parts": parts}


def _state(config: Config, name: str) -> Path:
    return config.app_state_dir / name


def apply(config: Config, store: SettingsStore, t: dict[str, Any], parts: list[str]) -> dict[str, Any]:
    """Copy the chosen parts into the user's settings, keeping what they replace for `undo`."""
    chosen = [p for p in PARTS if p in parts and p in t]
    if not chosen:
        raise TemplateError("Select at least one part.")
    for p in chosen:
        why = _problem(p, t[p])
        if why:
            raise TemplateError(f"{PARTS[p][2]}: {why[:1].lower()}{why[1:]}.")
    overlay = store.overlay()
    before = {p: {"stored": PARTS[p][1] in overlay.get(PARTS[p][0], {}), "value": overlay.get(PARTS[p][0], {}).get(PARTS[p][1])} for p in chosen}
    by_section: dict[str, dict[str, Any]] = {}
    for p in chosen:
        section, key, _ = PARTS[p]
        by_section.setdefault(section, {})[key] = t[p]
    if "rubric" in by_section.get("scout", {}):
        by_section["scout"]["instructions"] = "own"  # the Interests page's choice: the own text
    try:
        for section, patch in by_section.items():
            store.update(section, patch)
    except SettingsError as e:
        raise TemplateError(str(e)) from e
    now = datetime.now().isoformat(timespec="seconds")
    _write(_state(config, "template_undo.json"), {"template": t["source"], "at": now, "before": before})
    _write(_state(config, "template_origin.json"), {"template": t["source"], "at": now, "parts": {p: _digest(t[p]) for p in chosen}})
    return origin(config)


def undo(config: Config, store: SettingsStore) -> dict[str, Any]:
    """Put back what the last `apply` replaced."""
    path = _state(config, "template_undo.json")
    data = _read(path)
    if not data:
        raise TemplateError("Nothing to undo.")
    for part, was in data.get("before", {}).items():
        if part not in PARTS:
            continue
        section, key, _ = PARTS[part]
        if was.get("stored"):
            patch = {key: was.get("value")}
            if key == "rubric":
                patch["instructions"] = "own" if (was.get("value") or "").strip() else "interests"
            store.update(section, patch)
        else:
            store.reset(section, [key])
    path.unlink(missing_ok=True)
    _state(config, "template_origin.json").unlink(missing_ok=True)
    return {"undone": data.get("template")}


def origin(config: Config) -> dict[str, Any]:
    """Which parts still hold an import's text unchanged (`template`: the file's name, or
    "the {name} example"), and whether Undo is possible."""
    data = _read(_state(config, "template_origin.json")) or {}
    unchanged = [PARTS[p][2] for p, h in (data.get("parts") or {}).items() if p in PARTS and _digest(_current(config, p)) == h]
    return {"template": data.get("template") if unchanged else None, "at": data.get("at"), "parts": unchanged, "can_undo": _state(config, "template_undo.json").is_file()}


# ---- exporting -------------------------------------------------------------------
def export(config: Config) -> str:
    """The user's own settings as a file (the API names it). Only text the user set
    themselves is included: a default prompt is left out, so it never overrides a
    newer default for whoever imports the file."""
    from literaturescout_pipeline.scout.prompts import digest_tags

    from .pipeline_jobs import notes_prompt, scout_prompt

    def q(s: str) -> str:
        return json.dumps(s, ensure_ascii=False)

    def block(s: str) -> str:
        s = s.strip().replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
        return f'"""\n{s}\n"""'

    lines: list[str] = []
    tags = digest_tags(config.digests_dir) or list(config.scout.starting_tags)
    if tags:
        lines.append("starting_tags = [" + ", ".join(q(t) for t in tags) + "]")
    if config.scout.rubric.strip():
        lines.append(f"screening_instructions = {block(config.scout.rubric)}")
    s_text, _ = scout_prompt(config)
    if s_text:
        lines.append(f"scoring_prompt = {block(s_text)}")
    n_text, _ = notes_prompt(config)
    if n_text:
        lines.append(f"note_prompt = {block(n_text)}")
    for t in config.embeddings.themes:
        lines += ["", "[[interests]]", f"name = {q(t.name)}", f"text = {q(t.text)}", f"weight = {t.weight}"]
    if not lines:
        raise NothingToExport("Nothing to export yet: add your interests first.")
    text = "# LiteratureScout settings: import them in Settings → General → Import and export.\n" + "\n".join(lines) + "\n"
    parse(text)  # what is written can be read back
    return text


# ---- files -----------------------------------------------------------------------
def _read(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
