"""/api/templates: Import and export in Settings → General (services/templates.py).
An import is chosen by id (an example the app ships) or sent as the text of a
file with its name; nothing is applied without its parts named."""

from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel

from ..services import templates as tpl
from .settings import _after_update, _store

router = APIRouter()


class Chosen(BaseModel):
    id: str | None = None  # an example the app ships
    text: str | None = None  # or a file's text
    file_name: str = ""  # the file's name, shown after the import
    parts: list[str] = []


def _source(file_name: str) -> str:
    """The file's name as the panel shows it: without its folder or its type."""
    name = re.split(r"[\\/]", file_name.strip())[-1]
    return re.sub(r"\.toml$", "", name, flags=re.IGNORECASE).strip()


def _template(body: Chosen) -> dict:
    try:
        if body.text:
            return tpl.parse(body.text, source=_source(body.file_name))
        if body.id:
            return tpl.find(body.id)
    except tpl.TemplateError as e:
        raise HTTPException(422, str(e)) from e
    raise HTTPException(422, "Choose a file or the example.")


@router.get("/templates")
async def list_templates(request: Request):
    return {"templates": [tpl.summary(t) for t in tpl.built_in()], "origin": tpl.origin(request.app.state.config)}


@router.post("/templates/preview")
async def preview(body: Chosen, request: Request):
    return tpl.preview(request.app.state.config, _template(body))


@router.post("/templates/apply")
async def apply(body: Chosen, request: Request):
    t = _template(body)
    try:
        out = tpl.apply(request.app.state.config, _store(request), t, body.parts)
    except tpl.TemplateError as e:
        raise HTTPException(422, str(e)) from e
    for section in ("embeddings", "scout", "notes"):
        _after_update(request, section)
    return out


@router.post("/templates/undo")
async def undo(request: Request):
    try:
        out = tpl.undo(request.app.state.config, _store(request))
    except tpl.TemplateError as e:
        raise HTTPException(409, str(e)) from e
    for section in ("embeddings", "scout", "notes"):
        _after_update(request, section)
    return out


@router.post("/templates/export")
async def export(request: Request):
    """The file is named "LiteratureScout settings {date}" (I19); the import shows that name."""
    try:
        text = tpl.export(request.app.state.config)
    except tpl.NothingToExport as e:
        raise HTTPException(422, str(e)) from e
    name = f"LiteratureScout settings {date.today().isoformat()}.toml"
    return Response(text, media_type="application/toml", headers={"Content-Disposition": f'attachment; filename="{name}"'})
