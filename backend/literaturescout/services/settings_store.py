"""
Settings the user edits in the app.

`config.toml` is the install-time file (paths, server, backend) and stays as
the installer wrote it. What the Settings pages change goes to
`<app_state>/settings.json`, an overlay that `load_config` applies on top of
the file at startup and that this store updates at runtime, section by
section, after validating the merged result with the same pydantic models.
Secrets never pass through here: keys live in the environment or the OS
credential store (`literaturescout_pipeline.llm.keys`).
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from literaturescout_pipeline.embeddings import EmbeddingSettings
from literaturescout_pipeline.llm import LLMSettings

from ..config import (
    LLM,
    Autocommit,
    Config,
    Email,
    Embeddings,
    Feeds,
    Folders,
    Jobs,
    Notes,
    Papers,
    Scout,
    Tags,
    Zotero,
)

log = logging.getLogger(__name__)

OVERLAY_NAME = "settings.json"
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# section -> (model, editable keys; None = every field)
SECTIONS: dict[str, tuple[type[BaseModel], set[str] | None]] = {
    "feeds": (Feeds, None),
    "scout": (Scout, None),
    "llm": (LLM, None),
    "embeddings": (Embeddings, None),
    "jobs": (Jobs, {"schedule", "catch_up", "check_hourly"}),
    # the env var NAMES stay in the file; the conventions, the tag writes and the highlights are editable
    "zotero": (Zotero, {"refresh_minutes", "tag_queue", "tag_claimed", "tag_done", "tag_failed", "highlight_tag", "excluded_collections", "write_tags", "highlights"}),
    "notes": (Notes, None),
    "folders": (Folders, set()),  # changed only through Settings → Notes folder (services/notes_folder.py), which moves the files
    "email": (Email, None),
    "autocommit": (Autocommit, None),
    "papers": (Papers, None),
    "tags": (Tags, None),
}


class SettingsError(ValueError):
    """A bad value; the message is for the user."""


def error_text(e: ValidationError) -> str:
    """The first validation error as a sentence for the page (N10): no field key and no
    "Value error, " prefix, a capital first letter and a full stop."""
    msg = str(e.errors()[0].get("msg") or "This value cannot be used")
    for prefix in ("Value error, ", "Assertion failed, "):
        msg = msg.removeprefix(prefix)
    msg = msg[:1].upper() + msg[1:]
    return msg if msg.endswith((".", "?", "!")) else msg + "."


def overlay_path(config: Config) -> Path:
    return config.app_state_dir / OVERLAY_NAME


def read_overlay(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        log.warning("unreadable %s: %s", path, e)
        return {}
    return {k: v for k, v in data.items() if k in SECTIONS and isinstance(v, dict)}


def deep_merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class SettingsStore:
    def __init__(self, config: Config):
        self.config = config
        self.path = overlay_path(config)

    # ---- read -------------------------------------------------------------
    def overlay(self) -> dict[str, Any]:
        return read_overlay(self.path)

    def effective(self) -> dict[str, Any]:
        """Every editable section as the app currently uses it, plus which
        keys the overlay sets, for the pages."""
        ov = self.overlay()
        return {
            "sections": {name: getattr(self.config, name).model_dump(mode="json") for name in SECTIONS},
            "overrides": {name: sorted(ov.get(name, {})) for name in SECTIONS},
            "from_file": {name: sorted(self._file_section(name)) for name in SECTIONS},  # the read view's "config file" tag
            "editable": {name: sorted(keys) if keys is not None else None for name, (_m, keys) in SECTIONS.items()},
            "config_file": str(self.config.source) if self.config.source else None,
            "overlay_file": str(self.path),
            "readonly": self._readonly(),
        }

    def _readonly(self) -> dict[str, Any]:
        """Install-time values the pages show but do not edit (already redacted)."""
        pub = self.config.public_dict()
        return {
            "paths": {**pub.get("paths", {}), **pub.get("_derived", {})},
            "server": pub.get("server", {}),
            "folders": pub.get("folders", {}),
            "zotero": pub.get("zotero", {}),
            "jobs_backend": self.config.jobs.resolved_backend(),
            "logs": pub.get("logs", {}),
        }

    # ---- write ------------------------------------------------------------
    def update(self, section: str, patch: dict[str, Any]) -> BaseModel:
        if section not in SECTIONS:
            raise SettingsError(f"unknown settings section {section!r}")
        if section == "folders":
            raise SettingsError("The notes folder is changed with its own Save, which moves the files.")
        model, allowed = SECTIONS[section]
        fields = set(model.model_fields)
        patch = dict(patch or {})
        if section == "scout":
            patch = self._rubric_choice(patch)
        patch = {k: v for k, v in patch.items() if k in fields and (allowed is None or k in allowed)}
        if not patch:
            return getattr(self.config, section)
        current = getattr(self.config, section).model_dump()
        try:
            new = model.model_validate({**current, **patch})
        except ValidationError as e:
            raise SettingsError(error_text(e)) from e
        self._check(section, new)
        ov = self.overlay()
        ov[section] = {**ov.get(section, {}), **json.loads(json.dumps(patch, default=str))}
        if section == "zotero" and "highlights" in patch:  # the two switches it replaced (config.Config._older_highlights)
            ov["zotero"].pop("write_highlights", None)
            ov.get("notes", {}).pop("highlights", None)
        self._write(ov)
        setattr(self.config, section, new)
        return new

    def reset(self, section: str, keys: list[str] | None = None) -> BaseModel:
        """Drop overlay keys (all of the section when `keys` is None) so the
        config file's values apply again."""
        if section not in SECTIONS:
            raise SettingsError(f"unknown settings section {section!r}")
        ov = self.overlay()
        if keys is None:
            ov.pop(section, None)
        else:
            for k in keys:
                ov.get(section, {}).pop(k, None)
        self._write(ov)
        # rebuild the section from the file + remaining overlay
        base = self._file_section(section)
        merged = deep_merge(base, ov.get(section, {}))
        model, _ = SECTIONS[section]
        new = model.model_validate(merged)
        setattr(self.config, section, new)
        return new

    def store_raw(self, section: str, values: dict[str, Any]) -> None:
        """Write values to the overlay and the live config without the page
        checks (the start-up move of a rubric file's text)."""
        ov = self.overlay()
        ov[section] = {**ov.get(section, {}), **values}
        self._write(ov)
        model, _ = SECTIONS[section]
        setattr(self.config, section, model.model_validate({**getattr(self.config, section).model_dump(), **values}))

    # ---- helpers ------------------------------------------------------------
    def _rubric_choice(self, patch: dict[str, Any]) -> dict[str, Any]:
        """Settings → Interests (Screening criteria) sends `instructions`: "own" (Custom: the text in
        `rubric`, which must not be empty) or "interests" (no own text, no
        file). Own text is at most RUBRIC_MAX characters."""
        from .pipeline_jobs import RUBRIC_MAX

        choice = patch.pop("instructions", None)
        if choice == "interests":
            patch["rubric"] = ""
            patch["rubric_file"] = ""
        elif choice == "own":
            text = patch.get("rubric", self.config.scout.rubric)
            if not isinstance(text, str) or not text.strip():
                raise SettingsError("Enter your custom criteria, or choose Made from your interests.")
        elif choice is not None:
            raise SettingsError("Choose Made from your interests or Custom.")
        rubric = patch.get("rubric")
        if isinstance(rubric, str) and len(rubric) > RUBRIC_MAX:
            raise SettingsError(f"The custom criteria are {len(rubric):,} characters; the limit is {RUBRIC_MAX:,}.")
        return patch

    def _file_section(self, section: str) -> dict:
        import tomllib

        if self.config.source and Path(self.config.source).is_file():
            with open(self.config.source, "rb") as f:
                return dict(tomllib.load(f).get(section) or {})
        return {}

    def _check(self, section: str, new: BaseModel) -> None:
        """The pipeline's own validation (modes, presets, time formats)."""
        try:
            if section == "llm":
                LLMSettings.from_mapping(new.model_dump())
            elif section == "embeddings":
                EmbeddingSettings.from_mapping(new.model_dump())
        except ValueError as e:
            raise SettingsError(str(e)) from e
        if section in ("scout", "notes") and getattr(new, "prompt", "").strip():
            from literaturescout_pipeline.templates import check

            if section == "scout":
                from literaturescout_pipeline.scout import prompts as scout_prompts

                why = check(new.prompt, scout_prompts.INSTRUCTIONS)  # type: ignore[attr-defined]
                label = "Screening prompt"
            else:
                from literaturescout_pipeline.notes import prompts as note_prompts

                why = check(new.prompt, note_prompts.INSTRUCTIONS)  # type: ignore[attr-defined]
                label = "Note prompt"
            if why:
                raise SettingsError(f"{label}: {why}")
        if section == "tags" and getattr(new, "merge_prompt", "").strip():
            from literaturescout_pipeline.templates import check

            from .tag_merge import INSTRUCTIONS as merge_instructions

            why = check(new.merge_prompt, merge_instructions)  # type: ignore[attr-defined]
            if why:
                raise SettingsError(f"Tag merge prompt: {why}")
        if section == "email":
            from literaturescout_pipeline.email import EmailSettings

            try:
                EmailSettings.from_mapping(new.model_dump())
            except ValueError as e:
                raise SettingsError(str(e)) from e
        if section == "jobs":
            sched = new.schedule  # type: ignore[attr-defined]
            for job, times in sched.items():
                if job == "digest":
                    raise SettingsError("The digest has no time of its own: it runs after each scheduled Fetch feeds run.")
                if job not in ("fetch", "papernotes", "autocommit"):
                    raise SettingsError(f"unknown job {job!r} in the schedule")
                name = {"fetch": "Fetch feeds", "papernotes": "Paper notes", "autocommit": "Autocommit"}[job]
                for t in times:
                    if not TIME_RE.match(str(t)):
                        raise SettingsError(f"{name}: {t} is not a time. Enter it as 17:00.")

    def _write(self, ov: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(ov, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
        os.replace(tmp, self.path)
