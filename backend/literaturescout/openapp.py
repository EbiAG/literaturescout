"""
Open LiteratureScout in the browser, starting the server first when it is
not running. This is what the LiteratureScout shortcut, the
`.app` bundle and the `.desktop` entry run.

    python -m literaturescout.openapp --config <config.toml> [--port 14242] [--no-browser]

The server is started through the autostart entry when one exists (Task
Scheduler task, LaunchAgent, systemd user service), so the system owns the
process; otherwise `literaturescout.launch` is spawned detached, with no
console. Nothing stays open afterwards.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import platform
import shutil
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from .launch import answering
from .names import Names, names

TASK_NAME = names().task


def spawn_detached(cmd: list[str], cwd: Path | None = None) -> None:
    kw: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True}
    if cwd:
        kw["cwd"] = str(cwd)
    if platform.system() == "Windows":
        kw["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
    else:
        kw["start_new_session"] = True
    subprocess.Popen(cmd, **kw)  # our own interpreter and module


def start_server(config: Path | None, port: int, task_name: str | None = None, n: Names | None = None) -> str:
    """Start through the system's autostart entry when there is one, else detached. Returns how.
    `n` is this install's names (a second install has its own)."""
    n = n or names()
    task_name = task_name or n.task
    system = platform.system()
    try:
        if system == "Windows":
            r = subprocess.run(["schtasks", "/Query", "/TN", task_name], capture_output=True, text=True, check=False)
            if r.returncode == 0:
                subprocess.run(["schtasks", "/Run", "/TN", task_name], capture_output=True, text=True, check=False)
                return f"task '{task_name}'"
        elif system == "Darwin":
            plist = Path.home() / "Library" / "LaunchAgents" / f"{n.agent}.plist"
            if plist.is_file():
                subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{n.agent}"], capture_output=True, text=True, check=False)
                return f"launch agent {n.agent}"
        else:
            unit = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user" / n.unit
            if unit.is_file():
                subprocess.run(["systemctl", "--user", "start", n.unit], capture_output=True, text=True, check=False)
                return f"systemd user service {n.unit}"
    except OSError:
        pass
    python = Path(sys.executable)
    if system == "Windows":
        pythonw = python.with_name("pythonw.exe")
        if pythonw.is_file():
            python = pythonw
    cmd = [str(python), "-m", "literaturescout.launch", "--port", str(port)]
    if config:
        cmd += ["--config", str(config)]
    spawn_detached(cmd, cwd=Path(__file__).resolve().parents[1])
    return "detached launcher"


# ---- the default browser -----------------------------------------------------
# The app opens in the user's default browser and nowhere else, so that every link
# inside it (DOI, PubMed, Zotero) opens where this user's links always open. What
# the window looks like depends on that browser: the Chromium family opens a page
# as its own window (`--app=URL`: no tabs, no address bar, its own taskbar entry),
# Firefox opens a new window, anything else (Safari, ...) a tab.

CHROMIUM_HINTS = ("edge", "chrome", "chromium", "brave", "vivaldi", "opera")
LINUX_EXES = {
    "firefox": ["firefox"],
    "chrome": ["google-chrome", "google-chrome-stable"],
    "chromium": ["chromium", "chromium-browser"],
    "brave": ["brave-browser", "brave"],
    "edge": ["microsoft-edge", "microsoft-edge-stable"],
    "vivaldi": ["vivaldi", "vivaldi-stable"],
    "opera": ["opera"],
}
MAC_APPS = {
    "com.google.chrome": "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "com.microsoft.edgemac": "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "com.brave.browser": "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "org.chromium.chromium": "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "com.vivaldi.vivaldi": "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi",
    "org.mozilla.firefox": "/Applications/Firefox.app/Contents/MacOS/firefox",
}


def browser_family(name: str) -> str:
    """'chromium' (own window with --app=URL), 'firefox' (new window), or 'other' (a tab)."""
    n = name.lower()
    if "firefox" in n:
        return "firefox"
    if any(h in n for h in CHROMIUM_HINTS):
        return "chromium"
    return "other"


def exe_from_command(command: str) -> str:
    """The program of a registry open command: `"C:\\...\\firefox.exe" -osint -url "%1"`."""
    command = command.strip()
    if command.startswith('"'):
        return command[1:].split('"', 1)[0]
    return command.split(" ", 1)[0]


