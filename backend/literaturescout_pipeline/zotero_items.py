"""
Reading Zotero items: metadata, citekeys, the collection tree, and the
`Library` / attachment helpers.

`zot` is a pyzotero `Zotero` instance (or anything with `everything`,
`children`, `collections`, `item`, `library_id`, `api_key`); the functions
only read. Better BibTeX lookups are optional and degrade to a computed
citekey when Zotero is not running and its database is not on this machine.
"""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import sqlite3
import tempfile
import unicodedata
from collections.abc import Callable, Iterable
from pathlib import Path

from .settings import PipelineSettings
from .textfiles import clean_title, expand_doi, make_alias

BBT_RPC = "http://127.0.0.1:23119/better-bibtex/json-rpc"


# ------------------------------ small helpers ---------------------------
def short(e: object, n: int = 200) -> str:
    s = str(e).strip()
    return s.splitlines()[0][:n] if s else type(e).__name__


def yq(s: str | None) -> str:
    return json.dumps(s or "", ensure_ascii=False)


def safe_name(s: str) -> str:
    return re.sub(r'[<>:"/\\|?*\s]+', "_", s).strip("._") or "paper"


def extra_field(data: dict, name: str) -> str:
    for line in (data.get("extra") or "").splitlines():
        k, _, v = line.partition(":")
        if k.strip().lower() == name.lower() and v.strip():
            return v.strip()
    return ""


