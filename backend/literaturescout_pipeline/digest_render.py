"""
Digests merged over a window and rendered (rendering only; sending is
injected and lives with the e-mail feature).

Reads Daily_Digest_YYYY-MM-DD[_N].md for the days ending on `end`, merges,
removes duplicates (by DOI, else by normalised title; a paper that was KEEP
on any day stays KEEP) and renders:
  - text and HTML for e-mail: KEEP in full, MAYBE compactly
  - an optional weekly vault note with checkboxes
"""

from __future__ import annotations

import html
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

DIGEST_RE = re.compile(r"^Daily_Digest_(\d{4}-\d{2}-\d{2})(?:_\d+)?\.md$")
MAYBE_HEADING_RE = re.compile(r"^##\s+.*(maybe|borderline|rejected)", re.IGNORECASE)
FIELD_RE = re.compile(r"\*\*([^*]+?)\*\*:\s*(.*?)(?=\s*\|\s*\*\*[^*]+?\*\*:|$)")


# ----------------------------- parsing ---------------------------------
def norm_doi(raw: str | None) -> str:
    """Bare lowercase DOI ('10.xxx/...') or '' if not a real DOI."""
    if not raw:
        return ""
    d = raw.strip().strip("<>").lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        d = d.removeprefix(prefix)
    d = d.strip().rstrip("/.")
    return d if d.startswith("10.") else ""


def norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def parse_entry(block: str) -> dict:
    """One '### Title' block -> dict of fields."""
    lines = block.strip().splitlines()
    title = lines[0].lstrip("#").strip()
    title = re.sub(r"(\s+#[\w-]+)+\s*$", "", title)  # drop trailing #tags
    if title.startswith("[") and title.endswith("]"):
        title = title[1:-1].strip()
    entry: dict = {"title": title, "title_only": False}
    for line in lines[1:]:
        if "title only" in line.lower():
            entry["title_only"] = True
        stripped = line.strip()
        if not stripped.startswith("-"):
            continue
        for key, val in FIELD_RE.findall(stripped):
            entry[key.strip().lower()] = val.strip()
    if entry.get("abstract"):
        entry["abstract"] = re.sub(r"^abstract[\s:.]+", "", entry["abstract"], flags=re.IGNORECASE)
    entry["doi_norm"] = norm_doi(entry.get("doi", ""))
    return entry


def parse_digest(text: str) -> tuple[list[dict], list[dict]]:
    """Split a daily digest into (keep_entries, maybe_entries)."""
    keep_part, maybe_part, in_maybe = [], [], False
    for line in text.splitlines():
        if not in_maybe and MAYBE_HEADING_RE.match(line):
            in_maybe = True
            continue
        (maybe_part if in_maybe else keep_part).append(line)

    def entries(lines: list[str]) -> list[dict]:
        blocks, cur = [], None
        for line in lines:
            if line.startswith("### "):
                if cur:
                    blocks.append(cur)
                cur = [line]
            elif cur is not None:
                cur.append(line)
        if cur:
            blocks.append(cur)
        return [parse_entry("\n".join(b)) for b in blocks]

    return entries(keep_part), entries(maybe_part)


def latest_day(feeds_dir: Path) -> date | None:
    """The newest day with a digest file; None without one (or without the folder)."""
    try:
        days = [m.group(1) for p in Path(feeds_dir).iterdir() if (m := DIGEST_RE.match(p.name))]
    except OSError:
        return None
    return date.fromisoformat(max(days)) if days else None


