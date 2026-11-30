"""
Export: notes as a zip of markdown (Obsidian flavour as
on disk, or plain markdown with callouts flattened and wikilinks turned into
text), notes as simple self-contained HTML, digests as markdown or CSV.
Export never changes the source files.
"""

from __future__ import annotations

import csv
import html
import io
import re
import zipfile
from pathlib import Path

from ..parsers.digest import DigestPaper

COMMENT_RE = re.compile(r"%%.*?%%", re.DOTALL)
FOLD_RE = re.compile(r"\s*%% fold %%")
EMBED_RE = re.compile(r"!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]")
WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")
CALLOUT_RE = re.compile(r"^> \[!(\w+)\]([-+]?)\s*(.*)$")
SYMBOLS = "$?€&!~@%¿^"


def embedded_files(text: str) -> list[str]:
    return [Path(m.group(1).strip()).name for m in EMBED_RE.finditer(text)]


def plain_markdown(text: str) -> str:
    """Obsidian flavour -> plain markdown: comments and fold markers gone,
    callouts become a bold title plus their lines, wikilinks become text,
    embeds become image links into `attachments/`, bullet symbols dropped."""
    text = text.replace("\r\n", "\n")
    text = COMMENT_RE.sub("", text)
    text = FOLD_RE.sub("", text)
    out: list[str] = []
    for line in text.split("\n"):
        m = CALLOUT_RE.match(line)
        if m:
            kind, _fold, title = m.groups()
            out.append(f"**{title.strip() or kind.title()}**")
            out.append("")
            continue
        if line.startswith(">"):
            line = line[1:].lstrip(" ")
        line = EMBED_RE.sub(lambda mm: f"![{Path(mm.group(1).strip()).stem}](attachments/{Path(mm.group(1).strip()).name})", line)
        line = WIKILINK_RE.sub(lambda mm: (mm.group(2) or mm.group(1)).strip(), line)
        line = re.sub(rf"^(\s*[-*]\s+(?:\[[ x]\]\s+)?)[{re.escape(SYMBOLS)}]\s+", r"\1", line)
        line = re.sub(r"^(\s*[-*]\s+(?:\[[ x]\]\s+)?)🤖\s*", r"\1", line)
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def note_html(text: str, title: str) -> str:
    """A small self-contained page from the plain-markdown flavour: headings,
    paragraphs, nested lists, bold, italics, links, images, rules."""
    body = plain_markdown(text)
    body = re.sub(r"\A---\n.*?\n---\n", "", body, flags=re.DOTALL)  # frontmatter off
    lines = body.split("\n")
    out: list[str] = []
    depth = 0
    para: list[str] = []

    def flush_para():
        if para:
            out.append(f"<p>{_inline(' '.join(para))}</p>")
            para.clear()

    def close_lists(to: int):
        nonlocal depth
        while depth > to:
            out.append("</ul>")
            depth -= 1

    for ln in lines:
        if not ln.strip():
            flush_para()
            close_lists(0)
            continue
        hm = re.match(r"^(#{1,6})\s+(.*)$", ln)
        if hm:
            flush_para()
            close_lists(0)
            lvl = len(hm.group(1))
            out.append(f"<h{lvl}>{_inline(hm.group(2))}</h{lvl}>")
            continue
        lm = re.match(r"^(\s*)[-*]\s+(.*)$", ln)
        if lm:
            flush_para()
            want = len(lm.group(1).replace("\t", "    ")) // 2 + 1
            while depth < want:
                out.append("<ul>")
                depth += 1
            close_lists(want)
            out.append(f"<li>{_inline(lm.group(2))}</li>")
            continue
        if re.match(r"^-{3,}$", ln.strip()):
            flush_para()
            close_lists(0)
            out.append("<hr>")
            continue
        para.append(ln.strip())
    flush_para()
    close_lists(0)
    css = (
        "body{font-family:'IBM Plex Sans',system-ui,sans-serif;max-width:48rem;margin:2rem auto;padding:0 1rem;color:#16202A;line-height:1.55}"
        "h1{font-size:1.5rem}h2{font-size:1.2rem;margin-top:2rem;border-bottom:1px solid #CBD3DB;padding-bottom:.25rem}h3{font-size:1.05rem;margin-top:1.4rem}"
        "li{margin:.25rem 0}img{max-width:100%}a{color:#1F4FA3}code{font-family:'IBM Plex Mono',ui-monospace,monospace;font-size:.9em}"
        "@media (prefers-color-scheme: dark){body{background:#0F141A;color:#E6EBF0}a{color:#8AB0F0}h2{border-color:#2A3642}}"
    )
    return f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(title)}</title><style>{css}</style></head><body>" + "\n".join(out) + "</body></html>\n"


