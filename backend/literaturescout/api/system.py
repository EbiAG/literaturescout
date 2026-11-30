"""/api/health, /api/config, /api/log (the app's own log tail), /api/control
(Restart, Quit, Reset, Uninstall; control.py) and /api/autostart (Start when you sign in),
all in Settings → General's Control panel."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from .. import __version__
from ..config import APP_NAME
from ..control import ACTIONS, installed

router = APIRouter()
log = logging.getLogger(__name__)
_STARTED = time.time()


@router.get("/health")
async def health(request: Request):
    cfg = request.app.state.config
    folder = cfg.folder
    return {
        "status": "ok",
        "name": APP_NAME,
        "version": __version__,
        "uptime_seconds": round(time.time() - getattr(request.app.state, "started", _STARTED)),  # this server, not the process (a restart serves anew)
        "folder": str(folder) if folder else None,  # the external notes folder, or None (in the app)
        "folder_exists": bool(folder and folder.is_dir()),
        "config_source": str(cfg.source) if cfg.source else None,
        "host": cfg.server.host,
        "port": cfg.server.port,
        "app_log": str(cfg.app_log_path),
        "app_dir": str(cfg.app_state_dir),
        # Settings → General, Control: only when the launcher runs the server; Uninstall only when an entry exists
        "control": getattr(request.app.state, "control", None) is not None,
        "installed": _installed(request),
        "jobs_backend": cfg.jobs.resolved_backend(),
        # which modules are on (the frontend hides Papers when notes are off)
        "modules": {"scout": cfg.scout.mode, "notes": cfg.notes.enabled},
        # any digest at all: the Digests tab stays while there are digests to read, even with Digest off
        "digests": _has_digests(request),
    }


def _has_digests(request: Request) -> bool:
    from . import digests as digests_api

    try:
        return any(not d.pool_only for d in digests_api._service(request).index().days)
    except Exception:  # noqa: BLE001 - when in doubt, show the tab
        return True


def _installed(request: Request) -> bool:
    state = request.app.state
    if not hasattr(state, "installed"):
        state.installed = installed(instance=state.config.server.instance)
    return state.installed


class ControlBody(BaseModel):
    action: str


@router.post("/control")
async def control(body: ControlBody, request: Request):
    """Ask the launcher for an action once this server has stopped (control.py).
    The answer carries the sentence the page shows; the server stops right after."""
    ctl = getattr(request.app.state, "control", None)
    if ctl is None:
        raise HTTPException(409, "Only when the app was started from its launcher (the shortcut or the autostart entry).")
    if body.action not in ACTIONS:
        raise HTTPException(422, f"action must be one of {', '.join(ACTIONS)}")
    cfg = request.app.state.config
    folder = str(cfg.app_state_dir)
    message = {
        "restart": "Restarting.",
        "quit": f"{APP_NAME} has stopped. Start it again from the shortcut.",
        "reset": f"Everything the app wrote under {folder} is being deleted; the app starts again empty.",
        "uninstall": f"The autostart entry and the shortcuts are removed. Your config, data and logs stay under {folder}.",
        "purge": f"The autostart entry, the shortcuts and everything under {folder} are removed.",
    }[body.action]
    ctl.request(body.action)
    return {"action": body.action, "message": message, "app_dir": folder}


class Autostart(BaseModel):
    on: bool | None  # None: this computer has no entry for the app (a dev server, Docker, a copy run by hand)


class AutostartBody(BaseModel):
    on: bool


def _installer(request: Request):
    from ..install import Installer, plan_for

    lines: list[str] = []
    return Installer(plan_for(request.app.state.config), out=lines.append)


@router.get("/autostart", response_model=Autostart)
async def autostart(request: Request):
    """Whether the app starts when the user signs in (Settings → General, Control)."""
    if getattr(request.app.state, "control", None) is None:
        return Autostart(on=None)
    return Autostart(on=await asyncio.to_thread(_installer(request).autostart_on))


@router.put("/autostart", response_model=Autostart)
async def set_autostart(body: AutostartBody, request: Request):
    """Switch the start at sign-in; the running app carries on as it is."""
    if getattr(request.app.state, "control", None) is None:
        raise HTTPException(409, "Only when the app was started from its launcher (the shortcut or the autostart entry).")
    inst = _installer(request)
    if await asyncio.to_thread(inst.autostart_on) is None:
        raise HTTPException(409, "This copy of the app was not installed with the installer, so there is nothing to switch.")
    err = await asyncio.to_thread(inst.set_autostart, body.on)
    if err:
        raise HTTPException(502, err)
    log.info("start when you sign in: %s", "on" if body.on else "off")
    return Autostart(on=await asyncio.to_thread(inst.autostart_on))


class AppLog(BaseModel):
    path: str
    exists: bool
    size: int
    lines: list[str]


@router.get("/log", response_model=AppLog)
async def app_log(request: Request, lines: int = Query(200, ge=1, le=2000)):
    path = request.app.state.config.app_log_path
    if not path.is_file():
        return AppLog(path=str(path), exists=False, size=0, lines=[])
    tail: deque[str] = deque(maxlen=lines)
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            tail.append(line.rstrip("\r\n"))
    return AppLog(path=str(path), exists=True, size=path.stat().st_size, lines=list(tail))


@router.get("/config")
async def config(request: Request):
    return request.app.state.config.public_dict()
