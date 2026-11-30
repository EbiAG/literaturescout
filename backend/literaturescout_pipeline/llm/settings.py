"""
The `[llm]` configuration block as a plain object.

The app's pydantic config and the command line both build one of these; the
adapters never read files or environment variables other than the API key
named in `api_key_env`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

MODES = ("local", "api", "cli")
JSON_MODES = ("auto", "schema", "prompt")
CLI_COMMANDS = ("claude", "codex", "gemini", "custom")

# Presets the Settings page offers; base_url and a sensible default model.
PRESETS: dict[str, dict[str, str]] = {
    "ollama": {"mode": "local", "base_url": "http://localhost:11434/v1", "model": "qwen3:14b"},
    "lmstudio": {"mode": "local", "base_url": "http://localhost:1234/v1", "model": ""},
    "llamacpp": {"mode": "local", "base_url": "http://localhost:8080/v1", "model": ""},
    "openrouter": {"mode": "api", "base_url": "https://openrouter.ai/api/v1", "model": "anthropic/claude-sonnet-4.5"},
    "anthropic": {"mode": "api", "base_url": "https://api.anthropic.com/v1", "model": "claude-sonnet-4-5"},
    "openai": {"mode": "api", "base_url": "https://api.openai.com/v1", "model": "gpt-4o-mini"},
    "mistral": {"mode": "api", "base_url": "https://api.mistral.ai/v1", "model": "mistral-small-latest"},
    "deepseek": {"mode": "api", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    "groq": {"mode": "api", "base_url": "https://api.groq.com/openai/v1", "model": "llama-3.3-70b-versatile"},
    "gemini": {"mode": "api", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-2.5-flash"},
}

# Proper names for the presets here and in embeddings/settings.py: the pages and the messages say these
NAMES: dict[str, str] = {
    "ollama": "Ollama",
    "lmstudio": "LM Studio",
    "llamacpp": "llama.cpp",
    "openrouter": "OpenRouter",
    "anthropic": "Anthropic",
    "openai": "OpenAI",
    "mistral": "Mistral",
    "deepseek": "DeepSeek",
    "groq": "Groq",
    "gemini": "Gemini",
    "voyage": "Voyage AI",
}

# The command-line tools by their own names
CLI_NAMES: dict[str, str] = {"claude": "Claude Code", "codex": "Codex", "gemini": "Gemini CLI"}


def server_name(host: str) -> str:
    """A server's proper name from its host ("api.openai.com" is OpenAI,
    "localhost:11434" Ollama); an unknown host is returned as it is."""
    from ..embeddings.settings import PRESETS as EMBED_PRESETS

    h = host.lower()
    for presets in (PRESETS, EMBED_PRESETS):
        for key, p in presets.items():
            known = urlparse(p["base_url"]).netloc.lower()
            if h in (known, known.replace("localhost", "127.0.0.1")):
                return NAMES.get(key, key)
    return host


@dataclass
class LLMSettings:
    mode: str = "local"  # local | api | cli

    # local / api: OpenAI-compatible HTTP
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen3:14b"
    api_key_env: str = "LITERATURESCOUT_LLM_KEY"  # api mode: env var holding the key
    json_mode: str = "auto"  # auto | schema | prompt
    temperature: float = 0.0

    # cli: the vendor's command-line tool with the user's login
    command: str = "claude"  # claude | codex | gemini | custom
    cli_model: str = "sonnet"
    cli_template: list[str] = field(default_factory=list)  # custom only; see cli_adapter.TEMPLATES

    # both
    scoring_model: str = ""  # optional: another model for the digest's screening (Model for the digest)
    context_tokens: int = 32000  # usable window; sets scout batch sizes
    timeout_seconds: int = 600

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError(f"llm.mode must be one of {MODES}, not {self.mode!r}")
        if self.json_mode not in JSON_MODES:
            raise ValueError(f"llm.json_mode must be one of {JSON_MODES}, not {self.json_mode!r}")
        if self.command not in CLI_COMMANDS:
            raise ValueError(f"llm.command must be one of {CLI_COMMANDS}, not {self.command!r}")
        self.base_url = self.base_url.rstrip("/")

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> LLMSettings:
        """From the `[llm]` TOML table; unknown keys are ignored."""
        data = dict(data or {})
        data.update(notes_model_moved(data) or {})
        if "preset" in data:
            preset = PRESETS.get(str(data.pop("preset")).lower(), {})
            for k, v in preset.items():
                data.setdefault(k, v)
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})

    @property
    def provider(self) -> str:
        """Short id for the credential-store entry and labels: the host of
        base_url ("openrouter.ai", "localhost:11434") or the CLI command."""
        if self.mode == "cli":
            return self.command
        return urlparse(self.base_url).netloc or self.base_url

    @property
    def needs_key(self) -> bool:
        return self.mode == "api"

    def model_for(self, task: str) -> str:
        """'scoring': the digest's model if set, else the mode's model; any other task: the mode's model."""
        override = self.scoring_model if task == "scoring" else ""
        return override or (self.cli_model if self.mode == "cli" else self.model)


def notes_model_moved(data: dict[str, Any]) -> dict[str, Any] | None:
    """Before 2026-11-29 an `[llm]` table could name a model for notes (`notes_model`)
    beside one for screening. There is one optional override now, for the digest: the
    notes model becomes the model, and the old model screens the digest unless a
    screening model was set. The changed keys (`notes_model` emptied), or None."""
    notes = str(data.get("notes_model") or "").strip()
    if not notes:
        return None
    key = "cli_model" if data.get("mode") == "cli" else "model"
    old = str(data.get(key) or LLMSettings.__dataclass_fields__[key].default).strip()
    out: dict[str, Any] = {"notes_model": "", key: notes}
    if not str(data.get("scoring_model") or "").strip() and old != notes:
        out["scoring_model"] = old
    return out
