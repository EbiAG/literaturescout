"""
FastAPI application: JSON API under /api, note attachments under
/attachments, and the built frontend (frontend/dist) at /.

Run (dev):   uv run uvicorn literaturescout.main:app --reload --port 14242
Run (prod):  uv run literaturescout
"""

from __future__ import annotations

import asyncio
import logging
import os
import logging.handlers
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import router as api_router
from .config import Config, load_config

log = logging.getLogger("literaturescout")
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

REPO_ROOT = Path(__file__).resolve().parents[2]
# a check build elsewhere (developers: test a new frontend without replacing the one a running app serves)
DIST_DIR = Path(os.environ.get("LITERATURESCOUT_DIST") or REPO_ROOT / "frontend" / "dist")


async def _zotero_refresh_loop(app: FastAPI) -> None:
    """Keep the Zotero index fresh in the background (every minute it checks
    whether `zotero.refresh_minutes` have passed). Never raises."""
    from .api.zotero import _service

    await asyncio.sleep(2)
    while True:
        try:
            svc = _service(_RequestLike(app))
            if svc.available:
                await asyncio.to_thread(svc.refresh_if_due)
        except Exception as e:  # noqa: BLE001 - the loop must survive anything
            log.warning("zotero background refresh: %s", e)
        await asyncio.sleep(60)



def setup_app_log(config: Config) -> Path | None:
    """Write the app's own log to <app_state>/app.log (rotating, 2 MB x 3),
    same line format as the console. Idempotent."""
    root = logging.getLogger()
    path = config.app_log_path
    for h in list(root.handlers):
        if getattr(h, "_literaturescout_log", False):
            if Path(getattr(h, "baseFilename", "")) == path:
                return path
            root.removeHandler(h)  # another config (tests): swap the file
            h.close()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(
            path, maxBytes=2_000_000, backupCount=3, encoding="utf-8"
        )
    except OSError as e:
        log.warning("cannot open app log %s: %s", path, e)
        return None
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler._literaturescout_log = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    if root.level > logging.INFO or root.level == logging.NOTSET:
        root.setLevel(logging.INFO)
    for noisy in ("httpx", "httpx2", "httpcore", "urllib3", "pyzotero"):
        logging.getLogger(noisy).setLevel(logging.WARNING)  # one line per Zotero request is noise
    return path


class _RequestLike:
    """Just enough of a Request for the api helpers' `request.app.state`."""

    def __init__(self, app: FastAPI):
        self.app = app


def create_app(config: Config | None = None) -> FastAPI:
    config = config or load_config()
    from literaturescout_pipeline.categories import set_highlight_tag

    set_highlight_tag(config.zotero.highlight_tag)  # the notes' reader and refresh tell the model's highlights by it

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        config.app_state_dir.mkdir(parents=True, exist_ok=True)
        setup_app_log(config)
        app.state.started = time.time()
        log.info("Starting app %s on %s:%s", __version__, config.server.host, config.server.port)
        log.info("config from %s", config.source or "defaults")
        log.info("notes folder: %s", config.folder or f"(in the app: {config.data_dir})")
        log.info("notes: %s (open in %s%s)", config.notes_dir, config.open_in, ", editable" if config.notes_writable else "")
        from .services.pipeline_jobs import adopt_rubric_file

        try:
            adopt_rubric_file(config)
        except Exception as e:  # noqa: BLE001 - never stops the start
            log.warning("Interests: could not take over the instructions file: %s", e)
        from .services.older_settings import adopt_older_settings

        try:
            adopt_older_settings(config)
        except Exception as e:  # noqa: BLE001 - never stops the start
            log.warning("Settings: could not move the older settings: %s", e)
        task =asyncio.create_task(_zotero_refresh_loop(app)) if config.zotero.refresh_minutes > 0 else None
        from .services.pipeline_jobs import build_runner
        from .services.scheduler import InternalBackend

        job_runner = build_runner(config)
        app.state.scheduler = InternalBackend(config, job_runner)
        job_runner.start()
        log.info("internal scheduler started: %s", {k: s.times for k, s in job_runner.specs.items() if s.run})
        try:
            yield
        finally:
            if task:
                task.cancel()
            job_runner.stop()
            log.info("Stopping app")

    app = FastAPI(title="LiteratureScout", version=__version__, lifespan=lifespan)
    app.state.config = config
    app.include_router(api_router, prefix="/api")

    # Attachment images (read-only, path-traversal guarded by StaticFiles). In
    # the app's own folder it is created; an external folder's is left alone.
    if not config.external:
        config.attachments_dir.mkdir(parents=True, exist_ok=True)
    if config.attachments_dir.is_dir():
        app.mount("/attachments", StaticFiles(directory=str(config.attachments_dir)), name="attachments")

    # Built frontend, with SPA fallback.
    if DIST_DIR.is_dir():
        assets = DIST_DIR / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            candidate = DIST_DIR / full_path
            if full_path and candidate.is_file():
                return FileResponse(candidate)
            # the page itself is never cached, so a reload after an update always gets the new bundle
            # (the bundle files under /assets carry a hash in their names and may be cached)
            return FileResponse(DIST_DIR / "index.html", headers={"Cache-Control": "no-cache"})
    else:

        @app.get("/", include_in_schema=False)
        async def no_frontend():
            return JSONResponse(
                {"detail": "Frontend not built. Run `npm run build` in frontend/ or use the Vite dev server."},
                status_code=503,
            )

    return app


app = create_app()


def serve() -> str | None:
    """One server, on a fresh app from the config file as it is now, until it
    stops. Returns the action the About page asked for (control.py), or None
    when a signal stopped it."""
    import uvicorn

    from .control import Control

    application = create_app(load_config())
    cfg = application.state.config
    server = uvicorn.Server(uvicorn.Config(application, host=cfg.server.host, port=cfg.server.port, log_level="info"))
    application.state.control = Control(server)
    server.run()
    return application.state.control.action


def run() -> None:
    """Console entry point (`uv run literaturescout`, Docker): serves, and
    serves again after a restart or a reset. Quit and uninstall end it."""
    from .control import STOP_MARKER, serve_loop

    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    action = serve_loop(log.info)
    if action == "quit":
        (load_config().app_state_dir / STOP_MARKER).touch()
    log.info("Finished (%s)", action or "stopped")
