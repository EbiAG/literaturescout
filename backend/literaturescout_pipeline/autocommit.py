"""
Git autocommit as an optional job. Commits only the pipeline's folders
(digests and notes by default), only on the configured branch, with a
dated message, then pushes. Everything else in the repository is left
as it is, staged or not. Off by default; the user's own vault is never
touched unless they switch it on.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

Log = Callable[[str], None]


class AutocommitError(Exception):
    pass


@dataclass
class AutocommitSettings:
    enabled: bool = False
    repo: str = ""  # repository root; default: the notes folder's repository
    paths: list[str] = field(default_factory=list)  # relative to the repo; default: the digests and notes folders
    branch: str = "main"  # commit only on this branch
    push: bool = True
    remote: str = "origin"
    message_prefix: str = "Auto"
    timeout_seconds: int = 300

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> AutocommitSettings:
        data = dict(data or {})
        if isinstance(data.get("paths"), str):
            data["paths"] = [p.strip() for p in data["paths"].split(",") if p.strip()]
        known = set(cls.__dataclass_fields__)
        return cls(**{k: v for k, v in data.items() if k in known})


def git_available() -> str | None:
    return shutil.which("git")


def repo_root(start: Path, run=None) -> Path | None:
    """The git repository containing `start`, or None."""
    run = run or _run
    r = run(["git", "-C", str(start), "rev-parse", "--show-toplevel"], 30)
    if r.returncode != 0:
        return None
    return Path(r.stdout.strip())


def resolve(settings: AutocommitSettings, notes_dir: Path, digests_dir: Path, run=None) -> tuple[Path, list[str]]:
    """(repo root, paths relative to it) from the settings and the data layout."""
    run = run or _run
    root = Path(settings.repo) if settings.repo else repo_root(notes_dir, run)
    if root is None:
        raise AutocommitError(f"{notes_dir} is not in a git repository.")
    if not (root / ".git").exists():
        raise AutocommitError(f"{root} is not a git repository.")
    if settings.paths:
        return root, list(settings.paths)
    rel = []
    for d in (digests_dir, notes_dir):
        try:
            rel.append(d.resolve().relative_to(root.resolve()).as_posix())
        except ValueError:
            continue
    if not rel:
        raise AutocommitError(f"Neither {digests_dir} nor {notes_dir} is in {root}.")
    return root, rel


def run_autocommit(settings: AutocommitSettings, notes_dir: Path, digests_dir: Path, log: Log = lambda s: None, dry: bool = False, today: date | None = None, run=None) -> dict:
    """One run. Returns a report dict; raises AutocommitError only for setup
    problems (no git, no repo). Log lines follow the launcher log format
    (contracts/logs.md)."""
    run = run or _run
    if not git_available():
        raise AutocommitError("Git is not installed on this computer.")
    root, paths = resolve(settings, notes_dir, digests_dir, run)
    report: dict = {"repo": str(root), "paths": paths, "dry": dry, "committed": False, "pushed": False}

    def git(*args: str, timeout: int = settings.timeout_seconds):
        return run(["git", "-C", str(root), *args], timeout)

    if dry:
        r = git("status", "--short", "-uall", "--", *paths)
        report["status"] = r.stdout.strip()
        log("Would commit:" if r.stdout.strip() else "Nothing to commit.")
        for ln in r.stdout.strip().splitlines():
            log("  " + ln)
        return report

    branch = git("symbolic-ref", "--short", "HEAD").stdout.strip()
    report["branch"] = branch
    if branch != settings.branch:
        log(f"On branch {branch}, not {settings.branch}: nothing committed or pushed.")
        report["error"] = f"on branch {branch}"
        return report

    r = git("-c", "core.safecrlf=false", "add", "-A", "--", *paths)
    if r.returncode != 0:
        log(f"Adding the files failed: {r.stderr.strip()[:200]}")
        report["error"] = "git add failed"
    elif git("diff", "--cached", "--quiet", "--", *paths).returncode == 0:
        log("Nothing new to commit.")
    else:
        def count(filt: str, *pathspec: str) -> int:
            args = ["diff", "--cached", "--name-only"] + ([filt] if filt else []) + ["--", *(pathspec or paths)]
            out = git(*args).stdout
            return len([ln for ln in out.splitlines() if ln.strip()])

        notes_rel = _rel(notes_dir, root)
        digests_rel = _rel(digests_dir, root)
        new = count("--diff-filter=A", f"{notes_rel}/*.md") if notes_rel else 0
        upd = count("--diff-filter=M", f"{notes_rel}/*.md") if notes_rel else 0
        dig = count("--diff-filter=A", digests_rel) if digests_rel else 0
        total = count("")
        day = (today or date.today()).isoformat()
        msg = f"{settings.message_prefix} {day}: {new} new notes, {upd} updated notes, {dig} digests ({total} files)"
        r = git("-c", "core.safecrlf=false", "commit", "-q", "-m", msg, "--", *paths)
        if r.returncode != 0:
            log(f"Commit failed: {(r.stderr or r.stdout).strip()[:200]}")
            report["error"] = "git commit failed"
        else:
            log(f"Committed: {msg}")
            report.update(committed=True, message=msg)

    if settings.push:
        r = git("push", "-q", settings.remote, settings.branch)
        if r.returncode != 0:
            log("Push failed: the commits stay on this computer and go out with the next push.")
            report["push_error"] = (r.stderr or r.stdout).strip()[:300]
        else:
            log(f"Pushed to {settings.remote}/{settings.branch}.")
            report["pushed"] = True
    return report


def _rel(d: Path, root: Path) -> str:
    try:
        return d.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return ""


def _run(args: list[str], timeout: int) -> subprocess.CompletedProcess:
    # CREATE_NO_WINDOW: the app runs without a console (pythonw), and git would otherwise open one
    return subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
