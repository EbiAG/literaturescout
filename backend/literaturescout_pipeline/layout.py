"""
The layout of a paper's note (contracts/paper-note.md). A paper has one
note, <citekey>.md:

  frontmatter                 Zotero-derived fields, the model's topics
  # [Title](DOI)              generated
  %% begin zotero %%          generated: Info, bibliography, collections,
  ...                         abstract, Zotero notes
  %% end zotero %%
  ## Key takeaways            the model's (editable in the app)
  ## Highlights
  %% begin highlights %%      generated: every highlight on the PDF, the
  ...                         reader's and the model's, one box per colour
  %% end highlights %%
  ## What the paper reports   the model's
  ## Critical assessment      the model's
  ## Keywords & References    the model's
  ## My notes                 the reader's own, never written by the model

A note made before the model has written the summary (`summary_source:
manual`) has the title, the Zotero block and Highlights only, and 'My
notes' once the reader writes. The title, the generated blocks and the
Zotero-derived frontmatter are rebuilt on refresh; everything else is
written once and never touched. `<citekey>_reading.md` files are the older
second note for the reader's highlights, from versions before one note per
paper: still refreshed if one exists.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

from . import textfiles
from .categories import BOT, CATEGORIES, SYMBOLS, category, highlight_tag
from .settings import PipelineSettings
from .zotero_items import Library, bibliography, html_to_text, local_path, safe_name, short, yq

Z_BEGIN, Z_END = "%% begin zotero %%", "%% end zotero %%"
H_BEGIN, H_END = "%% begin highlights %%", "%% end highlights %%"

TYPE_TAGS = {"claude": "claude-summary", "gemini": "gemini-summary", "manual": ""}  # manual: no summary yet, no type tag

# Frontmatter: managed fields in this order, then 'created', then the reader's own fields.
MANAGED = ["citekey", "aliases", "title", "authors", "year", "item-type", "publisher", "doi", "zotero", "tags", "topics", "summary_source", "summary_model"]


# ---------------------------- annotations -------------------------------
def is_claude(a: dict) -> bool:
    return any(t.get("tag") == highlight_tag() for t in a.get("tags", []))


def comment_lines(a: dict) -> tuple[list[str], list[str]]:
    """(the reader's lines, the model's 🤖 lines) of an annotation's comment."""
    lines = [ln.strip() for ln in (a.get("annotationComment") or "").splitlines() if ln.strip()]
    if not is_claude(a):
        return lines, []
    return [ln for ln in lines if not ln.startswith(BOT)], [ln for ln in lines if ln.startswith(BOT)]


def for_reading(a: dict) -> bool:
    """The reader's annotations, and the model's once commented on (the older
    `_reading` notes; also: has the reader highlighted this paper)."""
    return not is_claude(a) or bool(comment_lines(a)[0])


def for_note(a: dict) -> bool:
    """A paper's note: every annotation, the reader's and the model's."""
    return True


def obsidian_tag(t: str | None) -> str:
    return re.sub(r"[\s,;#]+", "-", (t or "").strip().lstrip("/")).strip("-")


def image_name(a: dict, citekey: str) -> str:
    """<citekey>_p<page>_<annotation key>.png: sorted by paper, unique by key."""
    page = json.loads(a.get("annotationPosition") or "{}").get("pageIndex", 0) + 1
    return f"{safe_name(citekey)}_p{page}_{a['key']}.png"


def embed_target(path: Path, settings: PipelineSettings) -> str:
    """What goes inside ![[...]]: relative to embed_root, else the bare name."""
    if settings.embed_root:
        try:
            return path.relative_to(settings.embed_root).as_posix()
        except ValueError:
            pass
    return path.name


def save_image(a: dict, pdf_path: str | None, citekey: str, settings: PipelineSettings) -> str | None:
    """Cut an image highlight out of the PDF (once); returns the embed target or None."""
    out = settings.images_dir / image_name(a, citekey)
    if out.exists():
        return embed_target(out, settings)
    if not pdf_path:
        return None
    try:
        import pymupdf

        pos = json.loads(a["annotationPosition"])
        settings.images_dir.mkdir(parents=True, exist_ok=True)
        with pymupdf.open(pdf_path) as doc:
            page = doc[pos["pageIndex"]]
            clip = pymupdf.Rect()
            for r in pos.get("rects", []):
                clip |= (pymupdf.Rect(r) * page.transformation_matrix).normalize()
            page.get_pixmap(clip=clip, dpi=settings.image_dpi).save(str(out))
        return embed_target(out, settings)
    except Exception as e:  # noqa: BLE001 - the note is still written without the image
        print(f"    [image] {a['key']}: {short(e)}")
        return None


