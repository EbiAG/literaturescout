"""
One paper -> one summary note: extract the text, ask the configured model
for the note as JSON, render the template, locate the passages in the PDF,
build the Highlights block (in Zotero when allowed, in the note alone
otherwise), and write the file through the shared note layout.
"""

from __future__ import annotations

import glob
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .. import highlights as hl
from .. import layout
from ..categories import BOT, CATEGORIES, highlight_tag
from ..llm import LLM, LLMError, parse_json
from ..llm.jsonrepair import JSONRepairError
from ..settings import PipelineSettings
from ..tag_style import british_name, british_tag
from ..textfiles import split_fm
from ..textfiles import write as write_text
from ..zotero_items import Library, gather
from . import evidence, pdftext, prompts, references, render

Log = Callable[[str], None]
LINK_RE = re.compile(r"\[\[([^\]|#]+)")
CITEKEY_LIKE = re.compile(r"^[a-z][a-z0-9.-]*_(\d{4}[a-z]?|nd)$")


class NoteError(Exception):
    """The note could not be written; the message is for the log. `answers`
    holds the model's raw answers to the note request when it answered
    (`{"ask": "first" | "retry", "text": ...}`), `missing` the parts the
    kept answer lacked."""

    def __init__(self, message: str, answers: list[dict] | None = None, missing: list[str] | None = None):
        super().__init__(message)
        self.answers: list[dict] = answers or []
        self.missing: list[str] = missing or []


@dataclass
class NoteSettings:
    max_per_run: int = 10
    max_fails: int = 3
    highlights: bool = True  # ask for passages and build the Highlights block
    max_paper_tokens: int = 24000  # paper text budget (the model's window minus the instructions and the answer)
    concepts_limit: int = 200
    topics_limit: int = 150  # topics used on two or more notes, offered for reuse
    instructions: str = ""  # a user's own instruction template; empty = prompts.INSTRUCTIONS
    interests: list[str] = field(default_factory=list)  # the interests' names (Settings → Interests), named in the opening line


@dataclass
class NoteResult:
    citekey: str
    path: Path | None = None
    tags: list[str] = field(default_factory=list)
    seconds: float = 0.0
    model: str = ""
    passages: int = 0
    located: int = 0
    evidence_found: int = 0  # findings and claims whose quote was found in the PDF
    evidence_checked: int = 0  # findings and claims that gave a quote
    highlights_in_zotero: int | None = None  # None = not written to Zotero
    truncated: bool = False
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    warnings: list[str] = field(default_factory=list)


def existing_concepts(notes_dir: Path, limit: int = 200) -> list[str]:
    """Concept links used in the Keywords sections of existing notes, most used first,
    in British spelling (an old American name is offered as the British one)."""
    counts: dict[str, int] = {}
    for path in glob.glob(os.path.join(str(notes_dir), "*.md")):
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        in_kw = False
        for line in text.splitlines():
            if line.startswith("#"):
                in_kw = "keywords" in line.lower()
                continue
            if in_kw:
                for name in LINK_RE.findall(line):
                    name = name.strip()
                    if name and not CITEKEY_LIKE.search(name):
                        name = british_name(name)
                        counts[name] = counts.get(name, 0) + 1
    return sorted(counts, key=lambda n: (-counts[n], n.lower()))[:limit]


def existing_topics(notes_dir: Path, limit: int = 150, min_notes: int = 2) -> list[tuple[str, int]]:
    """The topics (`topics:` in the frontmatter) used on at least `min_notes`
    notes, with their counts, most used first. The writer offers them for
    reuse so the vocabulary stops drifting. Counted under their British spelling
    (tag_style), so an old American tag is offered as the British one."""
    counts: dict[str, int] = {}
    for path in glob.glob(os.path.join(str(notes_dir), "*.md")):
        try:
            text = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        fm_raw, _ = split_fm(text.replace("\r\n", "\n"))
        if not fm_raw:
            continue
        _order, blocks = layout.fm_blocks(fm_raw)
        for t in {british_tag(x) for x in layout.fm_list(blocks, "topics")}:
            counts[t] = counts.get(t, 0) + 1
    ranked = sorted(((t, n) for t, n in counts.items() if n >= min_notes), key=lambda x: (-x[1], x[0]))
    return ranked[:limit]


def topics_for_prompt(notes_dir: Path, limit: int) -> str:
    items = existing_topics(notes_dir, limit)
    return ", ".join(f"{t} ({n})" for t, n in items) if items else "(none shared yet)"


def prompt_metadata(meta: dict) -> dict:
    return {k: meta.get(k) for k in ("title", "authors", "year", "publisher", "doi") if meta.get(k)} | ({"zotero_tags": meta["zotero_tags"]} if meta.get("zotero_tags") else {})