def windows_default_command() -> str | None:
    """The command Windows runs for http:// links (the user's default browser), or None."""
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice") as k:
            progid = winreg.QueryValueEx(k, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{progid}\shell\open\command") as k:
            return str(winreg.QueryValueEx(k, None)[0])
    except (OSError, ImportError):
        return None


def linux_default_desktop() -> str | None:
    """`xdg-settings get default-web-browser`: firefox.desktop, google-chrome.desktop, ..."""
    try:
        r = subprocess.run(["xdg-settings", "get", "default-web-browser"], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() or None


def mac_default_bundle() -> str | None:
    """The bundle id registered for http in LaunchServices (com.google.chrome, org.mozilla.firefox, com.apple.safari), or None."""
    import plistlib

    path = Path.home() / "Library/Preferences/com.apple.LaunchServices/com.apple.launchservices.secure.plist"
    try:
        handlers = plistlib.loads(path.read_bytes()).get("LSHandlers", [])
    except (OSError, ValueError):
        return None
    for h in handlers:
        if isinstance(h, dict) and h.get("LSHandlerURLScheme") == "http":
            return h.get("LSHandlerRoleAll") or h.get("LSHandlerRoleViewer")
    return None


def default_browser(
    system: str | None = None,
    *,
    win_command=windows_default_command,
    xdg=linux_default_desktop,
    mac_bundle=mac_default_bundle,
    which=shutil.which,
    exists=Path.is_file,
) -> tuple[Path | None, str]:
    """(program, family) of the user's default browser. The program is None when
    it cannot be found (then the URL goes to the system's default handler as a tab)."""
    system = system or platform.system()
    if system == "Windows":
        cmd = win_command()
        if not cmd:
            return None, "other"
        exe = Path(exe_from_command(cmd))
        return (exe if exists(exe) else None), browser_family(exe.name)
    if system == "Darwin":
        bundle = (mac_bundle() or "").lower()
        if not bundle:
            return None, "other"
        app = MAC_APPS.get(bundle)
        return (Path(app) if app and exists(Path(app)) else None), browser_family(bundle)
    desktop = (xdg() or "").lower()
    if not desktop:
        return None, "other"
    name = desktop.removesuffix(".desktop")
    family = browser_family(name)
    names = [name, name.rsplit(".", 1)[-1]] + [exe for hint, exes in LINUX_EXES.items() if hint in name for exe in exes]
    for n in names:
        found = which(n)
        if found:
            return Path(found), family
    return None, family


def open_window(url: str, prefer_tab: bool = False) -> str:
    """Open the app in the default browser: as its own window when that browser can
    (Chromium family: --app; Firefox: a new window), otherwise as a tab."""
    exe, family = (None, "other") if prefer_tab else default_browser()
    if exe is not None and family == "chromium":
        spawn_detached([str(exe), f"--app={url}"])
        return f"app window ({exe.name})"
    if exe is not None and family == "firefox":
        spawn_detached([str(exe), "-new-window", url])
        return f"new window ({exe.name})"
    webbrowser.open(url)
    return "browser tab"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Open LiteratureScout, starting the server first if needed.")
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--port", type=int, default=14242)
    ap.add_argument("--task-name", default=None, help="the Windows task to start through (default: this install's, from its config)")
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--tab", action="store_true", help="open a normal browser tab instead of an app window")
    ap.add_argument("--wait", type=int, default=45, help="seconds to wait for the server")
    args = ap.parse_args(argv)
    inst = names()
    if args.config:
        os.environ["LITERATURESCOUT_APP_CONFIG"] = str(args.config)
        with contextlib.suppress(Exception):  # an unreadable config still gets the browser opened on the given port
            from .config import load_config

            cfg = load_config()
            args.port = cfg.server.port  # the config decides the port
            inst = names(cfg.server.instance)  # and which install's entry starts it
            from .control import STOP_MARKER

            (cfg.app_state_dir / STOP_MARKER).unlink(missing_ok=True)  # opening the app on purpose ends a Quit
    url = f"http://127.0.0.1:{args.port}"

    if not answering(args.port):
        how = start_server(args.config, args.port, args.task_name, inst)
        for _ in range(args.wait):
            time.sleep(1)
            if answering(args.port):
                break
        else:
            where = args.config.parent if args.config else "the app folder"
            msg = f"LiteratureScout did not start within {args.wait} seconds (started via {how}).\nSee launcher.log and app.log in {where}."
            print(msg, file=sys.stderr)
            if platform.system() == "Windows" and Path(sys.executable).name.lower() == "pythonw.exe":  # started from the shortcut: no console to read
                with contextlib.suppress(Exception):
                    import ctypes

                    ctypes.windll.user32.MessageBoxW(None, msg, "LiteratureScout", 0x10)  # type: ignore[attr-defined]
            return 1
    if not args.no_browser:
        open_window(url, prefer_tab=args.tab)
    return 0


if __name__ == "__main__":
    sys.exit(main())
