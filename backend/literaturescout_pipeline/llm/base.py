"""
The one interface the pipeline uses to reach a language model
(contracts/llm.md).

Three ways people reach a model, two adapters, one protocol:

- local server (Ollama, LM Studio, llama.cpp, vLLM) and cloud API key
  providers both speak OpenAI-compatible HTTP -> `http_adapter.HttpLLM`;
- a vendor's command-line tool run headless with the user's own login
  (`claude -p`, `codex exec`, `gemini -p`) -> `cli_adapter.CliLLM`.

The scout and the note writer only ever call `complete()`.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


class LLMError(Exception):
    """The model could not be used; the message is safe to show in the app."""


class LLMUnavailable(LLMError):
    """No server / no command / no login: nothing was sent."""


class LLMBadResponse(LLMError):
    """The model answered, but not in a form the caller can use."""


class LLMTimeout(LLMBadResponse):
    """No answer within the time limit (a model pushed onto the CPU, a huge batch):
    the caller may try again with less."""


@dataclass
class Reply:
    text: str
    model: str
    seconds: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    # "schema" when the server enforced the JSON schema, "prompt" when the
    # schema was only described in the prompt, "" when no schema was asked for.
    json_enforced: str = ""
    raw: Any = field(default=None, repr=False)


@runtime_checkable
class LLM(Protocol):
    """What every adapter provides."""

    label: str  # human-readable: "llama3.2:1b via Ollama (local)"; printed on digests
    model: str

    def complete(self, system: str, prompt: str, schema: dict | None = None, max_tokens: int | None = None) -> Reply:
        """One turn: system instructions, the user prompt, an optional JSON
        schema the answer must follow. Returns the raw text; callers parse
        it with `jsonrepair.parse_json` when a schema was given.
        `max_tokens`: the longest answer, so a model that runs on stops
        (local servers only; the cloud and the CLI tools set their own)."""
        ...

    def list_models(self) -> list[str]:
        """Model names the backend offers (may be empty when it cannot tell)."""
        ...


# ---------------------------------------------------------------- helpers --
def schema_instruction(schema: dict) -> str:
    """Prompt text that stands in for a server-side schema."""
    return (
        "Answer with one JSON value and nothing else: no prose before or after, "
        "no Markdown code fence. The JSON must match this JSON Schema exactly:\n"
        + json.dumps(schema, indent=1, ensure_ascii=False)
    )


THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


def strip_thinking(text: str) -> str:
    """Reasoning models (Qwen3, DeepSeek-R1) may prefix `<think>...</think>`."""
    return THINK_RE.sub("", text or "").strip()
