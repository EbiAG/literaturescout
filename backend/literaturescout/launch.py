"""
Start the LiteratureScout server the way the autostart entry and the opener
do: a banner in `launcher.log` next to the config, then uvicorn,
with the server's own output appended to that log. Exits quietly when the
app already answers on its port, so a second start never fights for it.

    python -m literaturescout.launch --config <config.toml> [--port 14242] [--computer NAME]

The config's `[server].port` is the port the server uses; `--port` is only
what the caller expected (the two are logged when they differ). A `stopped`
marker in the app folder (written by Quit, Settings → General) keeps this quiet
until the shortcut, which clears it, is used. Restart and Reset from the
About page come back here: the server stops, the loop serves again. On Windows
the autostart task runs this with `pythonw.exe`, so no console window
exists. The app's structured log is `<app_state>/app.log` as always.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
import urllib.request
from datetime import datetime
from pathlib import Path


def answering(port: int, timeout: float = 2.0) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001 - any failure means "not up"
        return False


def _hostname() -> str:
    return os.environ.get("COMPUTERNAME") or (os.uname().nodename if hasattr(os, "uname") else "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Start the LiteratureScout server (used by the autostart entry and the shortcut).")
    ap.add_argument("--config", type=Path, default=None, help="config file (sets LITERATURESCOUT_APP_CONFIG)")
    ap.add_argument("--port", type=int, default=14242, help="the port the caller expects; the config's [server].port is what the server uses")
    ap.add_argument("--computer", default="", help="run only on this machine (an autostart entry copied to another machine stays quiet)")
    args = ap.parse_args(argv)

    if args.computer and _hostname() != args.computer:
        return 3
    if args.config:
        os.environ["LITERATURESCOUT_APP_CONFIG"] = str(args.config)
        log_dir = args.config.resolve().parent
    else:
        from .config import load_config

        log_dir = load_config().app_state_dir
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "launcher.log"

    os.environ.setdefault("PYTHONUTF8", "1")
    # Under pythonw.exe there is no stdout or stderr at all, so everything, including a
    # config that fails to load, goes to the launcher log from here on.
    old_out, old_err = sys.stdout, sys.stderr
    with log_path.open("a", encoding="utf-8", buffering=1) as log:
        sys.stdout = log  # uvicorn's access and error logs
        sys.stderr = log
        code = 0
        action: str | None = None
        try:
            from .config import load_config
            from .control import STOP_MARKER, serve_loop

            cfg = load_config()
            port = cfg.server.port
            if (cfg.app_state_dir / STOP_MARKER).is_file():
                log.write(f"{datetime.now().isoformat(timespec='seconds')} stopped from the About page; staying quiet until the shortcut is used.\n")
                return 0
            if answering(port):
                log.write(f"{datetime.now().isoformat(timespec='seconds')} app already answering on port {port}; nothing to do.\n")
                return 0
            log.write("\n======================================================\n")
            log.write(f"Starting LiteratureScout at {datetime.now():%Y-%m-%d %H:%M:%S}\n")
            log.write("======================================================\n")
            if args.port != port:
                log.write(f"note: the config says port {port}; the caller expected {args.port}.\n")

            action = serve_loop(lambda m: log.write(f"{datetime.now().isoformat(timespec='seconds')} {m}\n"))
            if action == "quit":
                (load_config().app_state_dir / STOP_MARKER).touch()
                log.write("quit from the About page; the shortcut starts the app again.\n")
            elif action in ("uninstall", "purge"):
                from .install import Installer, plan_for

                Installer(plan_for(load_config()), out=lambda m: log.write(m + "\n")).uninstall(self_hosted=True)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        except Exception as e:  # noqa: BLE001 - the reason belongs in the launcher log
            log.write(f"LiteratureScout stopped with an error: {e!r}\n")
            code = 1
        log.write(f"\nFinished LiteratureScout at {datetime.now():%Y-%m-%d %H:%M:%S} (exit code {code})\n")
    sys.stdout, sys.stderr = old_out, old_err
    if action == "purge":
        # the log is closed now: the whole app folder can go (what cannot be removed stays; nowhere left to report it)
        from .control import wipe

        with contextlib.suppress(Exception):
            app_dir = log_dir
            wipe(app_dir, keep=set())
            app_dir.rmdir()
    return code


if __name__ == "__main__":
    sys.exit(main())
