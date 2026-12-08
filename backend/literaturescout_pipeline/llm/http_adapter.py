"""
OpenAI-compatible chat completions over HTTP: local servers (Ollama, LM
Studio, llama.cpp, vLLM) and cloud providers (OpenRouter, Anthropic's
compatibility endpoint, Mistral, DeepSeek, Groq, Gemini, OpenAI) are the same
adapter with a different base URL and, for the cloud, a key.

JSON: `json_mode = "schema"` sends `response_format = {type: json_schema,
strict: true}`; `"prompt"` describes the schema in the prompt instead;
`"auto"` tries the schema first and, when the server rejects
`response_format` (HTTP 400 naming it), falls back to the prompt for the rest
of the adapter's life. Either way the caller runs the answer through
`jsonrepair.parse_json`.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from .base import (
    LLMBadResponse,
    LLMError,
    LLMTimeout,
    LLMUnavailable,
    Reply,
    schema_instruction,
    strip_thinking,
)
from .keys import redact, resolve_key
from .settings import LLMSettings, server_name


class HttpLLM:
    def __init__(self, settings: LLMSettings, task: str = "scoring", http: Any = None, key: str | None = None):
        """`http` is a requests-like object with .post/.get (injected in tests)."""
        self.settings = settings
        self.model = settings.model_for(task)
        self.task = task
        self.base_url = settings.base_url
        self._http = http
        self._key = key if key is not None else (resolve_key(settings.api_key_env, settings.provider) if settings.needs_key else None)
        self._schema_ok: bool | None = None if settings.json_mode == "auto" else settings.json_mode == "schema"
        self.server = server_name(settings.provider)  # the proper name, for the label and the messages
        self.label = f"{self.model} via {self.server} ({'local' if settings.mode == 'local' else 'API'})"

    # ---------------------------------------------------------------- http --
    @property
    def http(self):
        if self._http is None:
            import requests

            self._http = requests.Session()
        return self._http

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json", "Accept": "application/json"}
        if self._key:
            h["Authorization"] = f"Bearer {self._key}"
        if "openrouter.ai" in self.base_url:
            h["HTTP-Referer"] = "https://github.com/EbiAG/literaturescout"
            h["X-Title"] = "LiteratureScout"
        return h

    def _post(self, path: str, body: dict) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            r = self.http.post(url, headers=self._headers(), data=json.dumps(body), timeout=self.settings.timeout_seconds)
        except Exception as e:
            if _is_timeout(e):
                raise LLMTimeout(f"No answer from {self.base_url} within {self.settings.timeout_seconds} s.") from e
            raise LLMUnavailable(f"Could not reach {self.base_url}: {redact(_short(e), self._key)}. Is the server running?") from e
        return r

    # ------------------------------------------------------------ protocol --
    def complete(self, system: str, prompt: str, schema: dict | None = None, max_tokens: int | None = None) -> Reply:
        if self.settings.needs_key and not self._key:
            raise LLMUnavailable(f"No API key for {self.server}: store one above or set {self.settings.api_key_env}.")
        use_schema = schema is not None and self._schema_ok is not False
        body = self._body(system, prompt, schema, use_schema, max_tokens)
        t0 = time.monotonic()
        r = self._post("chat/completions", body)
        if r.status_code == 400 and use_schema and self._schema_ok is None and _mentions_format(r):
            # the server does not take response_format: say so in the prompt instead
            self._schema_ok = False
            body = self._body(system, prompt, schema, False, max_tokens)
            r = self._post("chat/completions", body)
            use_schema = False
        elif r.status_code == 200 and use_schema and self._schema_ok is None:
            self._schema_ok = True
        if r.status_code != 200:
            raise LLMError(f"{self.server} failed ({r.status_code}): {redact(_body_text(r), self._key)}")
        try:
            data = r.json()
            choice = data["choices"][0]
            msg = choice.get("message") or {}
            text = msg.get("content")
            if text is None and isinstance(msg.get("refusal"), str):
                raise LLMBadResponse(f"The language model refused: {msg['refusal'][:200]}")
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise LLMBadResponse(f"Unexpected answer from {self.server}: {redact(_body_text(r), self._key)[:300]}") from e
        usage = data.get("usage") or {}
        return Reply(
            text=strip_thinking(text or ""),
            model=data.get("model") or self.model,
            seconds=round(time.monotonic() - t0, 2),
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            json_enforced=("schema" if use_schema else "prompt") if schema is not None else "",
            raw=data,
        )

    def _body(self, system: str, prompt: str, schema: dict | None, use_schema: bool, max_tokens: int | None = None) -> dict:
        user = prompt if (schema is None or use_schema) else f"{prompt}\n\n{schema_instruction(schema)}"
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": user})
        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": self.settings.temperature, "stream": False}
        if self.task == "scoring" and _is_ollama(self.base_url, self.server):
            # no thinking for the digest's screening: a score and a sentence per paper need none, and
            # Qwen3's thinking more than doubles the time per batch (on a CPU, past the time-out).
            # Ollama takes "none" from models that cannot think too; a note keeps the model's default
            body["reasoning_effort"] = "none"
        if max_tokens and self.settings.mode == "local":
            # a local model that repeats itself at temperature 0 otherwise runs until the server's own limit
            # (Ollama: 10 minutes), and holds the server from every other call meanwhile. Cloud APIs are left
            # alone: some reject max_tokens, and on reasoning models it would count the thinking too
            body["max_tokens"] = max_tokens
        if use_schema and schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema.get("title", "answer"), "strict": True, "schema": schema},
            }
        return body

    def list_models(self) -> list[str]:
        url = f"{self.base_url}/models"
        try:
            r = self.http.get(url, headers=self._headers(), timeout=min(self.settings.timeout_seconds, 30))
        except Exception as e:
            raise LLMUnavailable(f"Could not reach {self.base_url}: {redact(_short(e), self._key)}. Is the server running?") from e
        if r.status_code != 200:
            raise LLMError(f"{self.server} failed ({r.status_code}) for /models")
        try:
            data = r.json().get("data") or []
            return sorted(str(m.get("id")) for m in data if m.get("id"))
        except (AttributeError, ValueError):
            return []


# ----------------------------------------------------------------- helpers --
def _is_ollama(base_url: str, server: str) -> bool:
    """Ollama on this computer, or on another one at its usual port (a lab server)."""
    from urllib.parse import urlparse

    return server == "Ollama" or urlparse(base_url).port == 11434


def _is_timeout(e: Exception) -> bool:
    """A read time-out: the server took the request and did not answer in time
    (requests' ReadTimeout / Timeout, the socket's TimeoutError). A connect
    time-out means nobody answered the connection: the server is not there."""
    name = type(e).__name__.lower()
    if "connect" in name:
        return False
    return isinstance(e, TimeoutError) or "timeout" in name


def _short(e: Exception) -> str:
    return str(e).splitlines()[0][:200] if str(e) else type(e).__name__


def _body_text(r) -> str:
    try:
        return (r.text or "")[:300]
    except Exception:  # noqa: BLE001
        return ""


def _mentions_format(r) -> bool:
    t = _body_text(r).lower()
    return "response_format" in t or "json_schema" in t or "structured" in t or "format" in t


PostFn = Callable[..., Any]