def fold(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


# ------------------------------ authors ---------------------------------
def authors_of(data: dict) -> list[dict]:
    cs = data.get("creators", [])
    return [c for c in cs if c.get("creatorType") == "author"] or cs


def last_name(c: dict) -> str:
    return c.get("lastName") or c.get("name") or "unknown"


def full_name(c: dict) -> str:
    return f"{c.get('firstName', '')} {c.get('lastName', '')}".strip() or c.get("name", "")


def auth_etal2(lastnames: list[str]) -> str:
    """Better BibTeX authEtal2(sep='.').fold.lower, without the a/b suffix."""
    n = [fold(x) or "unknown" for x in lastnames]
    if not n:
        return "anon"
    if len(n) == 1:
        return n[0]
    if len(n) == 2:
        return f"{n[0]}.{n[1]}"
    return f"{n[0]}.etal"


def year_of(item: dict) -> str:
    src = (item.get("meta") or {}).get("parsedDate") or item["data"].get("date", "")
    m = re.search(r"(1[5-9]\d\d|20\d\d)", src or "")
    return m.group(1) if m else "nd"


# ------------------------------ citekeys --------------------------------
def computed_citekey(item: dict) -> str:
    ln = [last_name(c) for c in authors_of(item["data"])]
    return f"{auth_etal2(ln)}_{year_of(item)}"


class BetterBibTeX:
    """Optional citekey source: the JSON-RPC while Zotero runs, else a read-only
    copy of better-bibtex.sqlite. Both are best effort."""

    def __init__(self, zotero_data_dir: Path | None, rpc: Callable[[str, list], object] | None = None):
        self.data_dir = Path(zotero_data_dir) if zotero_data_dir else None
        self._rpc = rpc or _rpc_requests
        self._con: sqlite3.Connection | None | bool = None

    def key_for_item(self, item_key: str) -> str:
        res = self._rpc("item.citationkey", [[item_key]])
        if isinstance(res, dict) and res:
            v = res.get(item_key) or next(iter(res.values()))
            if isinstance(v, str) and v:
                return v
        con = self._db()
        if con:
            row = con.execute("SELECT citationKey FROM citationkey WHERE itemKey = ?", (item_key,)).fetchone()
            if row and row[0]:
                return row[0]
        return ""

    def item_for_key(self, citekey: str) -> str:
        con = self._db()
        if con:
            row = con.execute(
                "SELECT itemKey FROM citationkey WHERE lower(citationKey) = ?", (citekey.lower(),)
            ).fetchone()
            if row:
                return row[0]
        return ""

    def _db(self) -> sqlite3.Connection | None:
        if self._con is None:
            self._con = False
            src = self.data_dir / "better-bibtex.sqlite" if self.data_dir else None
            if src and src.exists():
                tmp = Path(tempfile.gettempdir()) / "literaturescout_bbt.sqlite"
                try:
                    shutil.copy2(src, tmp)
                    wal = Path(str(src) + "-wal")
                    if wal.exists():
                        shutil.copy2(wal, Path(str(tmp) + "-wal"))
                    con = sqlite3.connect(tmp)
                    con.execute("SELECT citationKey, itemKey FROM citationkey LIMIT 1")
                    self._con = con
                except Exception as e:  # noqa: BLE001 - optional source
                    print(f"    [bbt] could not read better-bibtex.sqlite: {short(e)}")
        return self._con or None


def _rpc_requests(method: str, params: list) -> object:
    try:
        import requests

        r = requests.post(BBT_RPC, json={"jsonrpc": "2.0", "method": method, "params": params}, timeout=5)
        return r.json().get("result")
    except Exception:  # noqa: BLE001 - Zotero not running
        return None


def citekey_for(item: dict, bbt: BetterBibTeX | None = None) -> tuple[str, str]:
    """(citekey, source): 'zotero' (citationKey field or Extra), 'bbt', or 'computed'."""
    data, key = item["data"], item["key"]
    ck = data.get("citationKey") or extra_field(data, "Citation Key")
    if ck:
        return ck, "zotero"
    if bbt:
        ck = bbt.key_for_item(key)
        if ck:
            return ck, "bbt"
    return computed_citekey(item), "computed"


def find_item_by_citekey(zot, citekey: str, bbt: BetterBibTeX | None = None, candidates=None) -> dict | None:
    """Through Better BibTeX when available, else by scanning `candidates`
    (an iterable of items) for a matching citationKey / Extra / computed key."""
    if bbt:
        key = bbt.item_for_key(citekey)
        if key:
            try:
                return zot.item(key)
            except Exception:  # noqa: BLE001, S110 - fall through to the scan
                pass
    want = citekey.lower()
    for it in candidates or []:
        if citekey_for(it)[0].lower() == want:
            return it
    return None


# ------------------------------ metadata --------------------------------
def item_metadata(item: dict, citekey: str, settings: PipelineSettings, fetch_json=None) -> dict:
    d = item["data"]
    authors = authors_of(d)
    doi = expand_doi(d.get("DOI") or extra_field(d, "DOI"), fetch_json)
    title = clean_title(d.get("title", ""))
    publisher = next(
        (d.get(f) for f in ("publicationTitle", "bookTitle", "proceedingsTitle", "repository", "publisher", "websiteTitle") if d.get(f)),
        "",
    )
    return {
        "citekey": citekey,
        "item_key": item["key"],
        "title": title,
        "authors": [full_name(c) for c in authors],
        "year": year_of(item),
        "item_type": d.get("itemType", "journalArticle"),
        "publisher": publisher,
        "doi": doi,
        "url": d.get("url", ""),
        "alias": make_alias(citekey, d.get("shortTitle") or title),
        "zotero_tags": [t["tag"] for t in d.get("tags", []) if t.get("tag") not in settings.pipeline_tags],
    }


# ---------------------------- collections -------------------------------
class Library:
    """Per-run cache of the Zotero folder (collection) tree."""

    def __init__(self, zot, settings: PipelineSettings):
        self.zot = zot
        self.settings = settings
        self._collections: dict[str, dict] | None = None

    def _tree(self) -> dict[str, dict]:
        if self._collections is None:
            # without the collections in Zotero's trash (zotero.org lists them, the local API does not)
            self._collections = {c["key"]: c["data"] for c in self.zot.everything(self.zot.collections()) if not c["data"].get("deleted")}
        return self._collections

    def all_names(self) -> set[str]:
        """Every collection's name (as the notes link them)."""
        return {c.get("name", "") for c in self._tree().values()}

    def collection_names(self, keys) -> list[str]:
        tree = self._tree()
        return [tree[k]["name"] for k in keys if k in tree]

    def path(self, key: str) -> str:
        tree, parts = self._tree(), []
        while key in tree:
            parts.append(tree[key]["name"])
            key = tree[key].get("parentCollection") or None
        return "/".join(reversed(parts))

    def excluded(self, item: dict) -> str:
        """The excluded folder that keeps the item out (see `excluded_by`), or ''."""
        return excluded_by([self.path(k) for k in item["data"].get("collections", [])], self.settings.excluded_collections)


def in_excluded(path: str, excluded: Iterable[str]) -> bool:
    """A collection path inside an excluded collection: the collection itself or
    one of its subcollections. Excluded collections are paths from the top
    ("Teaching", or "Projects/Old")."""
    for ex in excluded:
        ex = ex.strip().strip("/")
        if ex and (path == ex or path.startswith(ex + "/")):
            return True
    return False


def excluded_by(paths: list[str], excluded: Iterable[str]) -> str:
    """The excluded folder that keeps a paper out, or ''. A paper is left out
    only when every collection it is in is excluded: one also filed under a
    project or topic stays. A paper in no collection is never left out. The
    one rule for the pipeline and the app's Zotero copy (services/zotero.py)."""
    excluded = list(excluded)
    paths = [p for p in paths if p]
    if not paths or not excluded or not all(in_excluded(p, excluded) for p in paths):
        return ""
    return paths[0]


# ---------------------------- attachments -------------------------------
def local_path(att: dict, settings: PipelineSettings) -> str | None:
    """Where the attachment's file is on this machine, or None."""
    d, mode = att["data"], att["data"].get("linkMode", "")
    if mode.startswith("imported"):
        p = os.path.join(settings.zotero_data_dir, "storage", att["key"], d.get("filename", ""))
        return p if os.path.isfile(p) else None
    if mode == "linked_file":
        p = d.get("path", "")
        if p.startswith("attachments:") and settings.linked_base_dir:
            p = os.path.join(settings.linked_base_dir, p[len("attachments:") :])
        return p if p and os.path.isfile(p) else None
    return None


def annotatable(att: dict) -> bool:
    """Only PDF, EPUB and snapshot attachments have annotations; the Zotero API
    answers 400 when asked for the children of any other (e.g. a PubMed link)."""
    d = att["data"]
    return d.get("linkMode") != "linked_url" and d.get("contentType") in (
        "application/pdf",
        "application/epub+zip",
        "text/html",
    )


def gather(zot, item: dict) -> tuple[list[dict], list[tuple[dict, list[dict]]]]:
    """Child notes, and (attachment, annotations) pairs, for one item."""
    notes, groups = [], []
    for c in zot.everything(zot.children(item["key"])):
        t = c["data"].get("itemType")
        if t == "note":
            notes.append(c["data"])
        elif t == "attachment" and annotatable(c):
            # the local API answers no children for an attachment: its annotations come from the annotation list
            kids = zot.annotations_of(c["key"]) if getattr(zot, "is_local", False) else zot.everything(zot.children(c["key"]))
            anns = [a["data"] for a in kids if a["data"].get("itemType") == "annotation"]
            if anns:
                groups.append((c, anns))
    return notes, groups


# ---------------------------- web API extras ----------------------------
def api_base(zot) -> str:
    return f"https://api.zotero.org/users/{zot.library_id}"


def api_headers(zot, extra: dict | None = None) -> dict:
    h = {"Zotero-API-Key": zot.api_key, "Zotero-API-Version": "3"}
    h.update(extra or {})
    return h


def bibliography(zot, item_key: str, fetch=None) -> str:
    """APA reference string for an item, italics as _underscores_; '' on failure.
    `fetch(url, headers, params) -> dict` is injectable for tests."""
    from .zotero.local import LOCAL_LIBRARY, LOCAL_URL, is_local

    url, headers = (f"{LOCAL_URL}/{LOCAL_LIBRARY}/items/{item_key}", {}) if is_local(zot) else (f"{api_base(zot)}/items/{item_key}", api_headers(zot))
    try:
        data = (fetch or _requests_get_json)(url, headers, {"include": "bib", "style": "apa"})
        bib = data.get("bib", "")
    except Exception:  # noqa: BLE001 - optional decoration
        return ""
    bib = re.sub(r"<i>(.*?)</i>", r"_\1_", bib, flags=re.DOTALL)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", bib)).split())


def _requests_get_json(url: str, headers: dict, params: dict) -> dict:
    import requests

    r = requests.get(url, headers=headers, params=params, timeout=30)
    return r.json()


def html_to_text(s: str | None) -> str:
    s = re.sub(r"<(br|/p|/h\d|/li|/div)[^>]*>", "\n", s or "", flags=re.IGNORECASE)
    s = re.sub(r"<li[^>]*>", "- ", s, flags=re.IGNORECASE)
    s = html.unescape(re.sub(r"<[^>]+>", "", s))
    return "\n".join(ln.rstrip() for ln in s.splitlines() if ln.strip())
