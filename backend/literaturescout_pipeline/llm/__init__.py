"""
Language model access for the pipeline (contracts/llm.md).

    from literaturescout_pipeline.llm import LLMSettings, make_llm
    llm = make_llm(LLMSettings.from_mapping(config["llm"]))
    reply = llm.complete(system, prompt, schema)
    data = parse_json(reply.text, dict)
"""

from __future__ import annotations

from .base import (
    LLM,
    LLMBadResponse,
    LLMError,
    LLMTimeout,
    LLMUnavailable,
    Reply,
    schema_instruction,
    strip_thinking,
)
from .jsonrepair import JSONRepairError, parse_json
from .settings import PRESETS, LLMSettings


def make_llm(settings: LLMSettings, task: str = "scoring", **kwargs) -> LLM:
    """The adapter for the configured mode. `task` picks the model override
    ("scoring" or "notes")."""
    if settings.mode == "cli":
        from .cli_adapter import CliLLM

        return CliLLM(settings, task=task, **kwargs)
    from .http_adapter import HttpLLM

    return HttpLLM(settings, task=task, **kwargs)


__all__ = [
    "LLM",
    "PRESETS",
    "JSONRepairError",
    "LLMBadResponse",
    "LLMError",
    "LLMSettings",
    "LLMTimeout",
    "LLMUnavailable",
    "Reply",
    "make_llm",
    "parse_json",
    "schema_instruction",
    "strip_thinking",
]
