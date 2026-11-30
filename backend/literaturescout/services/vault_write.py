"""
The only function that writes the feed list (which an older install keeps in its notes folder).

It refuses every path except the configured feed list, and writes atomically: temp file next to the
target, then `os.replace` retried for OneDrive / Obsidian locks (same loop
as the pipeline's `vault_notes.replace`).
"""

from __future__ import annotations

import os
import time
from pathlib import Path

from ..config import Config


class WriteRefused(PermissionError):
    pass


def replace_retry(tmp: Path, target: Path, tries: int = 20, pause: float = 0.5) -> None:
    for i in range(tries):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(pause)


def vault_write(config: Config, path: Path, data: bytes) -> None:
    allowed = config.feed_list_path
    allowed.parent.mkdir(parents=True, exist_ok=True)
    if Path(os.path.normcase(str(path.resolve()))) != Path(os.path.normcase(str(allowed.resolve()))):
        raise WriteRefused(f"refusing to write {path}: only the feed list may be written")
    from .notes_folder import MOVING

    if MOVING.is_set():
        raise WriteRefused("The notes folder is being moved. Try again once the app has restarted.")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    replace_retry(tmp, path)