def collect(feeds_dir: Path, start: date, end: date) -> tuple[list[dict], list[dict], int]:
    """Read every digest dated start..end; return (keep, maybe, n_digests)."""
    keep, maybe, seen, n_files = [], [], {}, 0
    files = []
    for p in Path(feeds_dir).iterdir():
        m = DIGEST_RE.match(p.name)
        if not m:
            continue
        d = datetime.strptime(m.group(1), "%Y-%m-%d").date()
        if start <= d <= end:
            files.append((d, p))

    for d, p in sorted(files):
        n_files += 1
        k, mb = parse_digest(p.read_text(encoding="utf-8"))
        for bucket, label in ((k, "keep"), (mb, "maybe")):
            for e in bucket:
                e["date"] = d
                key = e["doi_norm"] or "t:" + norm_title(e["title"])
                if key in seen:
                    prev_label, prev = seen[key]
                    if prev_label == "maybe" and label == "keep":  # KEEP on any day stays KEEP
                        maybe.remove(prev)
                        keep.append(e)
                        seen[key] = ("keep", e)
                    continue
                seen[key] = (label, e)
                (keep if label == "keep" else maybe).append(e)
    return keep, maybe, n_files


# ----------------------------- rendering -------------------------------
def link_for(e: dict) -> str:
    if e["doi_norm"]:
        return f"https://doi.org/{e['doi_norm']}"
    return e.get("link", "")


def fmt_range(start: date, end: date) -> str:
    if start == end:
        return f"{end:%a %d %b %Y}"
    if start.year != end.year:
        return f"{start:%d %b %Y} to {end:%d %b %Y}"
    if start.month != end.month:
        return f"{start:%d %b} to {end:%d %b %Y}"
    return f"{start:%d} to {end:%d %b %Y}"


def _counts_line(keep: list[dict], maybe: list[dict], n_files: int) -> str:
    return f"{len(keep)} kept, {len(maybe)} maybe, from {n_files} daily digest{'s' if n_files != 1 else ''}."


def render_text(keep: list[dict], maybe: list[dict], start: date, end: date, n_files: int, name: str = "LiteratureScout") -> str:
    out = [f"{name}: {fmt_range(start, end)}", _counts_line(keep, maybe, n_files), ""]
    if keep:
        out += ["Kept", "=" * 4, ""]
        for i, e in enumerate(keep, 1):
            out.append(f"{i}. {e['title']}")
            out.append(f"   {e.get('journal', '')} | {e['date']:%a %d %b}")
            out.append(f"   {link_for(e)}")
            if e["title_only"]:
                out.append("   [Title only: no abstract available, verify manually]")
            if e.get("tags"):
                out.append(f"   Tags: {e['tags']}")
            if e.get("relevance"):
                out.append(f"   Relevance: {e['relevance']}")
            if e.get("abstract") and not e["title_only"]:
                out.append(f"   Abstract: {e['abstract']}")
            out.append("")
    if maybe:
        out += ["Maybe", "=" * 5, ""]
        for i, e in enumerate(maybe, 1):
            out.append(f"M{i}. {e['title']}  {link_for(e)}")
        out.append("")
    return "\n".join(out)


