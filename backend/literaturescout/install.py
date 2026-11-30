"""
The installer: one Python program for Windows,
macOS and Linux, run by the ten-line bootstraps `install.ps1` / `install.sh`
after they have installed `uv` and synced the backend.

    python -m literaturescout.install install [--folder DIR] [--app-dir DIR] [--port N]
    python -m literaturescout.install restart        # after a change to the config file (the port, a path)
    python -m literaturescout.install reset          # delete everything the app wrote (not an external notes folder), start again empty
    python -m literaturescout.install uninstall [--purge]   # --purge: the app folder too
                                               [--no-autostart] [--no-shortcut] [--desktop-shortcut]
                                               [--start] [--dry-run]
    python -m literaturescout.install uninstall [--app-dir DIR] [--dry-run]
    python -m literaturescout.install status   [--app-dir DIR]

What it does: writes the config (never over an existing one), with
everything the app writes under one folder (`--app-dir`, default per
system below); registers the autostart entry unless `--no-autostart`
(Windows: a hidden Task Scheduler task at logon; macOS: a LaunchAgent;
Linux: a systemd user service, or an XDG autostart entry without systemd);
puts something to double-click in place (Windows: a Start-menu `.lnk`,
macOS: `~/Applications/LiteratureScout.app`, Linux: a `.desktop` entry;
with `--desktop-shortcut` also one on the desktop, on macOS a link to the app),
which opens the app and starts the server first when needed. Everything
is idempotent and `--dry-run` prints the plan.

Default app folder: `%LOCALAPPDATA%\\LiteratureScout` (Windows),
`~/Library/Application Support/LiteratureScout` (macOS),
`$XDG_DATA_HOME/literaturescout` or `~/.local/share/literaturescout` (Linux).
`--portable` puts it next to the program instead (`<repo>/.local`, which is
gitignored), so the whole thing can live on one drive and be moved as one
folder; once `<repo>/.local/config.toml` exists every later run uses that
folder without the flag, so a reinstall or a restart never sets up a second,
empty install elsewhere. `--app-dir` names any other folder.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from . import launch
from .names import Names, clean, names

TASK_NAME = names().task  # the usual install's names; a second install has its own (names.py)
AGENT_LABEL = names().agent
UNIT_NAME = names().unit
APP_NAME = names().app

REPO = Path(__file__).resolve().parents[2]
PORTABLE_DIR = REPO / ".local"
TEMPLATE = REPO / "scripts" / "config.example.toml"
DIST = REPO / "frontend" / "dist" / "index.html"
ICON_ICO = REPO / "branding" / "favicon" / "literaturescout.ico"
ICON_SVG = REPO / "branding" / "svg" / "logo-mark-paper.svg"
ICON_PNG = REPO / "branding" / "png" / "logo-mark-512.png"


@dataclass
class Plan:
    system: str
    app_dir: Path
    config: Path
    port: int
    folder: Path | None  # an external notes folder
    python: Path  # the venv's interpreter
    pythonw: Path  # Windows: pythonw.exe (no console); elsewhere = python
    autostart: bool
    shortcut: bool
    desktop_shortcut: bool
    dry_run: bool
    instance: str = ""  # a second install's name (names.py); "" for the usual one

    @property
    def names(self) -> Names:
        return names(self.instance)

    @property
    def launch_args(self) -> list[str]:
        return ["-m", "literaturescout.launch", "--config", str(self.config), "--port", str(self.port)]

    @property
    def open_args(self) -> list[str]:
        return ["-m", "literaturescout.openapp", "--config", str(self.config), "--port", str(self.port)]


# ------------------------------------------------------------------ defaults --
def default_app_dir(system: str | None = None, instance: str = "") -> Path:
    system = system or platform.system()
    folder = names(instance).folder
    if system == "Windows":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / folder
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / folder
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / folder.lower()


def is_windows_admin() -> bool:
    """True in an elevated (administrator) window on Windows."""
    if platform.system() != "Windows":
        return False
    try:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def interpreters() -> tuple[Path, Path]:
    # absolute, not resolved: a venv's python on Linux and macOS is a symlink to the system
    # interpreter, and following it would run the app outside its venv (without its packages)
    python = Path(sys.executable).absolute()
    pythonw = python.with_name("pythonw.exe")
    return python, (pythonw if platform.system() == "Windows" and pythonw.is_file() else python)


# ------------------------------------------------------------------ config --
def render_config(template: str, app_dir: Path, port: int, folder: Path | None, instance: str = "") -> str:
    """The example config with this install's paths filled in: everything the
    app writes under `app_dir` (`local` and `app_state`), the port, the notes folder."""
    text = template
    if folder is not None:
        text = re.sub(r'(?m)^# path\s*=\s*"[^"]*"[^\n]*', f'path    = "{folder.as_posix()}"   # notes and digests live here', text, count=1)
    text = re.sub(r'(?m)^# local\s*=\s*""[^\n]*', f'local     = "{(app_dir / "local").as_posix()}"   # logs/ and state/', text, count=1)
    text = re.sub(r'(?m)^# app_state\s*=\s*""[^\n]*', f'app_state = "{app_dir.as_posix()}"', text, count=1)
    text = re.sub(r"(?m)^port = \d+", f"port = {port}", text, count=1)
    if instance:
        text = re.sub(r"(?m)^(port = \d+[^\n]*)", lambda m: m.group(1) + f'\ninstance = "{instance}"   # this install\'s own autostart entry, shortcut and app folder', text, count=1)
    return text


def config_port(path: Path) -> int | None:
    """The `port = N` an existing config file sets (the first one, under [server]), or None."""
    if not path.is_file():
        return None
    m = re.search(r"(?m)^port\s*=\s*(\d+)", path.read_text(encoding="utf-8", errors="replace"))
    return int(m.group(1)) if m else None


def port_state(port: int) -> str:
    """'ours' when the app answers there, 'free' when nothing listens, 'busy' when another program does."""
    if launch.answering(port):
        return "ours"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", port))
    except OSError:
        return "busy"
    return "free"


PORT_HELP = "pick another with --port N (install.ps1 -Port N), or change `port` under [server] in the config file and run install.ps1 -Restart (install.sh restart)"


# ------------------------------------------------------------------ renderers --
def render_task_xml(plan: Plan, user: str) -> str:
    """Task Scheduler XML: at logon (30 s delay) and then every hour, this user,
    hidden, run only when logged on, restarts up to three times, no time limit.

    The hourly trigger starts the server again when its process has ended (an
    Office update's Visual C++ runtime install can close it through Restart
    Manager); without it the server stays down until the next logon, because
    RestartOnFailure covers a launch that fails, not a process that ends. While the server runs the
    task is running and the trigger is ignored (IgnoreNew)."""
    trigger = (
        f"<LogonTrigger><Enabled>true</Enabled><UserId>{_x(user)}</UserId><Delay>PT30S</Delay></LogonTrigger>"
        f"<TimeTrigger><StartBoundary>{date.today().isoformat()}T00:05:00</StartBoundary><Enabled>true</Enabled>"
        f"<Repetition><Interval>PT1H</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition></TimeTrigger>"
        if plan.autostart
        else ""
    )
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.4" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>{plan.names.app} web server on http://127.0.0.1:{plan.port}. Installed by literaturescout.install.{"" if plan.autostart else " No trigger: started from the shortcut."}</Description></RegistrationInfo>
  <Triggers>{trigger}</Triggers>
  <Principals><Principal id="Author"><UserId>{_x(user)}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>true</Hidden>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Priority>7</Priority>
    <RestartOnFailure><Interval>PT1M</Interval><Count>3</Count></RestartOnFailure>
  </Settings>
  <Actions Context="Author"><Exec>
    <Command>{_x(str(plan.pythonw))}</Command>
    <Arguments>{_x(" ".join(_q(a) for a in plan.launch_args))}</Arguments>
    <WorkingDirectory>{_x(str(REPO / "backend"))}</WorkingDirectory>
  </Exec></Actions>
</Task>
"""