def render(a: dict, att_key: str, pdf_path: str | None, citekey: str, settings: PipelineSettings) -> list[str]:
    """One highlight as Markdown lines (the box prefix is added by the caller)."""
    cat = category(a.get("annotationColor"))
    sym = SYMBOLS.get(cat, "")
    pos = json.loads(a.get("annotationPosition") or "{}")
    link = (
        f"[(p. {a.get('annotationPageLabel') or pos.get('pageIndex', 0) + 1})]"
        f"(zotero://open-pdf/library/items/{att_key}"
        f"?page={pos.get('pageIndex', 0) + 1}&annotation={a['key']})"
    )
    tags = "".join(f" #{obsidian_tag(t['tag'])}" for t in a.get("tags", []) if t.get("tag") != highlight_tag() and obsidian_tag(t.get("tag")))
    mine, bots = comment_lines(a)
    todo = bool(mine) and mine[0].lower().startswith("todo ")
    if todo:
        mine = [mine[0][5:]] + mine[1:]
    head = " ".join(filter(None, [f"**{' '.join(mine)}**" if mine else "", f"*{' '.join(bots)}*" if bots else ""]))
    robot = f"{BOT} " if is_claude(a) else ""
    kind = a.get("annotationType")

    if kind == "image":
        img = save_image(a, pdf_path, citekey, settings)
        lines = [f"> [!cite]+ Image {link}", f"> ![[{img}]]" if img else "> (image not available on this PC: open it in Zotero)"]
        if tags:
            lines.append(f">{tags}")
        if head:
            lines.append(f"> - [ ] {head}" if todo else f"> {head}")
        return lines
    if kind in ("note", "text"):
        return [f"- 📝 {head or a.get('annotationText', '')} {link}{tags}"]
    if kind == "ink":
        return [f"- ✏️ Drawing {link}{tags}"]

    text = " ".join((a.get("annotationText") or "").split())
    quote = f"{sym + '  ' if sym else ''}{robot}{text} {link}{tags}"
    if not head:
        return [f"- {quote}"]
    return [f"{'- [ ] ' if todo else '- '}{head}:", f"\t- {quote}"]


def highlights_block(groups, keep: Callable[[dict], bool], citekey: str, settings: PipelineSettings) -> str:
    """The generated Highlights block: one folded box per colour, in the
    scheme's order. citekey names the image files."""
    by_cat: dict[str, list[list[str]]] = {}
    for att, anns in groups:
        pdf = local_path(att, settings)
        for a in sorted(anns, key=lambda a: a.get("annotationSortIndex", "")):
            if keep(a):
                by_cat.setdefault(category(a.get("annotationColor")), []).append(render(a, att["key"], pdf, citekey, settings))
    out = [H_BEGIN]
    if not by_cat:
        out.append("*No highlights yet.*")
    for cat in [*CATEGORIES, "other"]:
        if cat in by_cat:
            emoji, heading = CATEGORIES[cat][1:] if cat in CATEGORIES else ("🎨", "Other colours")
            if out[-1] != H_BEGIN:
                out.append("")
            out.append(f"> [!quote]- {emoji} {heading} ({len(by_cat[cat])})")
            for entry in by_cat[cat]:
                out += ["> " + ln for ln in entry]
    return "\n".join(out + [H_END])


# The model's passages a note holds without Zotero (written by notes.writer.local_highlights_block):
# the first line of the Highlights block says which kind. Only RETRY_NOTE ones are written to Zotero later.
LOCAL_NOTE = "%% The model's passages, located in the PDF but not added to it in Zotero. %%"
RETRY_NOTE = "%% The model's passages, located in the PDF. Zotero refused them; the next run of Paper notes adds them. %%"
_LOCAL_LINK = re.compile(r" \[\(p\. ([^\]]*)\)\]\(zotero://open-pdf/library/items/([^?)]+)\?page=(\d+)&annotation=(local\d+)\)")
_BOX = re.compile(r"^\[!quote\]- \S+ (.+) \(\d+\)$")
_HEAD = re.compile(r"^- \*(.+)\*:$")