def source_of(llm: LLM) -> str:
    """The `summary_source` value: the model family, so notes can be told apart."""
    name = f"{llm.label} {llm.model}".lower()
    for key in ("claude", "gemini", "codex", "gpt", "qwen", "llama", "mistral", "deepseek"):
        if key in name:
            return "openai" if key in ("codex", "gpt") else key
    return "llm"


# ------------------------------------------------------------------ main --
def write_note(
    llm: LLM,
    pdf_path: str | Path,
    meta: dict,
    settings: PipelineSettings,
    note_settings: NoteSettings | None = None,
    item: dict | None = None,
    zot=None,
    lib: Library | None = None,
    att_key: str | None = None,
    writer=None,
    out_dir: Path | None = None,
    force: bool = False,
    log: Log = lambda s: None,
    today: date | None = None,
    bib_fetch=None,
    stem: str | None = None,
    keep_edits: bool = False,
    refs=None,
) -> NoteResult:
    """Write `<citekey>.md` (or `<stem>.md` when the caller picked the name:
    the citekey's file belongs to another paper). `meta` is
    `zotero_items.item_metadata(...)` or, for a PDF outside Zotero, a dict
    with at least `citekey`. `writer` is a `zotero.ZoteroWriter` (its
    permissions decide what reaches Zotero). When the note exists (`force`):
    a rewrite keeps the reader's My notes, and with `keep_edits` the note's
    Key takeaways and tags as well; a note without the summary yet gets it,
    and what the reader wrote there goes under My notes. Either way
    `created:` and the reader's own frontmatter fields stay."""
    ns = note_settings or NoteSettings()
    system = prompts.system_for(ns.interests)
    out_dir = Path(out_dir or settings.notes_dir)
    citekey = meta["citekey"]
    path = out_dir / f"{stem or _safe(citekey)}.md"
    if path.exists() and not force:
        raise NoteError(f"{path.name} exists (force overwrites)")
    res = NoteResult(citekey=citekey, model=llm.label)
    t0 = time.monotonic()

    paper = pdftext.extract(str(pdf_path), ns.max_paper_tokens)
    res.truncated = paper.truncated or paper.references_dropped
    if paper.notes:
        log(f"    [pdf] {len(paper.pages)} pages, ~{paper.tokens} tokens sent; {'; '.join(paper.notes)}")
    concepts = existing_concepts(out_dir, ns.concepts_limit)
    prompt = (ns.instructions or prompts.INSTRUCTIONS).format(
        metadata=json.dumps(prompt_metadata(meta), ensure_ascii=False),
        concepts=", ".join(concepts) or "(no notes yet)",
        topics=topics_for_prompt(out_dir, ns.topics_limit),
        paper=paper.text,
    )

    answers: list[dict] = []
    missing: list[str] = []
    try:
        data = _ask_json(llm, prompt, prompts.NOTE_SCHEMA, res, log, what="note", keep=answers, ask="first", system=system)
        missing = render.check(data)
        if missing:
            log(f"    [note] answer lacks {', '.join(missing)}; asking once more")
            data2 = _ask_json(llm, prompt + "\n\nYour previous answer lacked: " + ", ".join(missing) + ". Fill every field.", prompts.NOTE_SCHEMA, res, log, what="note", soft=True, keep=answers, ask="retry", system=system)
            # the retry unless it lacks more whole sections than the first answer
            if data2 is not None and len(_sections(render.check(data2))) <= len(_sections(missing)):
                data = data2
            missing = render.check(data)
            if _sections(missing):
                raise NoteError("the model's note lacks " + ", ".join(missing))
            if missing:
                data = render.fill(data, missing)
                log(f"    [note] filled missing {', '.join(missing)}")
    except NoteError as e:
        e.answers, e.missing = e.answers or answers, e.missing or missing
        raise
    if item is None and not meta.get("title"):
        guessed = render.meta_from_note(data, citekey)
        if guessed:
            meta = {**meta, **{k: v for k, v in guessed.items() if v}}
            meta.setdefault("alias", f"{citekey} {meta.get('title', '')}".strip())
    res.evidence_found, res.evidence_checked = evidence.locate(str(pdf_path), data)
    if res.evidence_checked:
        log(f"    [sources] {res.evidence_found}/{res.evidence_checked} quotes of findings and claims found in the PDF")
    # each important citation looked up in the library: its real citekey, or plain text (references.py)
    for c in data.get("citations") or []:
        if isinstance(c, dict):
            c["_ref"] = references.resolve(c, refs)
    takeaways, rest = render.body(data, att_key)
    res.tags = render.tags(data)
    if keep_edits and path.exists():
        takeaways, res.tags = _kept_edits(path, takeaways, res.tags, log)

    # ---- passages and highlights ----
    located: list[dict] = []
    zres: list[dict] | None = None
    refused = False  # Zotero refused the highlights: the next run writes them
    if ns.highlights:
        passages = hl.clean_passages(data.get("passages"))
        if not passages:
            pdata = _ask_json(llm, prompts.PASSAGES_INSTRUCTIONS.format(paper=paper.text), prompts.PASSAGES_SCHEMA, res, log, what="passages", soft=True, system=system)
            passages = hl.clean_passages((pdata or {}).get("passages"))
        res.passages = len(passages)
        if passages:
            located = hl.locate_all(str(pdf_path), passages)
            res.located = sum(1 for r in located if r["found"])
            log(f"    [highlights] {res.located}/{len(located)} passages found in the PDF")
            if writer is not None and att_key:
                zres = writer.create_highlights(att_key, citekey, located, force=force)
                if zres is not None:
                    res.highlights_in_zotero = sum(1 for r in zres if r.get("key"))
                else:
                    refused = bool(getattr(writer, "highlights_error", None))

    # ---- assemble ----
    notes_ = gather(zot, item)[0] if (zot is not None and item is not None) else []
    zblock = layout.zotero_block(zot, lib, item, meta, notes_, bib_fetch)
    fm = layout.frontmatter(meta, item, source_of(llm), settings, model=llm.model, topics=res.tags, old_raw=_old_frontmatter(path), today=today)
    fm += "\nsummary_input: text" + (" (truncated)" if res.truncated else "")
    if res.evidence_checked:
        fm += f"\nevidence: {res.evidence_found}/{res.evidence_checked}"
    groups = gather(zot, item)[1] if (zot is not None and item is not None) else []  # every highlight on the PDF, the reader's too
    if zres is not None:
        hblock = layout.highlights_block(groups, layout.for_note, citekey, settings)
        missed = layout.missed_list(zres)
    else:
        # the new passages are not on the PDF: the model's earlier ones there would stand beside them
        hblock = local_highlights_block(located, att_key, citekey, settings, [(att, [a for a in anns if layout.for_reading(a)]) for att, anns in groups], retry=refused)
        missed = layout.missed_list([{**r, "key": None} for r in located if not r["found"]]) if any(not r["found"] for r in located) else ""
    text = layout.summary_note(fm, meta, item, zblock, takeaways, hblock, missed, rest)
    out_dir.mkdir(parents=True, exist_ok=True)
    if path.exists():  # a rewrite, or the summary for a note without one: the reader's text goes on, the old file is kept
        text = _rewrite(path, text, settings, log)
    write_text(path, text, crlf=False)
    res.path = path
    res.seconds = round(time.monotonic() - t0, 1)
    log(f"    [ok] {path.name} written in {res.seconds:.0f}s")
    return res