def render_plist(plan: Plan) -> str:
    args = "".join(f"\n      <string>{_x(a)}</string>" for a in [str(plan.python), *plan.launch_args])
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{plan.names.agent}</string>
  <key>ProgramArguments</key><array>{args}
  </array>
  <key>WorkingDirectory</key><string>{_x(str(REPO / "backend"))}</string>
  <key>RunAtLoad</key><{"true" if plan.autostart else "false"}/>
  <key>KeepAlive</key><false/>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>{_x(str(plan.app_dir / "launchd.log"))}</string>
  <key>StandardErrorPath</key><string>{_x(str(plan.app_dir / "launchd.log"))}</string>
</dict>
</plist>
"""


def render_unit(plan: Plan) -> str:
    return f"""[Unit]
Description={plan.names.app} web server on http://127.0.0.1:{plan.port}
After=network-online.target

[Service]
Type=simple
WorkingDirectory={REPO / "backend"}
ExecStart={plan.python} {" ".join(_q(a) for a in plan.launch_args)}
Restart=on-failure
RestartSec=60

[Install]
WantedBy=default.target
"""


def render_autostart_desktop(plan: Plan) -> str:
    """XDG autostart entry, for Linux desktops without systemd --user."""
    return f"""[Desktop Entry]
Type=Application
Name={plan.names.app} server
Exec={_q(str(plan.python))} {" ".join(_q(a) for a in plan.launch_args)}
Path={REPO / "backend"}
Terminal=false
NoDisplay=true
X-GNOME-Autostart-enabled=true
"""


def render_app_desktop(plan: Plan) -> str:
    return f"""[Desktop Entry]