def local_annotations(text: str) -> tuple[str | None, str | None, list[dict]]:
    """The model's passages in a note's Highlights block that are not in Zotero:
    (the block's marker line, the PDF's attachment key, the passages as
    annotations `render` takes, keys `local<n>` as written). (None, None, [])
    for a block without them."""
    start, end = text.find(H_BEGIN), text.find(H_END)
    if not 0 <= start < end:
        return None, None, []
    block = text[start + len(H_BEGIN) : end]
    marker = RETRY_NOTE if RETRY_NOTE in block else LOCAL_NOTE if LOCAL_NOTE in block else None
    if marker is None:
        return None, None, []
    headings = {v[2]: k for k, v in CATEGORIES.items()}
    cat, prev, att, out = None, "", None, []
    for raw in block.splitlines():
        ln = raw.removeprefix("> ")
        box = _BOX.match(ln)
        if box:
            cat, prev = headings.get(box.group(1)), ""
            continue
        link = _LOCAL_LINK.search(ln)
        if link and cat:
            body = re.sub(r"^\t?- ", "", ln[: link.start()])
            sym = SYMBOLS.get(cat, "")
            if sym:
                body = body.removeprefix(sym + "  ")
            body = body.removeprefix(BOT + " ")
            head = _HEAD.match(prev) if ln.startswith("\t- ") else None
            att = att or link.group(2)
            out.append(
                {
                    "key": link.group(4),
                    "itemType": "annotation",
                    "annotationType": "highlight",
                    "annotationText": body,
                    "annotationComment": head.group(1) if head else BOT,
                    "annotationColor": CATEGORIES[cat][0],
                    "annotationPageLabel": link.group(1),
                    "annotationSortIndex": f"{len(out):06d}",  # the block's order within each box
                    "annotationPosition": json.dumps({"pageIndex": int(link.group(3)) - 1, "rects": []}),
                    "tags": [{"tag": highlight_tag()}],
                }
            )
        prev = ln
    return marker, att, out


def local_block(groups, att_key: str | None, anns: list[dict], marker: str, keep: Callable[[dict], bool], citekey: str, settings: PipelineSettings) -> str:
    """The Highlights block with the model's passages that are not in Zotero
    after the highlights Zotero has, under the marker line."""
    att = {"key": att_key or "local", "data": {"linkMode": ""}}
    block = highlights_block([*groups, (att, anns)], keep, citekey, settings)
    if not anns:
        return block
    return block.replace(H_BEGIN, H_BEGIN + "\n" + marker, 1)


def doi_link(meta: dict) -> str:
    return f"https://doi.org/{meta['doi']}" if meta.get("doi") else meta.get("url", "") or ""


def cited_by_link(doi: str | None) -> str:
    """The paper's Semantic Scholar page at its citing papers, from the DOI alone
    (Semantic Scholar redirects a DOI to the paper): nothing is looked up."""
    if not doi:
        return ""
    return "https://api.semanticscholar.org/DOI:" + doi.replace("(", "%28").replace(")", "%29").replace(" ", "%20") + "#citing-papers"


def zotero_block(zot, lib: Library | None, item: dict | None, meta: dict, notes: list[dict], bib_fetch=None) -> str:
    """The generated Zotero header: Info, bibliography, collections, abstract, Zotero notes."""
    link = doi_link(meta)
    cited = f" | [Cited by]({cited_by_link(meta['doi'])})" if meta.get("doi") else ""
    if not item:
        return "\n".join([Z_BEGIN, "> [!info]- Info: not in Zotero" + (f" | [DOI]({link}){cited}" if link.startswith("https://doi") else ""), Z_END])
    d = item["data"]
    info = f"> [!info]- Info: [Zotero](zotero://select/library/items/{item['key']})"
    lines = [Z_BEGIN, info + (f" | [DOI]({link}){cited}" if meta.get("doi") else ""), ">"]
    bib = bibliography(zot, item["key"], bib_fetch) if zot is not None else ""
    if bib:
        lines += [f"> **Bibliography**: {bib}", ">"]
    # alphabetical: the local API and zotero.org list an item's collections in different orders, and the line must not flip between them
    colls = sorted(lib.collection_names(d.get("collections", [])), key=str.lower) if lib else []
    lines.append("> **Collections**: " + (", ".join(f"[[{c}]]" for c in colls) or "none"))
    if d.get("abstractNote"):
        lines += ["", "> [!abstract]- Abstract"] + ["> " + ln for ln in d["abstractNote"].splitlines()]
    for n in notes:
        text = html_to_text(n.get("note"))
        if text:
            lines += ["", f"> [!note]- Zotero note: {text.splitlines()[0][:60]}"] + ["> " + ln for ln in text.splitlines()]
    return "\n".join(lines + [Z_END])


