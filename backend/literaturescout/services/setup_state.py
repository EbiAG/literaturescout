"""What the app remembers about its own setup, in `<app folder>/setup.json`:
whether the welcome was answered, and which language model settings last
passed a test (so Home ticks the model only once it has answered)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from literaturescout_pipeline.llm.settings import LLMSettings

from ..config import Config

log = logging.getLogger(__name__)
FILE = "setup.json"


def _path(config: Config) -> Path:
    return config.app_state_dir / FILE


def read(config: Config) -> dict[str, Any]:
    try:
        data = json.loads(_path(config).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def update(config: Config, **changes: Any) -> dict[str, Any]:
    data = {**read(config), **changes}
    p = _path(config)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
        tmp.replace(p)
    except OSError as e:  # the welcome shows again; nothing else depends on it
        log.warning("could not write %s: %s", p, e)
    return data


def llm_fingerprint(s: LLMSettings) -> str:
    """The settings that decide which model answers: a change to any of them needs a new test."""
    if s.mode == "cli":
        return json.dumps(["cli", s.command, s.cli_model, s.cli_template])
    return json.dumps([s.mode, s.base_url, s.model])