def local_highlights_block(located: list[dict], att_key: str | None, citekey: str, settings: PipelineSettings, groups=(), retry: bool = False) -> str:
    """The Highlights block from located passages that were not written to
    Zotero, with the highlights the PDF has in Zotero (`groups`): same
    boxes, the page link opens the PDF page in Zotero when the attachment is
    known. `retry`: Zotero refused them, and the next run writes them
    (notes.run._retry_highlights)."""
    anns = []
    for i, r in enumerate(located):
        if not r.get("found"):
            continue
        anns.append(
            {
                "key": f"local{i}",
                "itemType": "annotation",
                "annotationType": "highlight",
                "annotationText": r["text"],
                "annotationComment": f"{BOT} {r['comment']}".strip(),
                "annotationColor": CATEGORIES[r["category"]][0],
                "annotationPageLabel": r["page_label"],
                "annotationSortIndex": r["sort_index"],
                "annotationPosition": json.dumps({"pageIndex": r["page_index"], "rects": r["rects"]}),
                "tags": [{"tag": highlight_tag()}],
            }
        )
    return layout.local_block(groups, att_key, anns, layout.RETRY_NOTE if retry else layout.LOCAL_NOTE, layout.for_note, citekey, settings)


# --------------------------------------------------------------- helpers --
def _sections(missing: list[str]) -> list[str]:
    """The whole sections in a `render.check` list (sub-parts carry a dot)."""
    return [m for m in missing if "." not in m]


