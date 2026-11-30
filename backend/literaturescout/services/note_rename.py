"""
Rename notes to their citekeys.

A note's file name is the citekey it was written under. After a clean-up
the citekey in Zotero can differ (a merge took away a stray `a`, an author or
a year was fixed). `plan` lists the notes whose file name differs from the
citekey their Zotero item has now; `apply` renames the chosen ones in one
step, with the job runner held (no note run writes meanwhile):

- the note file (summary and reading note: `<key>.md`, `<key>_reading.md`);
- `citekey:` and `aliases:` in its frontmatter;
- the image highlights named after the citekey (`<key>_p<page>_<id>.png`)
  and their embeds;
- every `[[old name]]` link in the notes and digests folders.

It also lists the links to papers that have no note whose citekey changed in
Zotero (recorded at each refresh of the app's copy, services/zotero.py):
`[[old]]` becomes `[[new]]` (`relinks`). One is offered only while links to
the old citekey exist and no other paper has taken it.

A target name another note already has is not taken (that note may be
renamed first: run it again). A file changed on disk while it is being
rewritten is left alone and reported. Nothing outside the notes and digests
folders is touched.
"""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel

from ..config import Config
from .note_edit import EditConflict, read_note, write_note
from .notes_index import NotesIndex
from .zotero import ZoteroService


class Rename(BaseModel):
    stem: str  # the file name now, without .md
    new: str  # the file name it gets
    title: str
    zotero_key: str | None
    links: int = 0  # [[links]] to it in the notes and digests folders
    images: int = 0  # image highlights named after the old citekey
    problem: str | None = None  # why it is not renamed now


class Relink(BaseModel):
    old: str  # the citekey the links use
    new: str  # the paper's citekey now
    title: str
    links: int


class RenamePlan(BaseModel):
    renames: list[Rename]  # ready
    skipped: list[Rename]  # with a problem
    relinks: list[Relink] = []  # links to papers without a note whose citekey changed


class RenameResult(BaseModel):
    renamed: int
    links: int  # links rewritten (renamed notes' and relinked papers')
    relinked: int = 0
    images: int
    problems: list[str]


def _safe(s: str) -> str:
    from literaturescout_pipeline.notes.run import _safe as safe

    return safe(s)


def _base(stem: str, suffix: str) -> str:
    return stem[: -len(suffix)] if suffix and stem.endswith(suffix) else stem


def _link_re(names: list[str]) -> re.Pattern | None:
    """`[[name]]`, `[[name|text]]`, `[[name#part]]`, `[[name^block]]` for any of `names`."""
    if not names:
        return None
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(r"(\[\[)(" + alt + r")(?=[\]|#^])")


def _md_files(config: Config) -> list[Path]:
    out: list[Path] = []
    for d in {config.notes_dir, config.digests_dir}:
        if d and Path(d).is_dir():
            out += sorted(Path(d).glob("*.md"))
    return out


def _suffix(config: Config) -> str:
    from .pipeline_jobs import pipeline_settings

    return pipeline_settings(config).reading_suffix


def plan(config: Config, notes: NotesIndex, zotero: ZoteroService) -> RenamePlan:
    suffix = _suffix(config)
    items = zotero.items if zotero.available else {}
    merged = {old: it for it in items.values() for old in it.replaces}
    wanted: list[Rename] = []
    for n in notes.all():
        it = (items.get(n.zotero_key) or merged.get(n.zotero_key)) if n.zotero_key else None
        if it is None or not it.citekey:
            continue  # not in Zotero (or no key there): nothing to follow
        new_base = _safe(it.citekey)
        new = new_base + (suffix if n.reading_file else "")
        if new != n.stem:
            wanted.append(Rename(stem=n.stem, new=new, title=n.title or n.stem, zotero_key=it.key))
    relinks = _relinks(config, notes, zotero, items)
    if not wanted:
        return RenamePlan(renames=[], skipped=[], relinks=relinks)

    folder = Path(config.notes_dir)
    sources = {r.stem for r in wanted}
    targets: dict[str, int] = {}
    for r in wanted:
        targets[r.new] = targets.get(r.new, 0) + 1
    ready, skipped = [], []
    for r in wanted:
        if targets[r.new] > 1:
            r.problem = "Two notes would get this name"
        elif (folder / f"{r.new}.md").exists():
            r.problem = (
                "Another note has this name and is renamed in this step; rename again afterwards"
                if r.new in sources
                else f"{r.new}.md is another paper's note"
            )
        (skipped if r.problem else ready).append(r)

    # what changes with them: links and images
    link = _link_re([r.stem for r in ready])
    counts: dict[str, int] = {}
    if link:
        for path in _md_files(config):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            for m in link.finditer(text):
                counts[m.group(2)] = counts.get(m.group(2), 0) + 1
    images = _images(config)
    for r in ready:
        r.links = counts.get(r.stem, 0)
        if not r.stem.endswith(suffix):
            r.images = len(images.get(_base(r.stem, suffix), []))
    return RenamePlan(renames=ready, skipped=skipped, relinks=relinks)