def render_html(keep: list[dict], maybe: list[dict], start: date, end: date, n_files: int, name: str = "LiteratureScout") -> str:
    esc = html.escape
    p = []
    p.append('<div style="font-family:Arial,Helvetica,sans-serif;max-width:760px;color:#1f2328;font-size:14px;line-height:1.45">')
    p.append(f'<h2 style="margin:0 0 4px 0;font-size:20px">{esc(name)}: {esc(fmt_range(start, end))}</h2>')
    p.append(f'<p style="margin:0 0 18px 0;color:#57606a">{esc(_counts_line(keep, maybe, n_files))}</p>')
    if not keep and not maybe:
        p.append("<p>No papers in this window (or no digests were found).</p>")
    if keep:
        p.append('<h3 style="font-size:16px;border-bottom:1px solid #d0d7de;padding-bottom:4px;margin:18px 0 10px 0">Kept</h3>')
        for i, e in enumerate(keep, 1):
            url = link_for(e)
            title = esc(e["title"])
            title_html = f'<a href="{esc(url)}" style="color:#0969da;text-decoration:none">{title}</a>' if url else title
            p.append('<div style="margin:0 0 20px 0">')
            p.append(f'<div style="font-size:15px;font-weight:bold">{i}. {title_html}</div>')
            meta = [esc(e.get("journal", "")), f"{e['date']:%a %d %b}"]
            if e.get("tags"):
                meta.append(esc(e["tags"]))
            p.append(f'<div style="color:#57606a;font-size:12px;margin:2px 0 6px 0">{" &middot; ".join(m for m in meta if m)}</div>')
            if e["title_only"]:
                p.append('<div style="color:#9a6700;font-size:12px;margin:0 0 6px 0">Title only: no abstract available, verify manually</div>')
            if e.get("relevance"):
                p.append(f'<div style="margin:0 0 6px 0"><b>Relevance:</b> {esc(e["relevance"])}</div>')
            if e.get("abstract") and not e["title_only"]:
                p.append(f'<div style="color:#424a53;font-size:13px">{esc(e["abstract"])}</div>')
            p.append("</div>")
    if maybe:
        p.append('<h3 style="font-size:16px;border-bottom:1px solid #d0d7de;padding-bottom:4px;margin:24px 0 10px 0">Maybe</h3>')
        p.append('<ol style="padding-left:22px;margin:0">')
        for e in maybe:
            url = link_for(e)
            title = esc(e["title"])
            item = f'<a href="{esc(url)}" style="color:#0969da;text-decoration:none">{title}</a>' if url else title
            doi = f' <span style="color:#57606a;font-size:12px">{esc(e["doi_norm"])}</span>' if e["doi_norm"] else ""
            p.append(f'<li style="margin:0 0 4px 0">{item}{doi}</li>')
        p.append("</ol>")
    p.append("</div>")
    return "\n".join(p)


# ------------------------------- build ----------------------------------
def build(feeds_dir: Path, end: date | None = None, days: int = 1, name: str = "LiteratureScout") -> dict:
    """Everything a sender needs: subject, text, html, counts and the window.
    Raises FileNotFoundError when the digests folder is missing."""
    end = end or date.today()
    start = end - timedelta(days=days - 1)
    if not Path(feeds_dir).is_dir():
        raise FileNotFoundError(f"Digests folder not found: {feeds_dir}")
    keep, maybe, n_files = collect(feeds_dir, start, end)
    kind = "weekly" if days > 1 else "daily"
    return {
        "kind": kind,
        "start": start,
        "end": end,
        "n_files": n_files,
        "keep": keep,
        "maybe": maybe,
        "subject": f"{name} {kind}: {len(keep)} papers ({fmt_range(start, end)})",
        "text": render_text(keep, maybe, start, end, n_files, name),
        "html": render_html(keep, maybe, start, end, n_files, name),
        "summary": f"Window {start} to {end}: {n_files} digest(s), {len(keep)} kept, {len(maybe)} maybe, duplicates removed.",
    }


def write_preview(built: dict, out_dir: Path) -> Path:
    """Dry run: write <kind>_preview.html and .txt; returns the HTML path."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    preview = out_dir / f"{built['kind']}_preview.html"
    preview.write_text(
        f"<!doctype html><meta charset='utf-8'><title>{html.escape(built['subject'])}</title><body>{built['html']}</body>",
        encoding="utf-8",
    )
    (out_dir / f"{built['kind']}_preview.txt").write_text(built["text"], encoding="utf-8")
    return preview


def build_and_send(feeds_dir: Path, send: Callable[[str, str, str], None], end: date | None = None, days: int = 1, skip_empty: bool = False, log: Callable[[str], None] = print) -> dict | None:
    """Build and hand (subject, text, html) to `send`. Returns the built dict,
    or None when skipped."""
    built = build(feeds_dir, end, days)
    log(built["summary"])
    if skip_empty and not built["keep"] and not built["maybe"]:
        log("[email] nothing to send for this window - skipped.")
        return None
    send(built["subject"], built["text"], built["html"])
    return built
