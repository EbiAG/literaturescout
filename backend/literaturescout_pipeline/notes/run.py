"""
The paper-notes job: every Zotero item tagged with the queue tag, the most
recently added first (new papers go before an older backlog), at most
`max_per_run` model runs per run, the claim / done / failed tag protocol,
a lock and a failure count, log lines the log reader parses, and a run
report with the Zotero write log.

Zotero writes go through `zotero.ZoteroWriter`, so with both permissions
off the job still writes notes and reports every tag change it would have
made. The queue then never empties on its own; the report says so.

With `keys` set (papers picked on the Papers page) the run takes those items
instead of the queue tag, writes at most one note each, skips the reading
pass, and reports each paper through `on_item` as it starts and ends. With
`rewrite` as well, a paper's summary note is written again (Rewrite note):
the reader's My notes is carried over and the old file kept (writer.py).
A paper whose note has no summary yet (made from the reader's highlights)
gets it in that note.

A queue run first puts back in the queue the papers left tagged in progress
for over STUCK_AFTER by a run that did not finish (a crash, a server stopped
mid-paper): one note run at a time works on this computer, and a paper takes
minutes, so a claim that old belongs to no live run.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..llm import LLMSettings, LLMUnavailable, make_llm
from ..scout.fetch import write_json
from ..settings import PipelineSettings
from ..zotero.polite import ZoteroBusy
from ..zotero.writes import ZoteroWriter
from ..zotero_items import Library, citekey_for, item_metadata, local_path
from .owners import NoteOwners, replaced_keys
from .writer import NoteError, NoteSettings, write_note

Log = Callable[[str], None]
STUCK_AFTER = timedelta(hours=1)  # a paper takes minutes; the model's own timeout is 30


@dataclass
class NotesContext:
    paths: PipelineSettings
    llm: LLMSettings
    notes: NoteSettings = field(default_factory=NoteSettings)
    zot: object | None = None  # pyzotero client (injectable)
    write_tags: bool = False
    write_highlights: bool = False
    dry: bool = False
    force: bool = False
    limit: int = 0  # 0 = notes.max_per_run
    log: Log = lambda s: None
    now: Callable[[], datetime] = datetime.now
    llm_factory: Callable = make_llm
    bbt=None  # BetterBibTeX reader (optional)
    bib_fetch=None
    reading: bool = True  # after the queue: notes refreshed for papers whose highlights changed (reading.py)
    keys: list[str] | None = None  # Zotero item keys picked on the Papers page, instead of the queue tag
    on_item: Callable[[str, str, dict], None] | None = None  # (key, "in_progress" | a _process status, detail)
    owners: NoteOwners | None = None  # which paper each note belongs to; scanned once per run
    rewrite: bool = False  # with keys: write the note again over the one the paper has (Rewrite note)
    keep_edits: bool = False  # with rewrite: the note's Key takeaways and tags stay as they are
    refs: object | None = None  # the library's papers, to match the notes' important citations (references.py)

    @property
    def state_dir(self) -> Path:
        return self.paths.state_dir or Path(".")

    @property
    def fails_file(self) -> Path:
        return self.state_dir / "note_failures.json"

    @property
    def failed_dir(self) -> Path:
        return self.state_dir / "failed_notes"

    @property
    def lock_file(self) -> Path:
        return self.state_dir / "queue_run.lock"

    @property
    def report_file(self) -> Path:
        return self.state_dir / "notes_report_latest.json"


class RunStopped(Exception):
    """The model is unavailable: the run stops, nothing counts as a failure."""


def run_notes(ctx: NotesContext) -> dict:
    log = ctx.log
    started = ctx.now()
    report: dict = {"schema": 1, "started": started.isoformat(timespec="seconds"), "finished": None, "dry": ctx.dry, "items": [], "writes": [], "counts": {}}
    if ctx.zot is None:
        log("Zotero credentials are not set; the paper-notes job cannot read the queue.")
        report["error"] = "no Zotero client"
        _finish(ctx, report)
        return report
    ctx.state_dir.mkdir(parents=True, exist_ok=True)
    with _queue_lock(ctx.lock_file) as got:
        if not got:
            log("Another note run is still busy on this machine; skipped.")
            report["error"] = "locked"
            _finish(ctx, report)
            return report
        busy = False
        try:
            _run_queue(ctx, report)
        except ZoteroBusy as e:  # the queue itself could not be read: nothing was claimed
            busy = True
            report["error"] = f"Zotero is busy: {e}"
            log(f"  [stop] {report['error']}")
        if not ctx.keys and not busy and "Zotero is busy" not in str(report.get("error", "")):
            written = _retry_highlights(ctx, report)
            _run_reading(ctx, report, skip=written)
    _finish(ctx, report)
    return report


# ---------------------------------------------------------------- reading --
def _run_reading(ctx: NotesContext, report: dict, skip=()) -> None:
    """The second pass, after the queue: notes refreshed for papers whose
    highlights or Zotero entry changed since the last run, and a note (without
    the summary) for a paper the reader has highlighted that has none (no
    model; the first run only records the library version). A failure here
    is reported, never counted against the notes."""
    if not ctx.reading:
        return
    from .. import reading as reading_notes

    problems: list[tuple[str, str]] = []
    try:
        code = reading_notes.run(ctx.zot, ctx.paths, dry=ctx.dry, log=ctx.log, bbt=ctx.bbt, skip=skip, problems=problems)
        report["reading"] = {"exit": code}
    except Exception as e:  # noqa: BLE001 - the notes are written; the refresh is best effort
        ctx.log(f"[highlights] failed: {str(e)[:300]}")
        report["reading"] = {"exit": 1, "error": str(e)[:300]}
        problems.append(("refresh", f"The highlights pass stopped: {str(e)[:200]}"))
    for key, text in problems:
        _problem(report, f"refresh:{key}" if key != "refresh" else key, text)


def _problem(report: dict, key: str, text: str) -> None:
    """Something that went wrong in a note's run and that a later run can put
    right: a warning of the Paper notes job (pipeline_jobs.notes_outcome)."""
    report.setdefault("problems", []).append({"key": key, "text": text})


RETRY_PER_RUN = 10  # notes whose highlights Zotero refused, written per run


def _retry_highlights(ctx: NotesContext, report: dict) -> list[str]:
    """The model's passages Zotero refused at an earlier run (the note says so,
    layout.RETRY_NOTE), found in the PDF again and written to it now. No model.
    On success the note links the new highlights. Returns the item keys
    written: the highlights pass leaves them out this run (the desktop app
    has them only once it syncs)."""
    if not ctx.write_highlights or ctx.dry:
        return []
    from .. import highlights as hl
    from .. import layout
    from ..categories import BOT, category
    from ..textfiles import read, split_fm
    from ..textfiles import write as write_text
    from ..zotero.local import web_of
    from ..zotero_items import gather

    just_written = {r.get("note") for r in report.get("items", []) if r.get("status") == "written"}  # Zotero refused them minutes ago
    todo = []
    for p in sorted(ctx.paths.notes_dir.glob("*.md")):
        if p.name in just_written:
            continue
        try:
            text, crlf = read(p)
        except (OSError, UnicodeDecodeError):
            continue
        if layout.RETRY_NOTE in text:
            todo.append((p, text, crlf))
    if not todo:
        return []
    log = ctx.log
    log(f"[highlights] {len(todo)} note(s) with highlights Zotero refused before" + (f"; {RETRY_PER_RUN} now, the rest next run" if len(todo) > RETRY_PER_RUN else ""))
    writer = ZoteroWriter(ctx.zot, ctx.paths, False, True, log=log)
    written, waiting = [], 0
    for p, text, crlf in todo[:RETRY_PER_RUN]:
        _marker, att_key, anns = layout.local_annotations(text)
        m = re.search(r"items/([A-Z0-9]+)", split_fm(text)[0] or "")
        if not (att_key and anns and m):
            log(f"  ! {p.name}: the passages or the Zotero item could not be read from the note; left as it is")
            _problem(report, f"highlights:{p.name}", f"{p.stem}: the model's passages could not be read from the note, so they were not added in Zotero.")
            waiting += 1
            continue
        key = m.group(1)
        try:
            item = ctx.zot.item(key)
            pdf, how, found_att = find_pdf(ctx.zot, item, ctx.paths, ctx.paths.staging_dir or ctx.state_dir, log)
            if not pdf or found_att != att_key:
                log(f"  ! {p.name}: its PDF is not on this computer; tried again next run")
                _problem(report, f"highlights:{att_key}", f"{p.stem}: the PDF was not found, so the highlights were not added in Zotero. The next run tries again.")
                waiting += 1
                continue
            passages = [
                {
                    "quote": a["annotationText"],
                    "page": json.loads(a["annotationPosition"])["pageIndex"] + 1,
                    "comment": a["annotationComment"].removeprefix(BOT).strip(),
                    "category": category(a["annotationColor"]),
                }
                for a in anns
            ]
            try:
                located = hl.locate_all(pdf, passages)
            finally:
                if how.startswith("downloaded"):
                    with contextlib.suppress(OSError):
                        os.remove(pdf)
            res = writer.create_highlights(att_key, p.stem, located)
        except Exception as e:  # noqa: BLE001 - one note must not stop the others
            log(f"  ! {p.name}: {str(e)[:200]}; tried again next run")
            _problem(report, f"highlights:{att_key}", f"{p.stem}: the highlights were not added in Zotero ({str(e)[:160]}). The next run tries again.")
            waiting += 1
            continue
        if res is None and writer.highlights_error:
            log(f"  ! {p.name}: Zotero refused the highlights again; tried again next run")
            waiting += 1
            continue
        # written now, or the PDF already has the model's highlights: the note links what Zotero has
        made = [dict(hl.annotation_payload(att_key, r), key=r["key"]) for r in (res or []) if r.get("key")]
        if res is None:
            made = hl.claude_annotations(web_of(ctx.zot), att_key)
        reader = [(att, [a for a in group if layout.for_reading(a)]) for att, group in gather(ctx.zot, item)[1]]
        block = layout.highlights_block([*reader, ({"key": att_key, "data": {"linkMode": ""}}, made)], layout.for_note, p.stem, ctx.paths)
        write_text(p, layout.replace_block(text, layout.H_BEGIN, layout.H_END, block), crlf)
        log(f"  updated       {p.name}: {len(made)} highlight(s) now in Zotero")
        written.append(key)
    report["highlights_retry"] = {"written": len(written), "waiting": waiting + max(len(todo) - RETRY_PER_RUN, 0)}
    report["writes"] = [*report.get("writes", []), *writer.report()]
    return written



# ------------------------------------------------------------------ queue --
def _run_queue(ctx: NotesContext, report: dict) -> None:
    log = ctx.log
    s = ctx.paths
    queue = s.tag_queue
    writer = ZoteroWriter(ctx.zot, s, ctx.write_tags, ctx.write_highlights, dry=ctx.dry, log=log)
    if ctx.keys:
        items = _picked(ctx, report)
        what = "to rewrite" if ctx.rewrite else "picked"
        log(f"{len(ctx.keys)} paper{'' if len(ctx.keys) == 1 else 's'} {what} on the Papers page.")
    else:
        report["released"] = _release_stuck(ctx, writer)
        items = ctx.zot.everything(ctx.zot.top(tag=queue, sort="dateAdded", direction="desc"))
        log(f"{len(items)} item(s) tagged '{queue}'.")
    lib = Library(ctx.zot, s)
    limit = len(ctx.keys) if ctx.keys else ctx.limit or ctx.notes.max_per_run
    fails = _load_fails(ctx.fails_file)
    attempts = 0
    counts = {"written": 0, "failed": 0, "skipped": 0, "no_pdf": 0, "exists": 0, "excluded": 0, "claimed": 0}
    llm = None
    try:
        for item in items:
            if attempts >= limit:
                log(f"  Limit of {limit} model runs reached; the rest wait for the next run.")
                break
            row = {"key": item["key"], "status": None}
            report["items"].append(row)
            _tell(ctx, item["key"], "in_progress", {})
            try:
                status, detail = _process(ctx, item, writer, lib, llm_holder := [llm], fails)
                llm = llm_holder[0]
            except RunStopped as e:
                row.update(status="stopped", detail=str(e))
                report["error"] = str(e)
                log(f"  [stop] {e}")
                _tell(ctx, item["key"], "stopped", {"error": str(e)})
                break
            row.update(status=status, **detail)
            _tell(ctx, item["key"], status, detail)
            if status in ("written", "failed"):
                attempts += 1
            counts[status if status in counts else "skipped"] = counts.get(status if status in counts else "skipped", 0) + 1
            if status == "written":
                fails.pop(item["key"], None)
            elif status == "failed":
                fails[item["key"]] = row["tries"] = fails.get(item["key"], 0) + 1
                if fails[item["key"]] >= ctx.notes.max_fails:
                    row["gave_up"] = True
                    log(f"    [fail] {ctx.notes.max_fails} failed attempts: re-tagging '{s.tag_failed}'")
                    writer.swap_tags(item, detail.get("citekey", ""), remove=[queue, s.tag_claimed], add=[s.tag_failed])
                    fails.pop(item["key"], None)
    finally:
        if not ctx.dry:
            write_json(ctx.fails_file, fails)
        report["writes"] = writer.report()
        report["counts"] = counts
        report["model"] = llm.label if llm else None
        if not ctx.write_tags and counts.get("written"):
            report["note"] = "write_tags is off: the notes were written but the items keep their queue tag; switch it on in Settings → Zotero or re-tag by hand."
    log(f"[paper notes] done: {counts['written']} written, {counts['failed']} failed")


def _process(ctx: NotesContext, item: dict, writer: ZoteroWriter, lib: Library, llm_holder: list, fails: dict) -> tuple[str, dict]:
    s, log = ctx.paths, ctx.log
    citekey, _src = citekey_for(item, ctx.bbt)
    meta = item_metadata(item, citekey, s)
    label = f"{citekey}: {meta['title'][:70]}"
    detail = {"citekey": citekey, "title": meta["title"]}
    tags_now = {t.get("tag") for t in item["data"].get("tags", [])}
    folder = lib.excluded(item)
    if folder:
        log(f"  - {label} -> in the excluded folder '{folder}'; skipped")
        return "excluded", {**detail, "folder": folder}
    # the paper's note, by item key or DOI: never by the file name (a citekey can change)
    owners = _owners(ctx)
    have = owners.summary_of(item["key"], meta.get("doi"), replaced_keys(item))
    if have and not (ctx.force or ctx.rewrite):
        log(f"  = {label} -> note already exists ({have}.md), tagging '{s.tag_done}'")
        writer.swap_tags(item, citekey, remove=[s.tag_queue, s.tag_claimed, *s.tags_cleared_on_done], add=[s.tag_done])
        return "exists", {**detail, "note": f"{have}.md"}
    own = None if have else owners.note_of(item["key"], meta.get("doi"), replaced_keys(item))  # a note without the summary yet: it goes in there
    stem = have or own or owners.free_stem(_safe(citekey), item["key"], meta.get("doi"), exists=lambda st: st in owners.by_stem or (s.notes_dir / f"{st}.md").exists())
    if stem != _safe(citekey) and not own:
        log(f"    [name] {_safe(citekey)}.md is another paper's note; this one is {stem}.md")
    if s.tag_claimed in tags_now and not ctx.force:
        log(f"  ~ {label} -> tagged '{s.tag_claimed}': another run is working on it; skipped")
        return "claimed", detail
    pdf, how, att_key = find_pdf(ctx.zot, item, s, ctx.paths.staging_dir or ctx.state_dir, log)
    if not pdf:
        log(f"  - {label} -> {how}; tag kept, retried next run")
        return "no_pdf", {**detail, "reason": how}
    if ctx.dry:
        log(f"  ~ would write {label} (PDF {how})")
        return "dry", {**detail, "pdf": how}
    if llm_holder[0] is None:
        try:
            llm_holder[0] = ctx.llm_factory(ctx.llm, task="notes")
        except LLMUnavailable as e:
            raise RunStopped(f"model unavailable: {e}") from e
    llm = llm_holder[0]
    restore = [s.tag_queue] if s.tag_queue in tags_now else []
    writer.swap_tags(item, citekey, remove=[s.tag_queue], add=[s.tag_claimed])
    log(f"  > {label} (PDF {how}) -> {llm.label} ..." + (f" rewriting {have}.md" if have else f" the summary into {own}.md" if own else ""))
    try:
        res = write_note(llm, pdf, meta, s, ctx.notes, item=item, zot=ctx.zot, lib=lib, att_key=att_key, writer=writer, force=ctx.force or ctx.rewrite or bool(own), log=log, bib_fetch=ctx.bib_fetch, stem=stem, keep_edits=ctx.rewrite and ctx.keep_edits, refs=ctx.refs)
    except NoteError as e:
        kept = bool(e.answers) and keep_failed_answer(ctx.failed_dir, {"citekey": citekey, "zotero_key": item["key"], "time": ctx.now().isoformat(timespec="seconds"), "model": llm.label, "error": str(e), "missing": e.missing, "answers": e.answers})
        log(f"    [fail] {str(e)[:300]}" + (" (answer kept for checking)" if kept else ""))
        writer.swap_tags(item, citekey, remove=[s.tag_claimed], add=restore)
        return "failed", {**detail, "error": str(e)[:300]}
    except LLMUnavailable as e:
        writer.swap_tags(item, citekey, remove=[s.tag_claimed], add=restore)
        raise RunStopped(f"model unavailable: {e}") from e
    except ZoteroBusy as e:  # after every wait: stop the run, the paper keeps its place in the queue
        writer.swap_tags(item, citekey, remove=[s.tag_claimed], add=restore)
        raise RunStopped(f"Zotero is busy: {e}") from e
    except BaseException:
        writer.swap_tags(item, citekey, remove=[s.tag_claimed], add=restore)
        raise
    finally:
        if how.startswith("downloaded"):
            with contextlib.suppress(OSError):
                os.remove(pdf)
    owners.add(stem, item["key"], meta.get("doi"))
    writer.swap_tags(item, citekey, remove=[s.tag_queue, s.tag_claimed, s.tag_failed, *s.tags_cleared_on_done], add=[s.tag_done])
    with contextlib.suppress(OSError):
        (ctx.failed_dir / f"{_safe(citekey)}.json").unlink(missing_ok=True)
    return "written", {**detail, "note": res.path.name if res.path else None, "seconds": res.seconds, "passages": res.passages, "located": res.located, "highlights_in_zotero": res.highlights_in_zotero, "tags": res.tags, "truncated": res.truncated}


def _release_stuck(ctx: NotesContext, writer: ZoteroWriter) -> list[str]:
    """Papers tagged in progress for over STUCK_AFTER go back in the queue
    (Zotero's dateModified is the claim's time: a tag change sets it).
    Returns their keys. A paper whose note was written before the crash is
    then found to have it and tagged done."""
    s = ctx.paths
    stuck = ctx.zot.everything(ctx.zot.top(tag=s.tag_claimed))
    now = datetime.now(UTC)
    out = []
    for item in stuck:
        modified = item["data"].get("dateModified") or ""
        try:
            when = datetime.fromisoformat(modified)
        except ValueError:
            continue
        if now - when < STUCK_AFTER:
            continue  # perhaps another tool's run, still going
        citekey, _ = citekey_for(item, ctx.bbt)
        ctx.log(f"  [stuck] {citekey}: tagged '{s.tag_claimed}' since {modified[:16].replace('T', ' ')} UTC by a run that did not finish; back to '{s.tag_queue}'")
        writer.swap_tags(item, citekey, remove=[s.tag_claimed], add=[s.tag_queue])
        out.append(item["key"])
    return out


def _picked(ctx: NotesContext, report: dict) -> list[dict]:
    """The picked items, fetched by key (fresh tags). A key Zotero does not
    know, or one that is not a paper, is reported and left out."""
    out = []
    for key in ctx.keys or []:
        try:
            item = ctx.zot.item(key)
        except Exception as e:  # noqa: BLE001 - one missing item does not stop the others
            item, why = None, f"not found in Zotero ({str(e)[:120]})"
        else:
            why = "not a paper" if item["data"].get("itemType") in ("attachment", "note", "annotation") else ""
        if item is None or why:
            ctx.log(f"  - {key} -> {why}; skipped")
            report["items"].append({"key": key, "status": "missing", "reason": why})
            _tell(ctx, key, "missing", {"reason": why})
            continue
        out.append(item)
    return out


def _owners(ctx: NotesContext) -> NoteOwners:
    if ctx.owners is None:
        ctx.owners = NoteOwners.scan(ctx.paths.notes_dir, ctx.paths.reading_suffix)
    return ctx.owners


def _tell(ctx: NotesContext, key: str, state: str, detail: dict) -> None:
    if ctx.on_item is None:
        return
    try:
        ctx.on_item(key, state, detail)
    except Exception:  # noqa: BLE001, S110 - the page's progress never stops a run
        pass


def preflight(zot, item: dict, settings: PipelineSettings, lib: Library | None = None, owners: NoteOwners | None = None, rewrite: bool = False) -> str:
    """Why the run would not write this item's note now, or ''. The checks of
    `_process` before the model, in its order, with the PDF only looked up:
    a PDF stored on zotero.org counts (the run downloads it). With `rewrite`
    the paper must have a note instead."""
    s = settings
    lib = lib or Library(zot, s)
    folder = lib.excluded(item)
    if folder:
        return f"In an excluded collection ({folder})"
    owners = owners or NoteOwners.scan(s.notes_dir, s.reading_suffix)
    d = item["data"]
    doi = d.get("DOI") or next((ln.split(":", 1)[1] for ln in (d.get("extra") or "").splitlines() if ln.lower().startswith("doi:")), None)
    has = owners.summary_of(item["key"], doi, replaced_keys(item))
    if has and not rewrite:
        return "Has a note"
    if rewrite and not has:
        return "Has no note to rewrite"
    tags = {t.get("tag") for t in item["data"].get("tags", [])}
    if s.tag_claimed in tags:
        return "In progress: another run is writing it"
    return pdf_missing(zot, item, s)


def pdf_missing(zot, item: dict, settings: PipelineSettings) -> str:
    """'' when `find_pdf` would find a PDF (on this computer, or stored on
    zotero.org to download), else why not."""
    try:
        children = zot.children(item["key"])
    except Exception as e:  # noqa: BLE001
        return f"Could not list the attachments ({str(e)[:120]})"
    pdfs = [c for c in children if c["data"].get("itemType") == "attachment" and "pdf" in (c["data"].get("contentType") or "").lower()]
    if not pdfs:
        return "No PDF attached"
    if any(local_path(c, settings) or c["data"].get("linkMode", "").startswith("imported") for c in pdfs):
        return ""
    return "PDF not on this computer yet: open Zotero to download it."


# -------------------------------------------------------------- the PDF --
def find_pdf(zot, item: dict, settings: PipelineSettings, download_dir: Path, log: Log) -> tuple[str | None, str, str | None]:
    """(path, how, attachment key) or (None, reason, None). No WebDAV:
    local storage, linked file, then a
    download from Zotero storage into `download_dir`."""
    try:
        children = zot.children(item["key"])
    except Exception as e:  # noqa: BLE001
        return None, f"could not list attachments ({str(e)[:120]})", None
    pdfs = [c for c in children if c["data"].get("itemType") == "attachment" and "pdf" in (c["data"].get("contentType") or "").lower()]
    pdfs.sort(key=lambda c: ("supp" in (c["data"].get("title", "") + c["data"].get("filename", "")).lower(), c["data"].get("dateAdded", "")))
    for c in pdfs:
        p = local_path(c, settings)
        if p:
            return p, "local" if c["data"].get("linkMode", "").startswith("imported") else "linked", c["key"]
        if c["data"].get("linkMode", "").startswith("imported"):
            folder = Path(settings.zotero_data_dir) / "storage" / c["key"]
            found = sorted(folder.glob("*.pdf")) if folder.is_dir() else []
            if found:
                return str(found[0]), "local", c["key"]
    for c in pdfs:
        if not c["data"].get("linkMode", "").startswith("imported"):
            continue
        name = f"_download_{c['key']}.pdf"
        try:
            Path(download_dir).mkdir(parents=True, exist_ok=True)
            zot.dump(c["key"], name, str(download_dir))
            out = Path(download_dir) / name
            if out.exists() and out.stat().st_size > 1000:
                return str(out), "downloaded", c["key"]
        except Exception as e:  # noqa: BLE001
            log(f"    [pdf] download from Zotero storage failed: {str(e)[:120]}")
    if not pdfs:
        return None, "no PDF attached", None
    return None, "PDF not on this computer yet: open Zotero to download it.", None


# --------------------------------------------------------------- helpers --
def _load_fails(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


FAILED_KEEP = 50


def keep_failed_answer(folder: Path, record: dict, keep: int = FAILED_KEEP) -> bool:
    """Write a refused note's answers to `<folder>/<citekey>.json` (replacing
    an earlier one for the same paper) and keep only the `keep` newest files.
    False when the file could not be written."""
    try:
        write_json(folder / f"{_safe(record['citekey'])}.json", record)
    except OSError:
        return False
    with contextlib.suppress(OSError):
        files = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        for old in files[keep:]:
            old.unlink(missing_ok=True)
    return True


def _finish(ctx: NotesContext, report: dict) -> None:
    report["finished"] = ctx.now().isoformat(timespec="seconds")
    try:
        write_json(ctx.report_file, report)
    except OSError as e:
        ctx.log(f"  [!] Could not write the notes report: {e}")


@contextlib.contextmanager
def _queue_lock(path: Path):
    """One queue run at a time on this machine (an OS lock the process holds)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    f = open(path, "a+")  # noqa: SIM115 - closed below
    try:
        if os.name == "nt":
            import msvcrt

            try:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                yield False
                return
            try:
                yield True
            finally:
                f.seek(0)
                with contextlib.suppress(OSError):
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                yield False
                return
            try:
                yield True
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
    finally:
        f.close()


def _safe(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*\s]+', "_", s).strip("._") or "paper"