def _relinks(config: Config, notes: NotesIndex, zotero: ZoteroService, items: dict) -> list[Relink]:
    """Papers without a note whose citekey changed, while links to the old one remain."""
    if not items:
        return []
    current = {it.citekey for it in items.values() if it.citekey}
    stems = {n.stem for n in notes.all()}
    olds: dict[str, str] = {}  # old citekey -> item key (the latest change wins)
    for ch in getattr(zotero, "citekey_changes", list)():
        if ch.get("old") and ch.get("key"):
            olds[ch["old"]] = ch["key"]
    want: dict[str, tuple[str, str]] = {}
    for old, key in olds.items():
        it = items.get(key)
        if it is None or not it.citekey or it.citekey == old or old in current or old in stems:
            continue  # gone, back to the old key, another paper has it now, or a note's name (renames handle those)
        want[old] = (it.citekey, it.title or it.citekey)
    link = _link_re(list(want))
    if not link:
        return []
    counts: dict[str, int] = {}
    for path in _md_files(config):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in link.finditer(text):
            counts[m.group(2)] = counts.get(m.group(2), 0) + 1
    return [Relink(old=o, new=n, title=title, links=counts[o]) for o, (n, title) in sorted(want.items()) if counts.get(o)]


def _images(config: Config) -> dict[str, list[Path]]:
    """Image highlights by the citekey they are named after (`<key>_p<page>_<id>.png`)."""
    out: dict[str, list[Path]] = {}
    att = Path(config.attachments_dir)
    if att.is_dir():
        for p in att.glob("*_p*_*.png"):
            m = re.match(r"(.+)_p\d+_[A-Z0-9]+$", p.stem)
            if m:
                out.setdefault(m.group(1), []).append(p)
    return out


def apply(config: Config, notes: NotesIndex, zotero: ZoteroService, stems: list[str], relinks: list[str] = ()) -> RenameResult:
    """Rename the notes in `stems` that are still ready in a fresh plan, and
    rewrite the links of the `relinks` (old citekeys) still offered."""
    from .notes_folder import MOVING

    if MOVING.is_set():
        raise EditConflict("The notes folder is being moved. Try again once the app has restarted.")
    suffix = _suffix(config)
    fresh = plan(config, notes, zotero)
    chosen = [r for r in fresh.renames if r.stem in set(stems)]
    problems = [f"{r.stem}: {r.problem}" for r in fresh.skipped if r.stem in set(stems)]
    folder = Path(config.notes_dir)
    done: list[Rename] = []
    for r in chosen:
        src, dst = folder / f"{r.stem}.md", folder / f"{r.new}.md"
        try:
            if dst.exists():
                problems.append(f"{r.stem}: {dst.name} exists")
                continue
            src.rename(dst)
            done.append(r)
        except OSError as e:
            problems.append(f"{r.stem}: {e}")

    # frontmatter of the renamed notes: citekey and aliases follow the file
    for r in done:
        path = folder / f"{r.new}.md"
        old_b, new_b = _base(r.stem, suffix), _base(r.new, suffix)
        try:
            text, nl, mtime = read_note(path)
            out = _frontmatter_key(text, old_b, new_b)
            if out != text:
                write_note(path, out, nl, mtime)
        except (OSError, EditConflict) as e:
            problems.append(f"{r.new}: frontmatter not updated ({e})")

    # images named after the old citekey
    images = 0
    bases = {_base(r.stem, suffix): _base(r.new, suffix) for r in done}  # a paper's summary and reading note share one
    found = _images(config)
    for old_b, new_b in bases.items():
        for p in found.get(old_b, []):
            target = p.with_name(new_b + p.name[len(old_b) :])
            try:
                if not target.exists():
                    p.rename(target)
                    images += 1
            except OSError as e:
                problems.append(f"{p.name}: {e}")

    # links everywhere in the notes and digests folders
    links = 0
    names = {r.stem: r.new for r in done}
    relinked = {r.old: r.new for r in fresh.relinks if r.old in set(relinks)}
    names.update({o: n for o, n in relinked.items() if o not in names})
    link = _link_re(list(names))
    # ![[<key>_p3_ABC.png]]: the image's new name
    embed = re.compile(r"(\[\[)(" + "|".join(re.escape(f"{b}_p") for b in sorted(bases, key=len, reverse=True)) + ")") if bases else None
    for path in _md_files(config) if (link or embed) else []:
        try:
            text, nl, mtime = read_note(path)
        except OSError:
            continue
        out, n = text, 0
        if link:
            out, k = link.subn(lambda m: m.group(1) + names[m.group(2)], out)
            n += k
        if embed:
            out, k = embed.subn(lambda m: m.group(1) + bases[m.group(2)[:-2]] + "_p", out)
            n += k
        if out != text:
            try:
                write_note(path, out, nl, mtime)
                links += n
            except (OSError, EditConflict) as e:
                problems.append(f"{path.name}: links not updated ({e})")
    return RenameResult(renamed=len(done), links=links, images=images, problems=problems, relinked=len(relinked))


def _frontmatter_key(text: str, old: str, new: str) -> str:
    """`citekey:` becomes `new` whatever it held (a clean-up once left
    `chen.etal_` behind), and the old citekey in `aliases:` becomes `new`;
    in the frontmatter only."""
    m = re.match(r"\A---\n(.*?)\n---\n", text, re.DOTALL)
    if not m:
        return text
    fm = m.group(1)
    was = re.search(r"^citekey:\s*(.*?)\s*$", fm, flags=re.MULTILINE)
    fm = re.sub(r"^(citekey:\s*).*$", lambda x: x.group(1) + new, fm, count=1, flags=re.MULTILINE)
    for stale in {old, was.group(1) if was else ""} - {"", new}:
        fm = re.sub(rf"^(aliases:.*?)(?<![\w.]){re.escape(stale)}(?![\w.])", lambda x: x.group(1) + new, fm, flags=re.MULTILINE)
    return f"---\n{fm}\n---\n" + text[m.end() :]