def _inline(s: str) -> str:
    s = html.escape(s, quote=False)
    s = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", r'<img alt="\1" src="\2">', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
    s = re.sub(r"(?<!\w)_(?!\s)(.+?)(?<!\s)_(?!\w)", r"<em>\1</em>", s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|zotero://[^)\s]+|obsidian://[^)\s]+|attachments/[^)\s]+)\)", r'<a href="\2">\1</a>', s)
    return s


# ------------------------------------------------------------------ zips --
def notes_zip(notes_dir: Path, attachments_dir: Path | None, stems: list[str], flavour: str = "obsidian") -> bytes:
    """A zip with one file per note (`<stem>.md`, or `.html`) and the images
    they embed under `attachments/`. Unknown stems are skipped."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        added: set[str] = set()
        for stem in stems:
            path = notes_dir / f"{stem}.md"
            if not path.is_file() or not re.fullmatch(r"[\w.\-]+", stem):
                continue
            text = path.read_bytes().decode("utf-8", errors="replace")
            if flavour == "html":
                zf.writestr(f"{stem}.html", note_html(text, stem))
            elif flavour == "plain":
                zf.writestr(f"{stem}.md", plain_markdown(text))
            else:
                zf.writestr(f"{stem}.md", text)
            if attachments_dir is not None and flavour != "html_only":
                for name in embedded_files(text):
                    src = attachments_dir / name
                    if name not in added and src.is_file():
                        zf.write(src, f"attachments/{name}")
                        added.add(name)
    return buf.getvalue()


# --------------------------------------------------------------- digests --
# the columns and values in the words on screen (review D32): Result Kept or Maybe, the language
# model's reason, the fit and the closest interest
CSV_FIELDS = ["date", "result", "title", "doi", "journal", "tags", "reason", "score", "fit", "closest_interest", "title_only", "link"]
RESULT_WORDS = {"keep": "Kept", "maybe": "Maybe"}
# the little markup in titles from Crossref and the feeds (`<i>Polistes</i>`, `CO<sub>2</sub>`), as in the app's PaperTitle
TITLE_TAG_RE = re.compile(r"<\s*(/?)\s*([a-z][a-z0-9]*)\b[^>]*>", re.IGNORECASE)


def title_plain(title: str) -> str:
    """A title with its markup dropped (the CSV)."""
    return re.sub(r"\s+", " ", TITLE_TAG_RE.sub("", title)).strip()


def title_markdown(title: str) -> str:
    """A title in Markdown (review D33): italics as *x*, sub- and superscript kept as HTML,
    any other tag dropped (the title is bold already)."""

    def one(m: re.Match) -> str:
        tag = m.group(2).lower()
        if tag in ("i", "em"):
            return "*"
        if tag in ("sub", "sup"):
            return f"<{m.group(1)}{tag}>"
        return ""

    return re.sub(r"\s+", " ", TITLE_TAG_RE.sub(one, title)).strip()


def digests_csv(days: list[tuple[str, list[DigestPaper]]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, lineterminator="\n")
    w.writeheader()
    for day, papers in days:
        for p in papers:
            w.writerow(
                {
                    "date": day,
                    "result": RESULT_WORDS.get(p.bucket, p.bucket),
                    "title": title_plain(p.title),
                    "doi": p.doi or "",
                    "journal": p.journal,
                    "tags": " ".join(p.tags),
                    "reason": p.relevance,
                    "score": "" if p.score is None else p.score,
                    "fit": "" if p.embed_score is None else p.embed_score,
                    "closest_interest": p.best_theme or "",
                    "title_only": "yes" if p.title_only else "",
                    "link": p.link,
                }
            )
    return buf.getvalue()


def digests_markdown(days: list[tuple[str, list[DigestPaper]]]) -> str:
    out: list[str] = []
    for day, papers in days:
        out.append(f"# LiteratureScout {day}")
        out.append("")
        for bucket, label in (("keep", "Kept"), ("maybe", "Maybe")):
            rows = [p for p in papers if p.bucket == bucket]
            if not rows:
                continue
            out.append(f"## {label} ({len(rows)})")
            out.append("")
            for p in rows:
                link = f"https://doi.org/{p.doi}" if p.doi else p.link
                out.append(f"- **[{title_markdown(p.title)}]({link})** · {p.journal}" + (f" · {' '.join('#' + t for t in p.tags)}" if p.tags else ""))
                if p.relevance:
                    out.append(f"  {p.relevance}")
            out.append("")
    return "\n".join(out).rstrip() + "\n"
