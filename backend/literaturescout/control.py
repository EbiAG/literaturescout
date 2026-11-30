"""
Restart, Quit, Reset and Uninstall from Settings → General (Control).

The server never kills itself from a request. A request only records the
wanted action and asks uvicorn to stop; the process that started the server
(`launch.py`, or `main.run` under Docker) then acts once the server is down
and no file is open: serve again (restart), wipe the app folder and serve
again (reset), write the stop marker and exit (quit), or remove the
autostart entry and the shortcuts (uninstall; with purge, the app folder too)
and exit. Everything the app wrote lives under the app folder; a vault is
never touched. Nothing here runs outside the launcher, so a dev server
(`uvicorn --reload`) answers 409 to these actions.
"""

from __future__ import annotations

import logging
import os
import platform
import shutil
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

ACTIONS = ("restart", "quit", "reset", "uninstall", "purge")
STOP_MARKER = "stopped"  # in the app folder: the launcher stays quiet until the shortcut clears it
KEEP_ON_RESET = {"config.toml", "launcher.log", STOP_MARKER}


class Control:
    """Held on `app.state.control` by the launcher's serve loop."""

    def __init__(self, server, delay: float = 0.6):
        self.server = server  # uvicorn.Server: `should_exit` ends `server.run()`
        self.delay = delay  # the response goes out first
        self.action: str | None = None

    def request(self, action: str) -> None:
        if action not in ACTIONS:
            raise ValueError(f"unknown action {action!r}")
        self.action = action
        threading.Timer(self.delay, self._stop).start()

    def _stop(self) -> None:
        self.server.should_exit = True


def close_app_log() -> None:
    """The app log's file handler, so the file can go on a reset or purge (Windows keeps an open file)."""
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_literaturescout_log", False):
            root.removeHandler(h)
            h.close()


def wipe(app_dir: Path, keep: set[str] = KEEP_ON_RESET, spare: Path | None = None) -> list[str]:
    """Delete everything under the app folder except `keep` (by name, at the top)
    and anything that holds `spare` (the external notes folder, were it ever inside). Returns what
    could not be removed."""
    close_app_log()
    left: list[str] = []
    if not app_dir.is_dir():
        return left
    spare = spare.resolve() if spare else None
    for entry in sorted(app_dir.iterdir()):
        if entry.name in keep:
            continue
        if spare is not None and (spare == entry.resolve() or spare.is_relative_to(entry.resolve())):
            left.append(f"{entry} (holds the notes folder)")
            continue
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        except OSError as e:
            left.append(f"{entry}: {e}")
    return left


def installed(system: str | None = None, instance: str = "") -> bool:
    """Whether this install's autostart entry or launcher exists on this computer (Uninstall is offered only then)."""
    from .names import names

    n = names(instance)
    system = system or platform.system()
    try:
        if system == "Windows":
            r = subprocess.run(["schtasks", "/Query", "/TN", n.task], capture_output=True, text=True, check=False)
            return r.returncode == 0
        if system == "Darwin":
            return (Path.home() / "Library" / "LaunchAgents" / f"{n.agent}.plist").is_file() or (Path.home() / "Applications" / f"{n.app}.app").is_dir()
        cfg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
        return (cfg / "systemd" / "user" / n.unit).is_file() or (data / "applications" / f"{n.desktop}.desktop").is_file()
    except OSError:
        return False


def serve_loop(say: Callable[[str], None], serve: Callable[[], str | None] | None = None) -> str | None:
    """Serve until the action is final. `serve` runs one server until it stops and
    returns the action asked for (None when a signal stopped it). A restart
    serves again; a reset wipes the app folder, then serves again. Returns the
    final action: None, quit, uninstall or purge."""
    if serve is None:
        from .main import serve as serve_once

        serve = serve_once
    while True:
        action = serve()
        if action == "restart":
            say("restart requested; starting again")
            continue
        if action == "reset":
            from .config import load_config

            cfg = load_config()
            left = wipe(cfg.app_state_dir, spare=cfg.folder)
            say(f"reset: everything under {cfg.app_state_dir} deleted" + (f"; left: {', '.join(left)}" if left else "") + "; starting again empty")
            continue
        return action