TAKEAWAYS_RE = re.compile(r"^## Key takeaways[^\n]*\n(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)
KEEP_DAYS = 30  # copies of rewritten notes older than this are deleted at the next rewrite


def _kept_edits(path: Path, takeaways: str, tags: list[str], log: Log) -> tuple[str, list[str]]:
    """The old note's Key takeaways and tags (topics), which the reader may
    have edited, in place of the model's new ones; a part the old note lacks
    keeps the new one."""
    try:
        old = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return takeaways, tags
    m = TAKEAWAYS_RE.search(old)
    old_takeaways = m.group(1).strip() if m else ""
    fm_raw, _ = split_fm(old)
    old_tags = layout.fm_list(layout.fm_blocks(fm_raw)[1], "topics") if fm_raw else []
    log("    [rewrite] 'Key takeaways' and tags kept")
    return old_takeaways or takeaways, old_tags or tags


MY_NOTES_RE = re.compile(r"^## My notes[^\n]*\n.*?(?=^## |\Z)", re.MULTILINE | re.DOTALL)
REPLACED_DIR = "replaced_notes"


def _old_frontmatter(path: Path) -> str:
    """The existing note's frontmatter, for `created:` and the reader's own
    fields (the managed ones are written fresh); '' for a new note."""
    try:
        fm_raw, _ = split_fm(path.read_text(encoding="utf-8").replace("\r\n", "\n"))
    except (OSError, UnicodeDecodeError):
        return ""
    order, blocks = layout.fm_blocks(fm_raw)
    return "\n".join(ln for k in order if k not in WRITER_KEYS for ln in blocks[k])


WRITER_KEYS = ("summary_input", "evidence")  # front-matter keys the writer adds itself on every write


def _rewrite(path: Path, text: str, settings: PipelineSettings, log: Log) -> str:
    """The new text with the reader's own text at its end: the old note's
    `## My notes` section, or, for a note without the model's summary,
    everything the reader wrote in it (`layout.readers_text`) as My notes.
    The old file is copied to <state_dir>/replaced_notes first. Everything
    else the old note had is the model's or Zotero's and is written again."""
    try:
        old = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return text
    fill = not layout.has_summary(split_fm(old.replace("\r\n", "\n"))[0])
    if settings.state_dir is not None:
        keep = settings.state_dir / REPLACED_DIR / f"{path.stem}_{time.strftime('%Y%m%d-%H%M%S')}.md"
        try:
            keep.parent.mkdir(parents=True, exist_ok=True)
            keep.write_bytes(path.read_bytes())
            log(f"    [{'note' if fill else 'rewrite'}] the previous note is kept as {REPLACED_DIR}/{keep.name} in the app folder")
        except OSError as e:
            raise NoteError(f"the previous note could not be kept ({e}); not written") from e
        _prune(keep.parent, log)
    if fill:
        mine = layout.readers_text(old)
        if not mine or MY_NOTES_RE.search(text):
            return text
        log("    [note] what you wrote in the note is kept under My notes")
        return text.rstrip("\n") + "\n\n## My notes\n\n" + mine + "\n"
    m = MY_NOTES_RE.search(old.replace("\r\n", "\n"))
    if m and not MY_NOTES_RE.search(text):
        log("    [rewrite] My notes kept")
        return text.rstrip("\n") + "\n\n" + m.group(0).rstrip("\n") + "\n"
    return text


def _prune(folder: Path, log: Log) -> None:
    """Copies of rewritten notes older than KEEP_DAYS go."""
    cutoff = time.time() - KEEP_DAYS * 86400
    gone = 0
    for f in folder.glob("*.md"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                gone += 1
        except OSError:
            continue
    if gone:
        log(f"    [rewrite] {gone} cop{'y' if gone == 1 else 'ies'} older than {KEEP_DAYS} days deleted from {REPLACED_DIR}")


def _ask_json(llm: LLM, prompt: str, schema: dict, res: NoteResult, log: Log, what: str, soft: bool = False, keep: list[dict] | None = None, ask: str = "", system: str | None = None) -> dict | None:
    """One call plus one retry on unparseable JSON. soft=True returns None
    instead of raising. `keep` collects each raw answer as {"ask", "text"}."""
    last: Exception | None = None
    for attempt in (1, 2):
        try:
            reply = llm.complete(system or prompts.system_for(), prompt, schema)
        except LLMError as e:
            if soft:
                log(f"    [{what}] {e}")
                return None
            raise NoteError(str(e)) from e
        res.calls += 1
        res.prompt_tokens += reply.prompt_tokens or 0
        res.completion_tokens += reply.completion_tokens or 0
        if keep is not None:
            keep.append({"ask": ask, "text": reply.text})
        try:
            data = parse_json(reply.text, dict)
            return data
        except JSONRepairError as e:
            last = e
            log(f"    [{what}] answer {attempt} was not JSON ({str(e)[:80]})")
    if soft:
        return None
    raise NoteError(f"the model's {what} was not JSON twice: {last}")


def _safe(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*\s]+', "_", s).strip("._") or "paper"