# ----------------------------- frontmatter -------------------------------
def yaml_tag(t: str) -> str:
    return t if re.fullmatch(r"[\w/-]+", t) else yq(t)


def fm_blocks(fm_raw: str | None) -> tuple[list[str], dict[str, list[str]]]:
    """Top-level YAML keys -> their lines (key line + indented/list lines)."""
    order, blocks, cur = [], {}, None
    for line in (fm_raw or "").split("\n"):
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:", line)
        if m:
            cur = m.group(1)
            order.append(cur)
            blocks[cur] = [line]
        elif cur:
            blocks[cur].append(line)
    return order, blocks


def fm_list(blocks: dict[str, list[str]], key: str) -> list[str]:
    """Values of a YAML list field, from its lines (block or flow style)."""
    lines = blocks.get(key, [])
    if not lines:
        return []
    head = lines[0].split(":", 1)[1].strip()
    if head.startswith("["):
        try:
            return [str(v) for v in json.loads(head)]
        except ValueError:
            return [v.strip().strip("\"'") for v in head.strip("[]").split(",") if v.strip()]
    return [ln.strip()[1:].strip().strip("\"'") for ln in lines[1:] if ln.strip().startswith("-")]


def fm_value(blocks: dict[str, list[str]], key: str) -> str:
    lines = blocks.get(key, [])
    return lines[0].split(":", 1)[1].strip().strip("\"'") if lines else ""


def zotero_tags(item: dict | None, settings: PipelineSettings) -> list[str]:
    out: list[str] = []
    for t in item["data"].get("tags", []) if item else []:
        name = obsidian_tag(t.get("tag"))
        if name and t.get("tag") not in settings.workflow_tags and name not in out:
            out.append(name)
    return out


def frontmatter(meta: dict, item: dict | None, source: str, settings: PipelineSettings, model: str = "", topics=(), old_raw: str = "", today: date | None = None) -> str:
    """Frontmatter text: managed fields fresh, 'created' and the reader's fields kept."""
    order, old = fm_blocks(old_raw)
    type_tag = TYPE_TAGS.get(source, f"{source}-summary")
    tags = ["literature-note", *([type_tag] if type_tag else [])]
    for t in [*topics, *zotero_tags(item, settings)]:
        if t not in tags:
            tags.append(t)
    fresh = {
        "citekey": [f"citekey: {meta['citekey']}"],
        "aliases": [f"aliases: [{yq(meta.get('alias') or meta['citekey'])}]"],
        "title": [f"title: {yq(meta.get('title') or meta['citekey'])}"],
        "authors": [f"authors: {json.dumps(meta.get('authors') or [], ensure_ascii=False)}"],
        "year": [f"year: {meta.get('year') or 'nd'}"],
        "item-type": [f"item-type: {meta.get('item_type') or 'journalArticle'}"],
        "publisher": [f"publisher: {yq(meta.get('publisher'))}"],
        "doi": [f"doi: {yq(doi_link(meta))}"],
        "zotero": [f'zotero: "zotero://select/library/items/{item["key"]}"'] if item else [],
        "tags": ["tags:"] + [f"  - {yaml_tag(t)}" for t in tags],
        "topics": (["topics:"] + [f"  - {yaml_tag(t)}" for t in topics]) if topics else [],
        "summary_source": [f"summary_source: {source}"],
        "summary_model": [f"summary_model: {model}"] if model else [],
    }
    # Never overwrite a value with an empty one (e.g. a preprint with no journal in Zotero).
    for k in ("title", "publisher", "doi", "year"):
        if k in old and re.fullmatch(rf'{k}: (""|nd)?', fresh[k][0]):
            fresh[k] = old[k]
    out = [ln for k in MANAGED for ln in fresh[k]]
    out += old.get("created", [f"created: {(today or date.today()).isoformat()}"])
    out += [ln for k in order if k not in MANAGED and k != "created" for ln in old[k]]
    return "\n".join(out)