Type=Application
Name={plan.names.app}
Comment=Your journal feeds, ranked by your interests, with paper notes from Zotero
Exec={_q(str(plan.python))} {" ".join(_q(a) for a in plan.open_args)}
Path={REPO / "backend"}
Icon={ICON_SVG if ICON_SVG.is_file() else ICON_PNG}
Terminal=false
Categories=Science;Education;
"""


def render_mac_launcher(plan: Plan) -> str:
    return "#!/bin/sh\n" + f'exec {_q(str(plan.python))} {" ".join(_q(a) for a in plan.open_args)}\n'


def render_mac_info_plist(plan: Plan) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>{plan.names.app}</string>
  <key>CFBundleDisplayName</key><string>{plan.names.app}</string>
  <key>CFBundleIdentifier</key><string>{plan.names.agent}.open</string>
  <key>CFBundleExecutable</key><string>{plan.names.app}</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>1</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
"""


def _x(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _q(s: str) -> str:
    return f'"{s}"' if " " in s else s


# ------------------------------------------------------------------ steps --
class Installer:
    def __init__(self, plan: Plan, out=print):
        self.plan = plan
        self.say = out
        self.last_output = ""  # what the last failed command printed

    def step(self, msg: str) -> None:
        self.say(f"==> {msg}")

    def stop_service(self) -> None:
        """End the running server through its service entry (not from inside it: see uninstall)."""
        p = self.plan
        if p.system == "Windows":
            self.run(["schtasks", "/End", "/TN", self.plan.names.task], ok_codes=(0, 1))
        elif p.system == "Darwin":
            self.run(["launchctl", "bootout", f"gui/{os.getuid()}/{self.plan.names.agent}"], ok_codes=(0, 3, 5, 36, 113))
            plist = Path.home() / "Library" / "LaunchAgents" / f"{self.plan.names.agent}.plist"
            if plist.is_file():
                self.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(plist)], ok_codes=(0, 5, 37))
        elif shutil.which("systemctl"):
            self.run(["systemctl", "--user", "stop", self.plan.names.unit], ok_codes=(0, 1, 5))
        if not p.dry_run:
            import time

            time.sleep(2)  # the old process lets go of its port

    def note(self, msg: str) -> None:
        self.say(f"    {msg}")

    def write(self, path: Path, text: str, mode: int | None = None) -> None:
        self.note(f"write {path}")
        if self.plan.dry_run:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        if mode is not None:
            path.chmod(mode)

    def link(self, path: Path, target: Path) -> None:
        """A symbolic link (the Mac's desktop shortcut); an earlier link is replaced, anything else left alone."""
        if path.exists() and not path.is_symlink():
            self.note(f"{path} exists and is not a link: no desktop shortcut")
            return
        self.note(f"link {path} -> {target}")
        if self.plan.dry_run:
            return
        if path.is_symlink():
            path.unlink()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(target)

    def run(self, cmd: list[str], ok_codes: tuple[int, ...] = (0,)) -> int:
        self.note(" ".join(_q(c) for c in cmd))
        if self.plan.dry_run:
            return 0
        r = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if r.returncode not in ok_codes:
            self.last_output = (r.stderr or r.stdout).strip()[:300]
            self.note(f"exit {r.returncode}: {self.last_output}")
        return r.returncode

    # ---- config ----
    def install_config(self) -> None:
        p = self.plan
        self.step(f"Config: {p.config}")
        if p.config.exists():
            self.note("exists; left unchanged (edit it by hand for paths and port)")
            return
        text = render_config(TEMPLATE.read_text(encoding="utf-8"), p.app_dir, p.port, p.folder, p.instance)
        self.note(f"new config: app folder {p.app_dir}, port {p.port}, notes folder {p.folder or 'in the app'}")
        self.write(p.config, text)

    # ---- autostart + the start mechanism ----
    def install_service(self) -> str | None:
        """Register the autostart entry. Returns an error message when the
        entry could not be registered (the install then stops: the shortcut and
        --start would otherwise go through an old entry)."""
        p = self.plan
        if p.system == "Windows":
            self.step(f"Task Scheduler: '{self.plan.names.task}' ({'at logon' if p.autostart else 'no trigger; started from the shortcut'}, hidden, pythonw)")
            if is_windows_admin():
                self.note("this window runs as administrator: the task will belong to Administrators and a normal window cannot change it later; a normal window is better")
            user = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".strip("\\")
            xml = render_task_xml(p, user)
            xml_path = p.app_dir / "task.xml"
            self.note(f"write {xml_path}")
            if not p.dry_run:
                xml_path.parent.mkdir(parents=True, exist_ok=True)
                xml_path.write_text(xml, encoding="utf-16")
            r = self.run(["schtasks", "/Create", "/TN", self.plan.names.task, "/XML", str(xml_path), "/F"])
            if r == 0:
                return None
            if self.last_output and "denied" in self.last_output.lower():
                return (
                    f"Windows refused to replace the task '{self.plan.names.task}' (access denied): it was registered from an administrator window. "
                    f"Remove it once from an administrator PowerShell with\n    schtasks /Delete /TN \"{self.plan.names.task}\" /F\n"
                    "then run the installer again from a normal window."
                )
            return f"the task '{self.plan.names.task}' could not be registered (schtasks exit {r}): {self.last_output}"
        elif p.system == "Darwin":
            plist = Path.home() / "Library" / "LaunchAgents" / f"{self.plan.names.agent}.plist"
            self.step(f"Launch agent: {plist} ({'runs at login' if p.autostart else 'loaded, not run at login'})")
            self.write(plist, render_plist(p))
            uid = os.getuid()
            self.run(["launchctl", "bootout", f"gui/{uid}/{self.plan.names.agent}"], ok_codes=(0, 3, 5, 36, 113))
            self.run(["launchctl", "bootstrap", f"gui/{uid}", str(plist)])
        else:
            if shutil.which("systemctl"):
                unit = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "systemd" / "user" / self.plan.names.unit
                self.step(f"systemd user service: {unit} ({'enabled at login' if p.autostart else 'installed, not enabled'})")
                self.write(unit, render_unit(p))
                self.run(["systemctl", "--user", "daemon-reload"])
                self.run(["systemctl", "--user", "enable" if p.autostart else "disable", self.plan.names.unit], ok_codes=(0, 1))
            else:
                auto = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / f"{self.plan.names.desktop}.desktop"
                self.step(f"Autostart entry: {auto}" if p.autostart else "Autostart: off (no systemd; the shortcut starts the server)")
                if p.autostart:
                    self.write(auto, render_autostart_desktop(p))
                elif auto.exists() and not p.dry_run:
                    auto.unlink()
        return None

    # ---- the start at sign-in, switched in the app (Settings → General) ----
    def autostart_on(self) -> bool | None:
        """Whether this install starts when the user signs in; None when this computer has no entry for it."""
        n = self.plan.names
        try:
            if self.plan.system == "Windows":
                r = subprocess.run(["schtasks", "/Query", "/TN", n.task, "/XML"], capture_output=True, text=True, errors="replace", check=False)
                return "<LogonTrigger" in r.stdout if r.returncode == 0 else None
            if self.plan.system == "Darwin":
                plist = Path.home() / "Library" / "LaunchAgents" / f"{n.agent}.plist"
                return plistlib.loads(plist.read_bytes()).get("RunAtLoad") is True if plist.is_file() else None
            cfg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            if shutil.which("systemctl") and (cfg / "systemd" / "user" / n.unit).is_file():
                r = subprocess.run(["systemctl", "--user", "is-enabled", n.unit], capture_output=True, text=True, check=False)
                return r.stdout.strip() == "enabled"
            data = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
            if (cfg / "autostart" / f"{n.desktop}.desktop").is_file():
                return True
            return False if (data / "applications" / f"{n.desktop}.desktop").is_file() else None
        except (OSError, ValueError, plistlib.InvalidFileException):
            return None

    def set_autostart(self, on: bool) -> str | None:
        """Switch the start at sign-in on or off, leaving the running server alone.
        Returns an error message, or None when done."""
        self.plan.autostart = on
        if self.plan.system == "Windows":
            return self.install_service()  # the task again, with or without its triggers; a running server keeps running
        if self.plan.system == "Darwin":
            # the file only: launchd reads RunAtLoad at the next sign-in (reloading the agent now would stop the server)
            plist = Path.home() / "Library" / "LaunchAgents" / f"{self.plan.names.agent}.plist"
            self.step(f"Launch agent: {plist} ({'runs at login' if on else 'not run at login'})")
            self.write(plist, render_plist(self.plan))
            return None
        cfg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        if shutil.which("systemctl") and (cfg / "systemd" / "user" / self.plan.names.unit).is_file():
            self.step(f"systemd user service: {'enabled' if on else 'disabled'} at login")
            r = self.run(["systemctl", "--user", "enable" if on else "disable", self.plan.names.unit])
            return None if r == 0 else f"systemctl could not {'enable' if on else 'disable'} {self.plan.names.unit}: {self.last_output}"
        auto = cfg / "autostart" / f"{self.plan.names.desktop}.desktop"
        if on:
            self.step(f"Autostart entry: {auto}")
            self.write(auto, render_autostart_desktop(self.plan))
        else:
            self._remove(auto)
        return None

    # ---- something to double-click ----
    def install_shortcut(self) -> None:
        p = self.plan
        if not p.shortcut:
            return
        if p.system == "Windows":
            targets = [Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{self.plan.names.app}.lnk"]
            if p.desktop_shortcut:
                targets.append(Path.home() / "Desktop" / f"{self.plan.names.app}.lnk")
            for lnk in targets:
                self.step(f"Shortcut: {lnk}")
                args = " ".join(_q(a) for a in p.open_args)
                ps = (
                    "$s = New-Object -ComObject WScript.Shell; "
                    f"$l = $s.CreateShortcut('{lnk}'); "
                    f"$l.TargetPath = '{p.pythonw}'; $l.Arguments = '{args}'; "
                    f"$l.WorkingDirectory = '{REPO / 'backend'}'; $l.WindowStyle = 7; "
                    f"$l.Description = 'Open {self.plan.names.app} (starts the server if it is not running)'; "
                    + (f"$l.IconLocation = '{ICON_ICO},0'; " if ICON_ICO.is_file() else "")
                    + "$l.Save()"
                )
                self.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
        elif p.system == "Darwin":
            app = Path.home() / "Applications" / f"{self.plan.names.app}.app"
            self.step(f"App bundle: {app}")
            self.write(app / "Contents" / "Info.plist", render_mac_info_plist(p))
            self.write(app / "Contents" / "MacOS" / self.plan.names.app, render_mac_launcher(p), mode=0o755)
            if p.desktop_shortcut:
                self.link(Path.home() / "Desktop" / f"{self.plan.names.app}.app", app)
        else:
            desk = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "applications" / f"{self.plan.names.desktop}.desktop"
            self.step(f"Application entry: {desk}")
            self.write(desk, render_app_desktop(p), mode=0o755)
            if p.desktop_shortcut:
                self.write(Path.home() / "Desktop" / f"{self.plan.names.desktop}.desktop", render_app_desktop(p), mode=0o755)

    # ---- start ----
    def start(self) -> None:
        self.step("Starting the server and waiting for it (the first start can take a minute while Python prepares its files)")
        if self.plan.dry_run:
            return
        from .openapp import main as open_main

        code = open_main(["--config", str(self.plan.config), "--port", str(self.plan.port), "--no-browser", "--task-name", self.plan.names.task])
        self.note(f"up: http://127.0.0.1:{self.plan.port}" if code == 0 else "not answering; see launcher.log and app.log in the app folder")

    # ---- restart ----
    def restart(self) -> None:
        """Stop the server through its service entry and start it again, so a
        change to the config file (the port, a path) takes effect. Without an
        entry (a dev or Docker run) there is nothing to stop; the start still
        happens when the port is free."""
        self.step("Stopping the server")
        self.stop_service()
        self.start()

    def reset(self) -> None:
        """Stop, delete everything the app wrote (the app folder, except the config
        file and the launcher log; an external notes folder is never touched), start again empty."""
        from .control import wipe

        self.step("Stopping the server")
        self.stop_service()
        self.step(f"Deleting everything under {self.plan.app_dir} (config.toml and launcher.log stay)")
        if not self.plan.dry_run:
            for line in wipe(self.plan.app_dir, spare=self.plan.folder):
                self.note(f"left: {line}")
        self.start()

    # ---- uninstall ----
    def uninstall(self, self_hosted: bool = False, purge: bool = False) -> None:
        p = self.plan
        self.step("Removing the autostart entry and the shortcuts" + (" and the app folder" if purge else " (config, data and logs stay)"))
        if p.system == "Windows":
            if not self_hosted:
                self.run(["schtasks", "/End", "/TN", self.plan.names.task], ok_codes=(0, 1))
            self.run(["schtasks", "/Delete", "/TN", self.plan.names.task, "/F"], ok_codes=(0, 1))
            for lnk in (
                Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{self.plan.names.app}.lnk",
                Path.home() / "Desktop" / f"{self.plan.names.app}.lnk",
            ):
                self._remove(lnk)
        elif p.system == "Darwin":
            plist = Path.home() / "Library" / "LaunchAgents" / f"{self.plan.names.agent}.plist"
            if not self_hosted:
                self.run(["launchctl", "bootout", f"gui/{os.getuid()}/{self.plan.names.agent}"], ok_codes=(0, 3, 5, 36, 113))
            self._remove(plist)
            desk = Path.home() / "Desktop" / f"{self.plan.names.app}.app"
            if desk.is_symlink():  # the desktop shortcut; a real app of that name is not ours
                self._remove(desk)
            self._remove(Path.home() / "Applications" / f"{self.plan.names.app}.app")
        else:
            if shutil.which("systemctl"):
                self.run(["systemctl", "--user", "disable", *([] if self_hosted else ["--now"]), self.plan.names.unit], ok_codes=(0, 1, 5))
            cfg = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            self._remove(cfg / "systemd" / "user" / self.plan.names.unit)
            self._remove(cfg / "autostart" / f"{self.plan.names.desktop}.desktop")
            self._remove(Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "applications" / f"{self.plan.names.desktop}.desktop")
            self._remove(Path.home() / "Desktop" / f"{self.plan.names.desktop}.desktop")

        if purge and not self_hosted:  # from inside the server the launcher does this once its log is closed
            self.note(f"remove {self.plan.app_dir}")
            if not self.plan.dry_run:
                self._purge()

    def _purge(self) -> None:
        """Delete the app folder once the stopped server has let go of its logs: ending the
        task returns before the process has closed app.log and launcher.log, so wait for the
        port to fall quiet, then try a few times."""
        import time

        from .control import wipe

        for _ in range(15):
            if not launch.answering(self.plan.port):
                break
            time.sleep(1)
        left: list[str] = []
        for _ in range(10):
            left = wipe(self.plan.app_dir, keep=set(), spare=self.plan.folder)
            with contextlib.suppress(OSError):
                self.plan.app_dir.rmdir()
            if not self.plan.app_dir.exists():
                return
            time.sleep(1)
        for line in left:
            self.note(f"left: {line}")
        self.note(f"{self.plan.app_dir} could not be removed completely; delete it by hand once nothing uses it")

    def _remove(self, path: Path) -> None:
        if not path.exists() and not path.is_symlink():
            return
        self.note(f"remove {path}")
        if self.plan.dry_run:
            return
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()


# ------------------------------------------------------------------ cli --
def plan_for(cfg) -> Plan:
    """A Plan for an install described by its config (the launcher acting on itself)."""
    python, pythonw = interpreters()
    return Plan(system=platform.system(), app_dir=cfg.app_state_dir, config=cfg.source or cfg.app_state_dir / "config.toml", port=cfg.server.port, folder=cfg.folder, python=python, pythonw=pythonw, autostart=True, shortcut=True, desktop_shortcut=False, dry_run=False, instance=cfg.server.instance)


def build_plan(args, system: str | None = None) -> Plan:
    system = system or platform.system()
    instance = clean(getattr(args, "instance", ""))
    if args.app_dir:
        app_dir = Path(args.app_dir).expanduser().resolve()
    elif instance:
        app_dir = default_app_dir(system, instance)  # a second install never takes the first one's folder
    elif getattr(args, "portable", False) or (PORTABLE_DIR / "config.toml").is_file():
        app_dir = PORTABLE_DIR  # an install next to the program is the one to keep using
    else:
        app_dir = default_app_dir(system)
    python, pythonw = interpreters()
    return Plan(
        system=system,
        app_dir=app_dir,
        config=app_dir / "config.toml",
        port=args.port,
        folder=Path(args.folder).expanduser().resolve() if getattr(args, "folder", None) else None,
        python=python,
        pythonw=pythonw,
        autostart=not getattr(args, "no_autostart", False),
        shortcut=not getattr(args, "no_shortcut", False),
        desktop_shortcut=getattr(args, "desktop_shortcut", False),
        dry_run=getattr(args, "dry_run", False),
        instance=instance,
    )


def ask(question: str, default: bool) -> bool:
    """A yes/no question in the terminal; Enter takes the default."""
    hint = "Y/n" if default else "y/N"
    while True:
        try:
            answer = input(f"{question} [{hint}] ").strip().lower()
        except EOFError:
            return default
        if not answer:
            return default
        if answer[0] in "yjo":  # yes, ja, oui
            return True
        if answer[0] == "n":
            return False


def ask_choices(plan: Plan, args: argparse.Namespace) -> None:
    """The two choices of an install run by hand, each asked only when no option made it."""
    where = {"Windows": "the Start menu", "Darwin": "the Applications folder in your home folder"}.get(plan.system, "the applications menu")
    print()
    if not args.no_autostart:
        plan.autostart = ask(f"Start {plan.names.app} when you sign in? It runs hidden, so the jobs run on time. Without it, the shortcut starts it.", True)
    if plan.shortcut and not args.desktop_shortcut:
        plan.desktop_shortcut = ask(f"A shortcut goes in {where}. Put one on the desktop too?", False)
    print()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m literaturescout.install", description=f"Install {APP_NAME} on this computer.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("install", "uninstall", "status", "restart", "reset"):
        s = sub.add_parser(name)
        s.add_argument("--app-dir", default=None, help=f"folder for everything the app writes (default {default_app_dir()})")
        s.add_argument("--portable", action="store_true", help=f"keep everything next to the program, in {PORTABLE_DIR} (the default once a config file is there)")
        s.add_argument("--port", type=int, default=14242)
        s.add_argument("--instance", default="", help="a second install beside the first, with its own autostart entry, shortcut and app folder (for testing a release)")
        if name == "install":
            s.add_argument("--folder", default=None, help="a folder of your own for the notes and digests (an Obsidian vault, for example)")
            s.add_argument("--no-autostart", action="store_true", help="do not start the server at login; the shortcut starts it")
            s.add_argument("--no-shortcut", action="store_true")
            s.add_argument("--desktop-shortcut", action="store_true")
            s.add_argument("--start", action="store_true", help="start the server now")
            s.add_argument("--yes", action="store_true", help="ask nothing: autostart on, no desktop shortcut, unless the options above say otherwise")
        if name == "uninstall":
            s.add_argument("--purge", action="store_true", help="also delete the app folder (config, data, logs); an external notes folder is never touched")
        if name != "status":
            s.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    plan = build_plan(args)
    if not plan.instance and plan.config.is_file():
        from .config import load_config

        with contextlib.suppress(Exception):
            plan.instance = load_config(plan.config).server.instance  # restart, reset, uninstall of a second install by its folder
    if args.cmd in ("status", "restart", "reset") and (existing := config_port(plan.config)) is not None:
        plan.port = existing  # the config file decides; --port is for a new install
    inst = Installer(plan)

    if args.cmd == "status":
        print(f"system      {plan.system}")
        print(f"app folder  {plan.app_dir} ({'exists' if plan.app_dir.exists() else 'missing'})")
        print(f"config      {plan.config} ({'exists' if plan.config.exists() else 'missing'})")
        print(f"frontend    {'built' if DIST.is_file() else 'NOT built (frontend/dist/index.html missing)'}")
        print(f"interpreter {plan.python}")
        state = port_state(plan.port)
        print(f"server      {'answering' if state == 'ours' else 'not running' if state == 'free' else 'not running; another program holds the port'} on port {plan.port}")
        return 0

    if args.cmd == "uninstall":
        inst.uninstall(purge=args.purge)
        return 0

    if args.cmd == "reset":
        inst.reset()
        return 0

    if args.cmd == "restart":
        if port_state(plan.port) == "busy":
            print(f"error: port {plan.port} is in use by another program; {PORT_HELP}.", file=sys.stderr)
            return 2
        inst.restart()
        return 0

    if not DIST.is_file():
        print("error: the frontend is not built (frontend/dist/index.html is missing). Run `npm run build` in frontend/, or use a release that ships it.", file=sys.stderr)
        return 2
    if plan.dry_run:
        print("(dry run: nothing is written or registered)")
    existing = config_port(plan.config)
    if existing is not None and existing != plan.port:
        print(f"note: the config file already sets port {existing}; --port {plan.port} is ignored (edit the file to change it)")
        plan.port = existing
    if port_state(plan.port) == "busy":
        print(f"error: port {plan.port} is in use by another program; {PORT_HELP}.", file=sys.stderr)
        return 2
    if plan.app_dir == PORTABLE_DIR and not args.portable and not args.app_dir:
        print(f"note: using the install next to the program, {PORTABLE_DIR} (pass --app-dir for another folder)")
    if not args.yes and sys.stdin.isatty():
        ask_choices(plan, args)
    inst.install_config()
    if problem := inst.install_service():
        print(f"\nerror: {problem}", file=sys.stderr)
        print("The shortcut was left as it was and nothing was started.", file=sys.stderr)
        return 1
    inst.install_shortcut()
    if args.start:
        inst.start()
    print()
    if plan.autostart:
        print(f"Done. {plan.names.app} starts when you sign in; open it from the {plan.names.app} shortcut or http://127.0.0.1:{plan.port}.")
    else:
        print(f"Done. Open {plan.names.app} from the shortcut; the server starts with it.")
    win = plan.system == "Windows"
    inst_arg = (f" -Instance {plan.instance}" if win else f" --instance {plan.instance}") if plan.instance else ""
    print(f"Everything the app writes is under {plan.app_dir}. Uninstall: {'install.ps1 -Uninstall' if win else 'install.sh uninstall'}{inst_arg}")
    again = ("install.ps1 -Restart" if win else "install.sh restart") + inst_arg
    print(f"Port {plan.port}; to move it, change `port` under [server] in {plan.config}, then run {again}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
