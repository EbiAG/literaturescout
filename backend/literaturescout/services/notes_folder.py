"""
Settings → Notes folder: where the notes and digests live, and moving them.

One folder holds both, as two subfolders: the app's own (`<app_state>/data`,
fixed names `notes` and `digests`) or an external folder with names the user
picks. A change is checked first (`check`), then applied (`apply`):

- refused while a job runs; new runs are held until the app restarts;
- note and feed-list edits are refused meanwhile (`MOVING`);
- with `move`, each subfolder is copied, the file counts compared, and only
  then are the old copies removed; a failed copy removes the partial copy
  and changes nothing;
- the feed list and the seen list of an older install (inside the digests
  subfolder) are copied into the app's own folder first and stay there;
- the new folders go to settings.json (`folders`), and the app restarts.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from ..config import Config, Folders

log = logging.getLogger(__name__)

MOVING = threading.Event()  # set while files are copied: note and feed-list writes are refused
LISTS = ("rss_feeds_list.txt", "seen_papers.json")  # the feed list and the seen list


class FolderError(ValueError):
    """A change that cannot be made; the message is for the user."""


@dataclass
class Part:
    """One subfolder (notes or digests): where it is, where it would go."""

    what: str  # "notes" | "digests"
    old: Path
    new: Path
    files: int  # files under `old` now
    new_files: int  # files already under `new`

    @property
    def changes(self) -> bool:
        return _norm(self.old) != _norm(self.new)


@dataclass
class FolderPlan:
    folders: Folders  # the new [folders] values
    parts: list[Part]
    move: bool
    problems: list[str] = field(default_factory=list)
    lists_to_app: bool = False  # an older install's feed list and seen list go to the app's own folder

    @property
    def changes(self) -> bool:
        return any(p.changes for p in self.parts) or self.lists_to_app

    def summary(self) -> dict:
        return {
            "changes": self.changes,
            "move": self.move,
            "problems": self.problems,
            "folder": str(self.folders.path) if self.folders.path else None,
            "parts": [
                {"what": p.what, "old": str(p.old), "new": str(p.new), "files": p.files, "new_files": p.new_files, "changes": p.changes}
                for p in self.parts
            ],
            "lists_to_app": self.lists_to_app,
        }


def _norm(p: Path) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def _inside(child: Path, parent: Path) -> bool:
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def _count(d: Path) -> int:
    if not d.is_dir():
        return 0
    return sum(len(files) for _r, _d, files in os.walk(d))


def _writable(target: Path) -> bool:
    """The folder, or the nearest parent that exists, can be written to."""
    p = target
    while not p.exists():
        if p.parent == p:
            return False
        p = p.parent
    return p.is_dir() and os.access(p, os.W_OK)


def check(config: Config, path: str | None, notes: str = "Papers", digests: str = "Digests", move: bool = True) -> FolderPlan:
    """What a change would do, and why it cannot be made (`problems`). Touches nothing."""
    problems: list[str] = []
    raw = (path or "").strip()
    folder: Path | None = None
    if raw:
        folder = Path(os.path.expanduser(raw))
        if not folder.is_absolute():
            problems.append("Enter the full path of the folder, for example D:\\Notes or /home/me/Notes.")
    try:
        new = Folders(path=folder, notes=notes, digests=digests)
    except ValidationError as e:
        raise FolderError(e.errors()[0]["msg"].removeprefix("Value error, ")) from e  # config.Folders: a whole sentence
    if folder is not None and new.notes.lower() == new.digests.lower():
        problems.append("The notes and the digests need two different subfolders.")

    if folder is None:
        targets = {"notes": config.data_dir / "notes", "digests": config.data_dir / "digests"}
    else:
        targets = {"notes": folder / new.notes, "digests": folder / new.digests}
    parts = [
        Part("notes", config.notes_dir, targets["notes"], _count(config.notes_dir), _count(targets["notes"])),
        Part("digests", config.digests_dir, targets["digests"], _count(config.digests_dir), _count(targets["digests"])),
    ]

    if folder is not None and folder.is_absolute():
        for own in (config.app_state_dir, config.local_dir):
            if _inside(folder, own) or _inside(own, folder):
                problems.append(f"Choose a folder outside the app's own folder ({own}).")
                break
        if not _writable(folder):
            problems.append(f"{folder} cannot be created or written to.")
    for p in parts:
        if not p.changes:
            continue
        if _inside(p.new, p.old) or _inside(p.old, p.new):
            problems.append(f"The new {p.what} folder cannot be inside the current one, or the other way round.")
        elif move and p.new_files:
            problems.append(
                f"{p.new} already holds {p.new_files} file{'s' if p.new_files != 1 else ''}. "
                "Choose an empty folder, or switch off moving to use what is there."
            )

    lists_to_app = config.external and config.folders.lists_in_digests and (folder is None or any(p.changes for p in parts))
    if lists_to_app:  # they go to the app's own folder, not with the digests
        parts[1].files -= sum(1 for n in LISTS if (config.digests_dir / n).is_file())
    plan = FolderPlan(folders=new, parts=parts, move=move, problems=problems, lists_to_app=bool(lists_to_app))
    if not plan.changes and not problems:
        plan.problems.append("This is where the notes and digests are now.")
    return plan


def apply(config: Config, plan: FolderPlan, runner=None) -> list[str]:
    """Copy (when moving), verify, remove the old copies, store the setting.
    Returns notes for the user (old copies that could not be removed).
    The caller holds the jobs (`runner.hold`) and restarts the app afterwards."""
    if plan.problems:
        raise FolderError(plan.problems[0])
    notes_out: list[str] = []
    MOVING.set()
    try:
        if plan.lists_to_app:
            dest = config.data_dir / "feeds"
            dest.mkdir(parents=True, exist_ok=True)
            for name in LISTS:
                src = config.digests_dir / name
                if src.is_file() and not (dest / name).exists():
                    shutil.copy2(src, dest / name)
        moved: list[Part] = []
        if plan.move:
            for p in plan.parts:
                if not p.changes or not p.old.is_dir():
                    continue
                skip = LISTS if (plan.lists_to_app and p.what == "digests") else ()
                expected = p.files  # without the lists when they go to the app's own folder (check)
                try:
                    shutil.copytree(p.old, p.new, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*skip) if skip else None)
                    got = _count(p.new)
                    if got != expected:
                        raise OSError(f"copied {got} of {expected} files")
                except OSError as e:
                    for done in [*moved, p]:
                        shutil.rmtree(done.new, ignore_errors=True)  # the destinations were empty: only our copies go
                    raise FolderError(f"Copying the {p.what} to {p.new} failed ({e}). Nothing was changed.") from e
                moved.append(p)
        for p in moved:
            try:
                shutil.rmtree(p.old)
            except OSError as e:
                log.warning("notes folder: could not remove %s: %s", p.old, e)
                notes_out.append(f"The old {p.what} folder {p.old} could not be removed completely; the copy at {p.new} is complete.")
        for p in plan.parts:
            p.new.mkdir(parents=True, exist_ok=True)
        from .settings_store import SettingsStore

        values = plan.folders.model_dump(mode="json")
        values["lists_in_digests"] = False  # a change always leaves the lists in the app's own folder (copied above when needed)
        SettingsStore(config).store_raw("folders", values)
        log.info("notes folder changed: %s (moved: %s)", plan.folders.path or "in the app", ", ".join(p.what for p in moved) or "nothing")
    finally:
        MOVING.clear()
    return notes_out