# ------------------------------- notes ----------------------------------
def title_line(meta: dict, item: dict | None) -> str:
    title = (meta.get("title") or meta["citekey"]).replace("[", "(").replace("]", ")")
    link = doi_link(meta) or (f"zotero://select/library/items/{item['key']}" if item else "")
    return f"# [{title}]({link})" if link else f"# {title}"


def summary_note(fm: str, meta: dict, item: dict | None, zblock: str, takeaways: str, hblock: str, missed: str, rest: str) -> str:
    """A new summary note. takeaways/rest: the model's Markdown."""
    parts = [f"---\n{fm}\n---", "", title_line(meta, item), "", zblock, "", "## Key takeaways", "", takeaways.strip(), "", "## Highlights", "", hblock]
    if missed:
        parts += ["", missed]
    parts += ["", rest.strip(), ""]
    return "\n".join(parts)


def own_note(fm: str, meta: dict, item: dict | None, zblock: str, hblock: str, mine: str = "") -> str:
    """A note before the model has written the summary: the reader's
    highlights, and `mine` as 'My notes' when given."""
    parts = [f"---\n{fm}\n---", "", title_line(meta, item), "", zblock, "", "## Highlights", "", hblock, ""]
    if mine.strip():
        parts += ["## My notes", "", mine.strip(), ""]
    return "\n".join(parts)


def has_summary(fm_raw: str | None) -> bool:
    """Whether a note's frontmatter says the model wrote its summary (a note
    with `summary_source: manual` or the older `reading-note` tag has not)."""
    _order, blocks = fm_blocks(fm_raw or "")
    return fm_value(blocks, "summary_source") != "manual" and "reading-note" not in fm_list(blocks, "tags")


SECTION_RE = re.compile(r"^## ([^\n]*)\n", re.MULTILINE)
PLACEHOLDER_RE = re.compile(r"\A(-\s*)?\Z")


def readers_text(text: str) -> str:
    """What the reader wrote in a note without the model's summary, for
    'My notes': every `##` section but 'Highlights' (its generated block and
    the 'Not highlighted' list), each under its heading as `###`; 'My notes'
    itself first, without a heading. Empty sections and the old template's
    `- ` are left out."""
    body = textfiles.split_fm(text.replace("\r\n", "\n"))[1]
    heads = list(SECTION_RE.finditer(body))
    mine, others = "", []
    for i, m in enumerate(heads):
        name = m.group(1).strip()
        content = body[m.end() : heads[i + 1].start() if i + 1 < len(heads) else len(body)].strip()
        if name.lower() == "highlights" or PLACEHOLDER_RE.match(content):
            continue
        if name.lower() == "my notes":
            mine = content
        else:
            others.append(f"### {name}\n\n{content}")
    return "\n\n".join(p for p in [mine, *others] if p)


def missed_list(results: list[dict]) -> str:
    """The model's passages that could not be found in the PDF (summary notes only)."""
    missed = [r for r in results if not r.get("key")]
    if not missed:
        return ""
    lines = [f"Not highlighted ({len(missed)}, quote not found in the PDF):"]
    for r in missed:
        emoji = CATEGORIES[r["category"]][1]
        lines.append(f"- {emoji} {r['comment']} (p. {r['page']}): \"{r['quote']}\"")
    return "\n".join(lines)


def replace_block(text: str, begin: str, end: str, block: str) -> str | None:
    """Swap a generated block; None if the note does not have it."""
    s, e = text.find(begin), text.find(end)
    if s < 0 or e < s:
        return None
    return text[:s] + block + text[e + len(end) :]


def set_missed(text: str, missed: str) -> str:
    """Replace the 'Not highlighted' list after the Highlights block."""
    e = text.find(H_END)
    if e < 0:
        return text
    e += len(H_END)
    tail = text[e:]
    m = re.match(r"\n*Not highlighted \(.*?(?=\n## |\Z)", tail, re.DOTALL)
    if m:
        tail = tail[m.end() :]
    if tail.strip():
        tail = "\n\n" + tail.lstrip("\n")
    return text[:e] + (f"\n\n{missed}" if missed else "") + tail


def is_reading(path: Path | str, settings: PipelineSettings) -> bool:
    return os.path.splitext(os.path.basename(str(path)))[0].endswith(settings.reading_suffix)


def is_migrated(path: Path | str) -> bool:
    """True when the note has the shared layout's generated blocks."""
    body = textfiles.split_fm(textfiles.read(path)[0])[1]
    return Z_BEGIN in body and H_BEGIN in body


