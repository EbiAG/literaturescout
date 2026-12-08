"""
A vendor's command-line tool run headless with the user's own login
("Cloud, subscription"): `claude -p`, `codex exec`, `gemini -p`, or any
command the user describes with a template.

The prompt goes in on stdin (Windows command lines stop at 32k characters;
a scout batch is longer), the answer is read from stdout, and the schema is
described in the prompt because no CLI enforces one. Each call pays the
tool's cold start (several seconds); the vendor's terms govern automated
use of a plan login, which is why this mode is optional.

Template placeholders: {model}, {system}. A template that contains
{prompt} gets the prompt as an argument instead of on stdin; a template
without {system} gets the system text prepended to the prompt.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time

from .base import (
    LLMBadResponse,
    LLMTimeout,
    LLMUnavailable,
    Reply,
    schema_instruction,
    strip_thinking,
)
from .settings import CLI_NAMES, LLMSettings

# Checked against `claude --help` 2.1.x and `gemini --help` (2026-11-08);
# the codex template follows its documentation and is untested.
TEMPLATES: dict[str, list[str]] = {
    # --tools "": no tool calls, text in, text out; --system-prompt replaces
    # Claude Code's own instructions with ours. `--bare` (no hooks, plugins,
    # memory: a faster cold start) is added only when CLAUDE_CODE_OAUTH_TOKEN is
    # set, because with --bare the CLI does not look up the interactive login
    # (checked 2026-11-08: "Not logged in" with it, a reply without).
    "claude": [
        "claude", "-p", "--output-format", "text", "--no-session-persistence",
        "--tools", "", "--model", "{model}", "--system-prompt", "{system}",
    ],
    # codex exec reads the prompt from stdin when it is "-"; the final message
    # goes to stdout, progress to stderr.
    "codex": ["codex", "exec", "--model", "{model}", "--skip-git-repo-check", "-"],
    # -p is appended to stdin, so the system text goes first on stdin (no
    # system flag) and -p carries a one-line reminder.
    "gemini": ["gemini", "-m", "{model}", "-o", "text", "-p", "Answer the request above."],
}

MODEL_LISTS: dict[str, list[str]] = {
    "claude": ["sonnet", "opus", "haiku"],
    "codex": ["gpt-5-codex", "gpt-5", "o4-mini"],
    "gemini": ["gemini-2.5-pro", "gemini-2.5-flash"],
}


class CliLLM:
    def __init__(self, settings: LLMSettings, task: str = "scoring", run=None, env: dict | None = None):
        """`run` replaces subprocess.run in tests."""
        self.settings = settings
        self.model = settings.model_for(task)
        self.template = list(settings.cli_template) if settings.command == "custom" else list(TEMPLATES[settings.command])
        if settings.command == "claude" and (env or os.environ).get("CLAUDE_CODE_OAUTH_TOKEN"):
            self.template.insert(2, "--bare")
        if not any(a.strip() for a in self.template):
            raise LLMUnavailable("Enter a command template first.")
        self._run = run or subprocess.run
        self._env = env
        self.tool = CLI_NAMES.get(settings.command) or self.template[0]  # the tool's own name, for the messages
        self.label = f"{self.model} via {self.template[0]} CLI (your login)"

    @property
    def executable(self) -> str | None:
        """The resolved command (PATHEXT-aware on Windows: claude.exe, gemini.cmd)."""
        return shutil.which(self.template[0])

    def complete(self, system: str, prompt: str, schema: dict | None = None, max_tokens: int | None = None) -> Reply:  # max_tokens: the CLI tools set their own
        exe = self.executable
        if exe is None:
            raise LLMUnavailable(f"{self.tool} is not installed on this computer: install it and sign in.")
        if schema is not None:
            prompt = f"{prompt}\n\n{schema_instruction(schema)}"
        has_system_slot = any("{system}" in a for a in self.template)
        has_prompt_slot = any("{prompt}" in a for a in self.template)
        stdin_text = prompt if has_system_slot else f"{system}\n\n{prompt}" if system else prompt
        args = [exe, *(_fill(a, self.model, system, prompt) for a in self.template[1:])]
        t0 = time.monotonic()
        try:
            r = self._run(
                args,
                input=None if has_prompt_slot else stdin_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.settings.timeout_seconds,
                env=self._env or _clean_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),  # the app has no console (pythonw)
            )
        except subprocess.TimeoutExpired as e:
            raise LLMTimeout(f"{self.tool} gave no answer within {self.settings.timeout_seconds} s.") from e
        except OSError as e:
            raise LLMUnavailable(f"Could not start {self.tool}: {e}") from e
        if r.returncode != 0:
            err = (r.stderr or r.stdout or "").strip().splitlines()
            tail = " | ".join(err[-3:])[:400] if err else "no output"
            raise LLMBadResponse(f"{self.tool} failed ({r.returncode}): {tail}")
        text = strip_thinking(r.stdout or "")
        if not text.strip():
            raise LLMBadResponse(f"{self.tool} gave an empty answer.")
        return Reply(
            text=text,
            model=self.model,
            seconds=round(time.monotonic() - t0, 2),
            json_enforced="prompt" if schema is not None else "",
            raw={"returncode": r.returncode, "stderr": (r.stderr or "")[-2000:]},
        )

    def list_models(self) -> list[str]:
        return list(MODEL_LISTS.get(self.settings.command, []))


def _fill(arg: str, model: str, system: str, prompt: str) -> str:
    return arg.replace("{model}", model).replace("{system}", system).replace("{prompt}", prompt)


def _clean_env() -> dict[str, str]:
    """The user's environment, with the Anthropic API key removed: with it
    set, the Claude CLI bills the API instead of using the plan login."""
    env = dict(os.environ)
    env.pop("ANTHROPIC_API_KEY", None)
    return env
