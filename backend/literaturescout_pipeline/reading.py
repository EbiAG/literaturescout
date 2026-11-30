"""
The highlights pass of Paper notes, from Zotero alone (no model).

  update(...)        refresh the notes of one item (only the generated parts
                     change); a paper the reader has highlighted and that has
                     no note gets one, without the summary (layout.own_note)
  run(...)           every paper whose highlights or Zotero entry changed
                     since the last run (state: <state_dir>/reading_state.json),
                     or every annotated paper with all_=True; the first run
                     only records a starting point

Needs only the Zotero web API, plus the local PDF for image highlights.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from pathlib import Path

from . import layout as pl
from .notes.owners import replaced_keys
from .settings import PipelineSettings
from .textfiles import read, split_fm, write
from .zotero.local import is_local, web_version_now
from .zotero_items import (
    BetterBibTeX,
    Library,
    citekey_for,
    find_item_by_citekey,
    gather,
    item_metadata,
    safe_name,
    short,
)


def state_file(settings: PipelineSettings) -> Path:
    if settings.state_dir is None:
        raise RuntimeError("settings.state_dir is not set")
    return settings.state_dir / "reading_state.json"


def known_notes(settings: PipelineSettings) -> dict[str, list[Path]]:
    """Zotero item key -> paths of its notes (so citekey changes don't matter)."""
    out: dict[str, list[Path]] = {}
    for path in settings.notes_dir.glob("*.md"):
        try:
            fm_raw, _ = split_fm(read(path)[0])
        except (OSError, UnicodeDecodeError):
            continue
        m = re.search(r"items/([A-Z0-9]{8})", fm_raw or "")
        if m:
            out.setdefault(m.group(1), []).append(path)
    return out


def update(zot, lib: Library, item: dict, known: dict[str, list[Path]], settings: PipelineSettings, create: bool = True, dry: bool = False, bbt: BetterBibTeX | None = None, bib_fetch=None) -> dict[str, str]:
    """Refresh the notes of one item; make its note (without the summary)
    when it has none and the reader has highlighted it, or always with
    `create`. An older `_reading` file is refreshed, and no new note is made
    beside it (Combine notes merges it). Returns {file name: status}."""
    ck, _ = citekey_for(item, bbt)
    folder = lib.excluded(item)
    if folder:
        return {ck: f"excluded ({folder})"}
    paths = [p for p in known.get(item["key"], []) if p.exists()]
    notes, groups = gather(zot, item)
    has_mine = any(pl.for_reading(a) for _, anns in groups for a in anns)
    new = _free_path(settings, safe_name(ck), item) if not paths and (create or has_mine) else None
    if dry:

        def plan(p: Path) -> str:
            return "would refresh" if pl.is_migrated(p) else "not-migrated"

        out = {p.name: plan(p) for p in paths}
        if new is not None:
            out[new.name] = "would create"
        return out

    meta = item_metadata(item, ck, settings)
    out: dict[str, str] = {}
    if new is not None:
        fm = pl.frontmatter(meta, item, "manual", settings)
        write(new, pl.own_note(fm, meta, item, pl.zotero_block(zot, lib, item, meta, notes, bib_fetch), pl.highlights_block(groups, pl.for_note, ck, settings)))
        known.setdefault(item["key"], []).append(new)
        out[new.name] = "created"
    if not any(anns for _, anns in groups):
        # Zotero gave no highlights: never empty a note that has some (a read that went wrong, as
        # 2026-11-22 when the local API answered no annotations); the note stays as it is
        for p in paths:
            had = linked_highlights(p)
            if had:
                raise HighlightsMissing(f"Zotero returned no highlights for {p.name}, which links {had}; the note is left as it is (if you removed them all in Zotero, delete them from the note by hand)")
    for p in paths:
        out[p.name] = pl.refresh(p, zot, lib, item, meta, notes, groups, settings, bib_fetch)
    return out


class HighlightsMissing(Exception):
    """Zotero returned no highlights for a paper whose note has some."""


def linked_highlights(path: Path) -> int:
    """How many of Zotero's highlights the note's Highlights block links (0 for
    no block). The model's passages kept in the note alone (`annotation=local<n>`)
    are not in Zotero and do not count."""
    try:
        text = read(path)[0]
    except (OSError, UnicodeDecodeError):
        return 0
    start, end = text.find(pl.H_BEGIN), text.find(pl.H_END)
    return len(re.findall(r"annotation=(?!local\d)", text[start:end])) if 0 <= start < end else 0


def _free_path(settings: PipelineSettings, stem: str, item: dict) -> Path:
    """<stem>.md, or the next free name when another paper's note has it."""
    from .notes.owners import NoteOwners

    if not (settings.notes_dir / f"{stem}.md").exists():
        return settings.notes_dir / f"{stem}.md"
    owners = NoteOwners.scan(settings.notes_dir, settings.reading_suffix)
    d = item["data"]
    return settings.notes_dir / f"{owners.free_stem(stem, item['key'], d.get('DOI'), exists=lambda s: (settings.notes_dir / f'{s}.md').exists())}.md"


# ------------------------------- modes ----------------------------------
def load_state(settings: PipelineSettings) -> dict:
    try:
        return json.loads(state_file(settings).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(settings: PipelineSettings, state: dict) -> None:
    f = state_file(settings)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(state, indent=2), encoding="utf-8")


def ask_refresh(settings: PipelineSettings, keys) -> None:
    """Have the next run refresh these items' notes (Combine notes, when
    Zotero could not be reached)."""
    state = load_state(settings)
    state["refresh"] = sorted({*state.get("refresh", []), *keys})
    save_state(settings, state)


STALE_PER_RUN = 50  # notes naming a renamed or moved collection refreshed per run (Zotero limits requests)
COLLECTIONS_RE = re.compile(r"^> \*\*Collections\*\*: (.*)$", re.MULTILINE)


def stale_collections(known: dict[str, list[Path]], names: set[str]) -> list[str]:
    """Item keys whose note links a collection Zotero no longer has under that
    name (renamed, moved under another name, or deleted)."""
    out = []
    for key, paths in known.items():
        for p in paths:
            try:
                m = COLLECTIONS_RE.search(read(p)[0])
            except (OSError, UnicodeDecodeError):
                continue
            linked = set(re.findall(r"\[\[([^\]|]+)", m.group(1))) if m else set()
            if linked - names:
                out.append(key)
                break
    return sorted(out)


def follow_merges(known: dict[str, list[Path]], masters: dict[str, list[str]]) -> dict[str, str]:
    """Point the notes of items merged away at the item they were merged into
    (Zotero's `dc:replaces`). `masters`: master key -> keys it replaced.
    Changes `known` in place; returns {old key: master key} for the moved ones.
    A master that has a note of its own keeps it (the user picks)."""
    moved = {}
    for master, olds in masters.items():
        if master in known:
            continue
        for old in olds:
            if old in known:
                known[master] = known.pop(old)
                moved[old] = master
                break
    return moved


def changed_items(zot, since: int, all_: bool, masters: dict[str, list[str]] | None = None) -> tuple[set[str], set[str]]:
    """Item keys whose annotations changed, and items that changed themselves,
    since the given library version (all annotated items with all_). The keys
    a changed item replaced in a merge go into `masters`."""
    # the local API's versions are not zotero.org's: read everything there (seconds), and compare nothing
    local = is_local(zot)
    params = {} if all_ or local else {"since": since}
    anns = zot.everything(zot.items(itemType="annotation", **params))
    att_keys = sorted({a["data"]["parentItem"] for a in anns if a["data"].get("parentItem")})
    parents: set[str] = set()
    for i in range(0, len(att_keys), 50):
        for att in zot.items(itemKey=",".join(att_keys[i : i + 50])):
            if att["data"].get("parentItem"):
                parents.add(att["data"]["parentItem"])
    touched = set()
    if local or not all_:
        for it in zot.everything(zot.top() if local else zot.top(since=since)):
            touched.add(it["key"])
            if masters is not None and (olds := replaced_keys(it)):
                masters[it["key"]] = olds
    return parents, touched


def run(zot, settings: PipelineSettings, citekeys=(), all_: bool = False, dry: bool = False, log: Callable[[str], None] = print, bbt: BetterBibTeX | None = None, candidates=None, skip=(), problems: list | None = None) -> int:
    """Returns 0 on success, 1 when any paper failed. `log` receives the report lines.
    `skip`: item keys left out this run (their highlights were just written to
    zotero.org, and the desktop app has them only once it syncs). `problems`
    receives (item key or citekey, a sentence) for each paper that failed."""
    problems = [] if problems is None else problems
    log(f"[highlights] notes refreshed from Zotero: {settings.notes_dir}")
    lib, known, counts, failed = Library(zot, settings), known_notes(settings), {}, False

    def tally(statuses: dict[str, str]) -> None:
        for s in statuses.values():
            s = "excluded" if s.startswith("excluded") else s
            counts[s] = counts.get(s, 0) + 1

    def report(statuses: dict[str, str], quiet=("unchanged", "not-migrated")) -> None:
        for name, status in statuses.items():
            if status.startswith("excluded") and "unchanged" in quiet:
                continue
            if status not in quiet:
                log(f"  {status:13} {name}")
            elif status == "not-migrated":
                log(f"  {'old layout':13} {name} (left alone until it is migrated)")

    if citekeys:
        for ck in citekeys:
            item = find_item_by_citekey(zot, ck, bbt, candidates)
            if not item:
                log(f"  - {ck}: not found in Zotero")
                problems.append((ck, f"{ck}: not found in Zotero."))
                failed = True
                continue
            statuses = update(zot, lib, item, known, settings, create=True, dry=dry, bbt=bbt)
            report(statuses, quiet=("not-migrated",))
            tally(statuses)
    else:
        state = load_state(settings)
        # Read through the desktop app, a run checks everything and needs no starting point: zotero.org's
        # version is not asked for (nor kept), so a run does not wait on zotero.org at all.
        local = is_local(zot)
        version = None if local else zot.last_modified_version()
        if not local and "version" not in state and not all_:
            log(
                f"  First run: starting point {'would be ' if dry else ''}recorded (library version {version})."
                " From now on, papers whose highlights change get their notes refreshed."
            )
            if not dry:
                save_state(settings, {"version": version})
            return 0
        masters: dict[str, list[str]] = {}
        parents, touched = changed_items(zot, state.get("version", 0), all_, masters)
        for old, master in follow_merges(known, masters).items():
            log(f"  merged        {old} -> {master}: its note now follows the item it was merged into")
        targets = parents | (touched & set(known)) | (set(state.get("refresh", [])) & set(known))  # refresh: notes Combine notes could not refresh
        names: set[str] | None = None
        try:
            names = lib.all_names()
        except Exception as e:  # noqa: BLE001 - the collection check is best effort
            log(f"  ! collections: {short(e)}")
        if names is not None:
            stale = [k for k in stale_collections(known, names) if k not in targets]
            if stale:
                log(f"  {len(stale)} note(s) link a renamed or moved collection" + (f"; {STALE_PER_RUN} now, the rest next run" if len(stale) > STALE_PER_RUN else ""))
                targets |= set(stale[:STALE_PER_RUN])
        targets -= set(skip)
        log(f"  {len(targets)} paper(s) to check")
        for key in sorted(targets):
            try:
                item = zot.item(key)
                if item["data"].get("deleted"):
                    continue
                statuses = update(zot, lib, item, known, settings, create=False, dry=dry, bbt=bbt)
            except Exception as e:  # noqa: BLE001 - one paper must not stop the run
                log(f"  ! {key}: {short(e)}")
                problems.append((key, str(e) if isinstance(e, HighlightsMissing) else f"The note of Zotero item {key} was not refreshed: {short(e)}"))
                failed = True
                continue
            report(statuses)
            tally(statuses)
        if not dry and not failed:
            if local:
                # every paper was checked: zotero.org's version now is the next web run's starting point (a run
                # with Zotero closed then reads only what changed after it). Asked once, without waiting.
                version = web_version_now(zot)
                if version is None:
                    log("  zotero.org did not answer; its starting point stays as it was, and is asked for again next run")
            # done: the notes Combine notes asked for are cleared
            save_state(settings, {"version": version} if version is not None else {k: v for k, v in state.items() if k == "version"})
    log("  " + (", ".join(f"{v} {k}" for k, v in sorted(counts.items())) or "nothing to do"))
    return 1 if failed else 0
