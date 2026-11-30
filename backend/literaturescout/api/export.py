"""/api/export: notes as a zip (Obsidian markdown, plain markdown or HTML),
or as a CSV of their Zotero item keys (for a clean-up of the library),
and digests as CSV or markdown. Read-only."""

from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response

from ..services import export as ex
from . import digests as digests_api

router = APIRouter(prefix="/export")
STEM_RE = re.compile(r"^[\w.\-]+$")


@router.get("/notes")
async def export_notes(request: Request, stems: str = Query(..., description="comma-separated note stems"), flavour: str = Query("obsidian", pattern="^(obsidian|plain|html|keys)$")):
    cfg = request.app.state.config
    wanted = [s for s in (x.strip() for x in stems.split(",")) if s and STEM_RE.match(s)]
    if not wanted:
        raise HTTPException(422, "no note stems given")
    if flavour == "keys":
        data = _keys_csv(request, wanted)
        name = f"notes-zotero-keys-{date.today().isoformat()}.csv"
        return Response(data, media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="{name}"'})
    data = ex.notes_zip(cfg.notes_dir, cfg.attachments_dir if cfg.attachments_dir.is_dir() else None, wanted, flavour)
    name = f"notes-{flavour}-{date.today().isoformat()}.zip"
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _keys_csv(request: Request, stems: list[str]) -> bytes:
    """One row per paper with a note: the Zotero item key the note belongs to
    (after a merge: the item it was merged into), the citekey Zotero has now,
    the note's file, title and DOI. The list an assistant needs to keep the
    right copy when it merges duplicates."""
    import csv
    import io

    from . import status as status_api
    from . import zotero as zotero_api

    notes = {n.stem: n for n in status_api._notes(request).all()}
    zsvc = zotero_api._service(request)
    items = zsvc.items if zsvc.available else {}
    merged = {old: it for it in items.values() for old in it.replaces}
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["zotero_item_key", "citekey_in_zotero", "note_file", "title", "doi", "in_zotero"])
    seen: set[str] = set()
    for stem in sorted(stems, key=lambda s: (s.endswith("_reading"), s)):  # an older `_reading` file after the paper's note
        n = notes.get(stem)
        if n is None:
            continue
        it = (items.get(n.zotero_key) or merged.get(n.zotero_key)) if n.zotero_key else None
        key = it.key if it else n.zotero_key
        if key and key in seen:
            continue  # the paper's other note
        if key:
            seen.add(key)
        w.writerow([key or "", it.citekey if it else "", f"{stem}.md", n.title or "", n.doi or "", "yes" if it else "no"])
    return out.getvalue().encode("utf-8-sig")  # with a BOM, so Excel reads the accents


@router.get("/digests")
async def export_digests(request: Request, from_: str | None = Query(None, alias="from"), to: str | None = None, format: str = Query("csv", pattern="^(csv|md)$")):
    svc = digests_api._service(request)
    idx = svc.index()
    days = [d.date for d in idx.days]
    if from_:
        days = [d for d in days if d >= from_]
    if to:
        days = [d for d in days if d <= to]
    if not days:
        raise HTTPException(404, "no digests in that range")
    rows = []
    for day in sorted(days):
        d = svc.get(day)
        if d is not None:
            rows.append((day, d.papers))
    label = f"{min(days)}_{max(days)}" if len(days) > 1 else days[0]
    if format == "md":
        return Response(ex.digests_markdown(rows), media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="digests-{label}.md"'})
    return Response(ex.digests_csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="digests-{label}.csv"'})