def refresh(path: Path | str, zot, lib: Library | None, item: dict | None, meta: dict, notes: list[dict], groups, settings: PipelineSettings, bib_fetch=None) -> str:
    """Rebuild the generated parts (title, blocks, frontmatter) of one existing note.
    Returns 'updated', 'unchanged' or 'not-migrated' (old layout: left alone)."""
    if not is_migrated(path):
        return "not-migrated"
    text, crlf = textfiles.read(path)
    fm_raw, body = textfiles.split_fm(text)
    _order, old = fm_blocks(fm_raw)
    reading = is_reading(path, settings)
    source = fm_value(old, "summary_source") or ("manual" if reading else "claude")
    model = fm_value(old, "summary_model")
    topics = fm_list(old, "topics")
    # The title heading, when it is the first line after the frontmatter.
    body = re.sub(r"\A(\s*)# [^\n]*", lambda m: m.group(1) + title_line(meta, item), body, count=1)
    body = replace_block(body, Z_BEGIN, Z_END, zotero_block(zot, lib, item, meta, notes, bib_fetch))
    keep = for_reading if reading else for_note  # an older `_reading` note keeps its own selection
    marker, att, local = local_annotations(body)
    if local and not any(is_claude(a) for _, anns in groups for a in anns):
        # the model's passages live in the note alone (not on the PDF): they stay, after the reader's highlights
        hblock = local_block(groups, att, local, marker or LOCAL_NOTE, keep, meta["citekey"], settings)
    else:
        hblock = highlights_block(groups, keep, meta["citekey"], settings)
    body = replace_block(body, H_BEGIN, H_END, hblock)
    new = f"---\n{frontmatter(meta, item, source, settings, model, topics, fm_raw)}\n---\n{body}"
    if new == text:
        return "unchanged"
    textfiles.write(path, new, crlf)
    return "updated"


# --------------------------- the model's body ---------------------------
H2_EMOJI = re.compile(r"^(## )[^\w\s#]+\s+", re.MULTILINE)  # "## 📄 Methods" -> "## Methods"


def split_model_body(body: str) -> tuple[str, str]:
    """The model's note body -> (Key takeaways bullets, the rest).
    Also handles the old shapes: an Overview box becomes the first bullet, H2
    emojis are dropped, any Highlights section is removed, sub-sections sitting
    directly under Key takeaways (Gemini notes) go under 'What the paper
    reports', and 'Keywords & Links' becomes 'Keywords & References'."""
    body = re.sub(r"\A\s*# [^\n]*\n", "", body)  # an existing note's title line
    body = H2_EMOJI.sub(r"\1", body.strip())
    body = re.sub(r"^## Keywords & Links\s*$", "## Keywords & References", body, flags=re.MULTILINE)
    overview = ""
    m = re.search(r"^> \[!abstract\][^\n]*\n((?:>[^\n]*\n?)+)", body, re.MULTILINE)
    if m and not re.search(r"^## ", body[: m.start()], re.MULTILINE):  # only before the first section
        overview = " ".join(ln[1:].strip() for ln in m.group(1).splitlines() if ln[1:].strip())
        body = (body[: m.start()] + body[m.end() :]).strip()
    m = re.search(r"^## Highlights[^\n]*\n.*?(?=^## |\Z)", body, re.MULTILINE | re.DOTALL)
    if m:
        body = (body[: m.start()] + body[m.end() :]).strip()
    m = re.search(r"^## Key takeaways[^\n]*\n(.*?)(?=^## |\Z)", body, re.MULTILINE | re.DOTALL)
    if m:
        takeaways, rest = m.group(1).strip(), (body[: m.start()] + body[m.end() :]).strip()
    else:
        takeaways, rest = "", body
    sub = re.search(r"^### ", takeaways, re.MULTILINE)
    if sub:  # Gemini notes: summary sub-sections directly under Key takeaways
        orphans, takeaways = takeaways[sub.start() :].strip(), takeaways[: sub.start()].strip()
        rest = f"## What the paper reports\n\n{orphans}" + (f"\n\n{rest}" if rest else "")
    if overview:
        takeaways = f"- {overview}" + (f"\n{takeaways}" if takeaways else "")
    return takeaways, rest


split_claude_body = split_model_body  # older name, kept as an alias
