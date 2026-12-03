"""
Feed fetch, dedup and abstract enrichment.

Steps:
  1. read the active feed URLs, pull every entry, log one report row per
     feed (contracts/run-report.md);
  2. dual-key dedup against `seen_papers.json`: a paper is known when its
     normalised DOI or its normalised title was seen before;
  3. Crossref for the DOI behind an Elsevier PII (ScienceDirect feeds carry
     the PII in place of a DOI), then Europe PMC, OpenAlex and
     the publisher page for papers with a missing, short or boilerplate
     abstract (also resolves canonical DOIs);
  4. flag `abstract_status` ("ok" / "title-only"), record survivors as seen,
     prune records older than `prune_days`.

The published DOI is kept as found (`doi`); `norm_doi` is used for matching
only (Research Square needs its `/v1`). Network access goes
through two injectable callables so tests run offline.
"""

from __future__ import annotations

import html
import json
import os
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from . import crossref_feed

Log = Callable[[str], None]

EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
OPENALEX = "https://api.openalex.org/works"
CROSSREF = "https://api.crossref.org/works"
PII_RE = re.compile(r"^S\d{4}-?\d{3}[\dX]\(?\d{2}\)?\d{5}-?[\dX]$", re.IGNORECASE)  # an Elsevier PII, e.g. S0003347226002630 (ISSN check digit may be X)
# a "canonical DOI" a title search must never bring back: figshare deposits supplementary data under the paper's title
IGNORED_DOI_PREFIXES = ("10.6084/",)

JUNK_TITLES = [
    "in this issue", "issue information", "table of contents", "front cover",
    "editorial board", "author index", "books received", "correction:", "erratum:",
]


@dataclass
class FetchSettings:
    feed_list: Path
    tracker: Path  # seen_papers.json
    prune_days: int = 90
    min_abstract_chars: int = 200
    contact_email: str = ""  # identifies the app to Europe PMC / OpenAlex (polite)
    enrich: bool = True
    scrape: bool = True  # publisher page as the last resort
    timeout: int = 20  # feeds and publisher pages
    lookup_timeout: int = 10  # Crossref, Europe PMC and OpenAlex, per request
    lookup_skip_after: int = 3  # a lookup service that fails this many times in a row is skipped for the rest of the run (0 = never)
    polite_sleep: float = 0.2
    held_file: Path | None = None  # papers the hourly checks set aside (checks.py); collected and cleared by a run
    checks_file: Path | None = None  # feed_checks.json: each feed's record for the checks and the busy rule


class SourceHealth:
    """Per-run circuit breaker for the lookup services: after `skip_after`
    failures in a row (timeouts, 5xx) a service is left alone for the rest of
    the run, so a slow Europe PMC costs one bad streak and not twenty seconds
    per paper. A success resets the streak; 0 never skips."""

    def __init__(self, skip_after: int = 3, log: Log = lambda s: None):
        self.skip_after = skip_after
        self.log = log
        self.failures: dict[str, int] = {}
        self.skipped: set[str] = set()

    def available(self, name: str) -> bool:
        return name not in self.skipped

    def ok(self, name: str) -> None:
        self.failures[name] = 0

    def failed(self, name: str) -> None:
        self.failures[name] = self.failures.get(name, 0) + 1
        if self.skip_after and self.failures[name] >= self.skip_after and name not in self.skipped:
            self.skipped.add(name)
            self.log(f"    [enrich] {name} failed {self.failures[name]} times in a row: skipped for the rest of this run.")


@dataclass
class FeedRow:
    url: str
    title: str | None = None
    status: int = 0
    entries: int = 0
    new: int = 0
    error: str | None = None
    seconds: float = 0.0
    missing_at: str | None = None  # a check or this run found none of its papers known: some may have dropped off
    missing_entries: int = 0


@dataclass
class FetchResult:
    papers: list[dict] = field(default_factory=list)  # new papers, enriched, with abstract_status
    feeds: list[dict] = field(default_factory=list)  # run-report rows
    seen: dict = field(default_factory=dict)  # the tracker to write back
    filled: int = 0  # abstracts found by enrichment
    dropped_dupes: int = 0  # found to be known once the DOI came back (Crossref for a PII, or the canonical DOI from enrichment)
    checks: dict = field(default_factory=dict)  # feed_checks.json as the run leaves it (saved by run_fetch)
    held: int = 0  # papers the hourly checks had set aside, collected by this run

    @property
    def title_only(self) -> int:
        return sum(1 for p in self.papers if p.get("abstract_status") == "title-only")


# ------------------------------------------------------------------ text --
def clean_html(raw: str | None) -> str:
    if not raw:
        return ""
    from bs4 import BeautifulSoup

    return BeautifulSoup(raw, "html.parser").get_text(separator=" ", strip=True)


def clean_abstract(raw: str | None) -> str:
    """An abstract, or "" when the feed only carried publisher boilerplate."""
    text = clean_html(raw)
    low = text[:150].lower()
    if "publication date:" in text[:100].lower():
        return ""
    if ", volume " in low and ", page " in low:
        return ""
    if len(text) < 200 and re.search(r",\s*Volume\s+\d+", text, re.IGNORECASE):
        return ""
    return text


def clean_doi(doi: str | None) -> str | None:
    """The DOI as published: URL and 'doi:' prefix removed, case and version kept."""
    if not doi:
        return None
    d = doi.strip()
    d = re.sub(r"^https?://(dx\.)?doi\.org/", "", d, flags=re.IGNORECASE)
    d = re.sub(r"^doi:", "", d, flags=re.IGNORECASE)
    return d or None


def norm_doi(doi: str | None) -> str | None:
    """Matching key only: lowercase, no prefix, preprint version collapsed."""
    d = clean_doi(doi)
    if not d:
        return None
    d = d.lower()
    d = re.sub(r"v\d+$", "", d)
    return d or None


def norm_title(title: str | None) -> str | None:
    if not title:
        return None
    t = html.unescape(title)
    t = unicodedata.normalize("NFKD", t).lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t if len(t) >= 20 else None


def extract_id(entry: dict) -> str | None:
    """A DOI, else an Elsevier PII, from the feed entry."""
    for field_ in ("prism_doi", "dc_identifier", "identifier", "id", "link"):
        val = str(entry.get(field_, "") or "")
        m = re.search(r"(10\.\d{4,9}/[-._;()/:a-zA-Z0-9]+)", val)
        if m:
            return m.group(1)
    for field_ in ("id", "link"):
        val = str(entry.get(field_, "") or "")
        m = re.search(r"pii/([a-zA-Z0-9]+)", val, re.IGNORECASE)
        if m:
            return m.group(1)
    return None


def entry_journal(entry: dict) -> str | None:
    """The journal a feed item names for itself: `prism:publicationName`
    (most publishers), `dc:source` (PubMed), or the item's `<source>` title."""
    source = entry.get("source")
    for val in (entry.get("prism_publicationname"), entry.get("dc_source"), source.get("title") if isinstance(source, dict) else None):
        raw = str(val or "").strip()
        if raw and "://" not in raw and (name := clean_html(raw)):
            return name
    return None


def entry_paper(entry: dict, url: str, journal: str) -> dict | None:
    """A feed entry as a paper (with its match keys `_dkey`, `_tnorm`), or None for a junk title ("In this issue")."""
    title = clean_html(entry.get("title", "No Title"))
    if any(j in title.lower() for j in JUNK_TITLES):
        return None
    raw_id = extract_id(entry)
    return {
        "title": title,
        "journal": entry_journal(entry) or journal,
        "feed": url,
        "doi": clean_doi(raw_id),
        "link": entry.get("link", "N/A"),
        "abstract": clean_abstract(entry.get("summary", entry.get("description", ""))),
        "_tnorm": norm_title(title) or link_key(entry.get("link")),
        "_dkey": norm_doi(raw_id),
    }


def link_key(link: str | None) -> str | None:
    """The match key of a paper with no DOI and a title too short to match on ("Whence dragons?",
    a journal's news item): its address. Without it such an item came back at every run."""
    link = (link or "").strip()
    return f"url:{link.lower()}" if link.startswith("http") else None


def _known(p: dict, dois: set, titles: set) -> bool:
    dkey, tnorm = paper_keys(p)
    return bool((dkey and dkey in dois) or (tnorm and tnorm in titles))


def paper_keys(p: dict) -> tuple[str | None, str | None]:
    """(normalised DOI, normalised title) of a paper, from its keys or worked out again."""
    return p.get("_dkey") or norm_doi(p.get("doi")), p.get("_tnorm") or norm_title(p.get("title")) or link_key(p.get("link"))


def read_feed_urls(path: Path) -> list[str]:
    """Active URLs in file order (comments and paused lines skipped)."""
    text = Path(path).read_text(encoding="utf-8-sig")
    return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]


# --------------------------------------------------------------- tracker --
def load_tracker(path: Path) -> tuple[dict, set[str], set[str]]:
    seen: dict = {}
    dois: set[str] = set()
    titles: set[str] = set()
    if Path(path).is_file():
        raw = json.loads(Path(path).read_text(encoding="utf-8-sig") or "{}")
        for key, val in raw.items():
            if isinstance(val, str):  # legacy: a bare date
                val = {"date_added": val, "journal": "Legacy", "title": "Legacy", "id_type": "Unknown"}
            seen[key] = val
            nt = norm_title(val.get("title", "")) or (key if key.startswith("url:") else None)
            if nt:
                titles.add(nt)
            if val.get("id_type") == "DOI/PII":
                src = val.get("doi") if val.get("doi") not in (None, "N/A") else key
                nd = norm_doi(src)
                if nd:
                    dois.add(nd)
            if val.get("pii"):  # resolved to a DOI once; the feed still carries the PII
                dois.add(norm_doi(val["pii"]))
    return seen, dois, titles


def prune_tracker(seen: dict, days: int, today: datetime) -> dict:
    cutoff = (today - timedelta(days=days)).strftime("%Y-%m-%d")
    return {k: v for k, v in seen.items() if (v.get("date_added") or "9999") >= cutoff}


def write_json(path: Path, data: Any) -> None:
    """Temp file + replace: safe against a mid-write sync."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    os.replace(tmp, path)


# ------------------------------------------------------------- the fetch --
def default_get():
    """A cloudscraper session (publishers behind Cloudflare)."""
    import cloudscraper

    scraper = cloudscraper.create_scraper(browser={"browser": "chrome", "platform": "windows", "desktop": True})

    def get(url: str, timeout: int = 20, params: dict | None = None, headers: dict | None = None):
        return scraper.get(url, timeout=timeout, params=params, headers=headers)

    return get


def fetch(settings: FetchSettings, get=None, get_json=None, log: Log = lambda s: None, now: datetime | None = None) -> FetchResult:
    """The whole stage. `get(url, timeout)` returns an object with
    `.status_code` and `.content`; `get_json(url, params, headers, timeout)`
    returns parsed JSON or raises. Both default to live HTTP."""
    import feedparser

    get = get or default_get()
    get_json = get_json or _default_get_json
    now = now or datetime.now()
    today = now.strftime("%Y-%m-%d")

    seen, seen_dois, seen_titles = load_tracker(settings.tracker)
    log(f"Loaded {len(seen)} seen records ({len(seen_dois)} DOIs / {len(seen_titles)} titles).")
    urls = read_feed_urls(settings.feed_list)
    log(f"Found {len(urls)} RSS feeds to check.")

    from . import checks

    state = checks.load_state(settings.checks_file)
    held = checks.load_held(settings.held_file)
    held = [p for p in held if not _known(p, seen_dois, seen_titles)]  # a list a run could not clear: collected already
    for p in held:  # known, so the feed's copy is not collected twice
        dkey, tnorm = paper_keys(p)
        if dkey:
            seen_dois.add(dkey)
        if tnorm:
            seen_titles.add(tnorm)
    at = now.isoformat(timespec="seconds")

    result = FetchResult(seen=seen)
    for url in urls:
        row = FeedRow(url=url)
        t0 = time.monotonic()
        try:
            crossref = crossref_feed.is_feed(url)
            items: list = []
            resp_headers = None
            if crossref:
                # a journal followed by its ISSN: Crossref's works since the last good fetch
                since, rows = crossref_feed.window(state.get(url), now.date())
                try:
                    title, items, _total = crossref_feed.fetch(get_json, url, since, rows, contact_headers(settings), settings.timeout)
                    row.status = 200
                    log(f"  [crossref] {url}: {len(items)} paper(s) registered since {since.isoformat()}")
                except Exception as e:
                    status = getattr(getattr(e, "response", None), "status_code", None)
                    if not status:
                        raise
                    row.status, title = int(status), None
            else:
                resp = get(url, timeout=settings.timeout)
                row.status = int(getattr(resp, "status_code", 0) or 0)
                if row.status == 200:
                    feed = feedparser.parse(resp.content)
                    items, title = feed.entries, feed.feed.get("title")
                    resp_headers = getattr(resp, "headers", None)
            if row.status != 200:
                row.error = f"HTTP {row.status}"
                log(f"  [!] HTTP Error {row.status}: server blocked or failed. {url}")
            else:
                row.entries = len(items)
                row.title = title or None
                if not items and not crossref:  # a quiet day for a Crossref feed is no fault
                    row.error = "0 entries"
                    log(f"  [!] Warning: reached the URL, but the feed has 0 entries. {url}")
                journal = row.title or "Unknown Journal"
                before = checks.read_before(state, url)
                considered = known = 0
                for entry in items:
                    p = entry_paper(entry, url, journal)
                    if p is None:
                        continue
                    considered += 1
                    dkey, tnorm = p["_dkey"], p["_tnorm"]
                    if (dkey and dkey in seen_dois) or (tnorm and tnorm in seen_titles):
                        known += 1
                        continue
                    if dkey:
                        seen_dois.add(dkey)
                    if tnorm:
                        seen_titles.add(tnorm)
                    result.papers.append(p)
                    row.new += 1
                rec = checks.note_read(state, url, today, resp_headers)
                # a Crossref fetch asks for everything since the last one, so nothing drops off
                if not crossref and before and considered >= checks.MISSING_MIN and not known:
                    checks.note_missing(rec, at, considered)
        except Exception as e:  # noqa: BLE001 - one bad feed must not stop the run
            row.error = str(e).splitlines()[0][:200] if str(e) else type(e).__name__
            log(f"  [!] Failed to parse {url}: {row.error}")
        row.seconds = round(time.monotonic() - t0, 1)
        result.feeds.append(asdict(row))

    # the papers the hourly checks set aside count as new for their feed
    if held:
        rows = {f["url"]: f for f in result.feeds}
        for p in held:
            result.papers.append(p)
            if p.get("feed") in rows:
                rows[p["feed"]]["new"] += 1
        result.held = len(held)
        log(f">>> {len(held)} paper(s) set aside by the hourly checks.")
    for f in result.feeds:
        rec = state.get(f["url"])
        if not isinstance(rec, dict):
            continue
        if rec.get("missing"):
            f["missing_at"], f["missing_entries"] = rec["missing"].get("at"), int(rec["missing"].get("entries") or 0)
            rec.pop("missing", None)
        if f["status"] == 200 and not f["error"]:
            checks.note_run(state, f["url"], today, f["new"], f["entries"])
    result.checks = state
    log(f">>> Discovered {len(result.papers)} new papers across all feeds (after dedup).")

    if settings.enrich and result.papers:
        health = SourceHealth(settings.lookup_skip_after, log)
        # ScienceDirect feeds carry Elsevier's PII instead of a DOI; Crossref knows the DOI it belongs to.
        # Resolved for every such paper, abstract or not: a PII in the DOI field makes a link that fails.
        resolved = 0
        after_pii = []
        for p in result.papers:
            if p["doi"] and PII_RE.match(p["doi"]):
                real = crossref_pii_lookup(p["doi"], get_json, settings, log, health)
                if settings.polite_sleep:
                    time.sleep(settings.polite_sleep)
                if real:
                    rkey = norm_doi(real)
                    if rkey in seen_dois:  # the same paper, seen through another feed under its DOI
                        result.dropped_dupes += 1
                        continue
                    seen_dois.add(rkey)
                    p["doi"], p["_dkey"], p["pii"] = clean_doi(real), rkey, p["doi"]
                    resolved += 1
                else:
                    p["doi"], p["pii"] = None, p["doi"]  # the PII stays on the record, never as the DOI
            after_pii.append(p)
        result.papers = after_pii
        if resolved:
            log(f">>> Crossref: {resolved} ScienceDirect PII(s) resolved to DOIs.")
        kept = []
        for p in result.papers:
            if len(p["abstract"]) >= settings.min_abstract_chars:
                kept.append(p)
                continue
            abstract, canon = europe_pmc_lookup(p["doi"], p["title"], get_json, settings, log, health)
            if settings.polite_sleep:
                time.sleep(settings.polite_sleep)
            if not abstract:
                oa_abs, oa_doi = openalex_lookup(p["doi"], p["title"], get_json, settings, log, health)
                abstract = oa_abs or abstract
                canon = canon or oa_doi
            ckey = norm_doi(canon)
            if ckey and ckey.startswith(IGNORED_DOI_PREFIXES):
                ckey = None  # a dataset deposited under the paper's title, not the paper
            if ckey and ckey != p["_dkey"]:
                if ckey in seen_dois:
                    result.dropped_dupes += 1
                    continue
                if not (p.get("pii") and p["doi"]):
                    # Crossref's DOI for a PII is authoritative; a title search can land on the
                    # paper's preprint, whose DOI must not replace it (it still counts for the duplicate check above)
                    seen_dois.add(ckey)
                    p["doi"], p["_dkey"] = clean_doi(canon), ckey
            if abstract:
                p["abstract"] = abstract
                result.filled += 1
            elif settings.scrape:
                scraped = scrape_abstract(p["link"], get, settings)
                if scraped and len(scraped) >= settings.min_abstract_chars:
                    p["abstract"] = scraped
                    result.filled += 1
            kept.append(p)
        result.papers = kept
        if result.filled or result.dropped_dupes:
            log(f">>> Enrichment: filled {result.filled} abstract(s), dropped {result.dropped_dupes} duplicate(s).")
        # the journal each paper was published in: Crossref's name for the DOI, else what the item said, else the feed's title
        with_doi = [p for p in result.papers if p["doi"] and not PII_RE.match(p["doi"])]
        journals = crossref_journals([p["doi"] for p in with_doi], get_json, settings, log, health)
        named = 0
        for p in with_doi:
            name = journals.get(p["doi"].lower())
            if name:
                p["journal"] = name
                named += 1
        if with_doi:
            log(f">>> Crossref: journal names for {named} of {len(with_doi)} paper(s) with a DOI.")

    for p in result.papers:
        p["abstract_status"] = "ok" if len(p["abstract"]) >= settings.min_abstract_chars else "title-only"
        key = p["_dkey"] or p["_tnorm"] or p["title"]
        seen[key] = {
            "date_added": today,
            "journal": p["journal"],
            "title": p["title"],
            "doi": p["doi"] or "N/A",
            "id_type": "DOI/PII" if p["doi"] else "Title Fallback",
        }
        if p.get("pii"):
            seen[key]["pii"] = p["pii"]  # the feed keeps showing the PII: known under that too (load_tracker)
        p.pop("_tnorm", None)
        p.pop("_dkey", None)
    if result.title_only:
        log(f">>> {result.title_only} paper(s) are title-only (no abstract found).")
    result.seen = prune_tracker(seen, settings.prune_days, now)
    return result


def load_waiting(batch_file: Path) -> list[dict]:
    """The papers waiting for the digest (`daily_batch.json`); [] when there is
    no list or it cannot be read."""
    try:
        data = json.loads(Path(batch_file).read_text(encoding="utf-8-sig")) or []
    except (ValueError, OSError):
        return []
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


def add_waiting(batch_file: Path, papers: list[dict]) -> list[dict]:
    """Add newly fetched papers to the waiting list, skipping any already on
    it (by DOI, else title), and write it. Returns the whole list. The papers
    are already in the tracker, so a paper on the list is never fetched again:
    it stays until a digest has ranked or screened it."""
    waiting = load_waiting(batch_file)

    def key(p: dict) -> str:
        return norm_doi(p.get("doi")) or norm_title(p.get("title", "")) or p.get("title", "")

    old = {key(p) for p in waiting}
    merged = waiting + [p for p in papers if key(p) not in old]
    if len(merged) != len(waiting):
        write_json(batch_file, merged)
    return merged


# ------------------------------------------------------------- enrichment --
def _default_get_json(url: str, params: dict | None = None, headers: dict | None = None, timeout: int = 20):
    import requests

    r = requests.get(url, params=params, headers=headers, timeout=timeout)
    r.raise_for_status()
    return r.json()


def contact_headers(settings: FetchSettings) -> dict:
    """The User-Agent for the lookup services (Crossref's polite pool)."""
    return {"User-Agent": f"LiteratureScout (mailto:{settings.contact_email})" if settings.contact_email else "LiteratureScout"}


def crossref_pii_lookup(pii: str, get_json, settings: FetchSettings, log: Log, health: SourceHealth | None = None) -> str | None:
    """The DOI Crossref records for an Elsevier PII (deposited as the work's
    alternative-id), or None when it is not there yet (in-press articles)."""
    health = health or SourceHealth(0)
    if not health.available("Crossref"):
        return None
    pii = pii.upper()  # Crossref's filter is case-sensitive; PIIs are upper-case
    headers = {"User-Agent": f"LiteratureScout (mailto:{settings.contact_email})" if settings.contact_email else "LiteratureScout"}
    params = {"filter": f"alternative-id:{pii}", "rows": 1, "select": "DOI,alternative-id"}
    try:
        data = get_json(CROSSREF, params=params, headers=headers, timeout=settings.lookup_timeout)
        items = ((data.get("message") or {}).get("items")) or []
        health.ok("Crossref")
    except Exception as e:  # noqa: BLE001
        health.failed("Crossref")
        log(f"    [enrich] Crossref PII lookup failed: {str(e)[:120]}")
        return None
    for item in items:
        alt = [str(a).upper() for a in (item.get("alternative-id") or [])]
        if item.get("DOI") and (not alt or pii.upper() in alt):
            return str(item["DOI"])
    return None


def crossref_journals(dois: list[str], get_json, settings: FetchSettings, log: Log, health: SourceHealth | None = None, batch: int = 50) -> dict[str, str]:
    """Lower-case DOI -> the journal (`container-title`) Crossref records for
    it, fifty DOIs per request. Preprints and DOIs Crossref does not know are
    simply absent."""
    health = health or SourceHealth(0)
    headers = {"User-Agent": f"LiteratureScout (mailto:{settings.contact_email})" if settings.contact_email else "LiteratureScout"}
    out: dict[str, str] = {}
    wanted = list(dict.fromkeys(d.lower() for d in dois if d))
    for i in range(0, len(wanted), batch):
        if not health.available("Crossref"):
            break
        chunk = wanted[i : i + batch]
        params = {"filter": ",".join(f"doi:{d}" for d in chunk), "rows": len(chunk), "select": "DOI,container-title"}
        try:
            data = get_json(CROSSREF, params=params, headers=headers, timeout=settings.lookup_timeout)
            health.ok("Crossref")
        except Exception as e:  # noqa: BLE001
            health.failed("Crossref")
            log(f"    [enrich] Crossref journal lookup failed: {str(e)[:120]}")
            continue
        for item in ((data.get("message") or {}).get("items")) or []:
            titles = item.get("container-title") or []
            if item.get("DOI") and titles and str(titles[0]).strip():
                out[str(item["DOI"]).lower()] = clean_html(str(titles[0]))
        if settings.polite_sleep:
            time.sleep(settings.polite_sleep)
    return out


def europe_pmc_lookup(doi: str | None, title: str, get_json, settings: FetchSettings, log: Log, health: SourceHealth | None = None) -> tuple[str | None, str | None]:
    health = health or SourceHealth(0)
    headers = {"User-Agent": f"LiteratureScout (mailto:{settings.contact_email})" if settings.contact_email else "LiteratureScout"}
    attempts = []
    if doi and re.match(r"10\.\d", doi):
        attempts.append(("doi", f"DOI:{doi}"))
    if title:
        attempts.append(("title", 'TITLE:"' + title.replace('"', " ") + '"'))
    for kind, query in attempts:
        if not health.available("Europe PMC"):
            return None, None
        try:
            data = get_json(EUROPE_PMC, params={"query": query, "format": "json", "resultType": "core", "pageSize": 1}, headers=headers, timeout=settings.lookup_timeout)
            results = (data.get("resultList") or {}).get("result") or []
            health.ok("Europe PMC")
        except Exception as e:  # noqa: BLE001
            health.failed("Europe PMC")
            log(f"    [enrich] Europe PMC {kind} lookup failed: {str(e)[:120]}")
            continue
        if not results:
            continue
        hit = results[0]
        if kind == "title" and norm_title(hit.get("title", "")) != norm_title(title):
            continue
        if _ignored_hit(hit.get("doi")):
            continue
        abstract = hit.get("abstractText")
        if abstract:
            return clean_html(abstract), hit.get("doi")
    return None, None


def _ignored_hit(doi: str | None) -> bool:
    """A title search that lands on a figshare deposit (the paper's supplementary data):
    neither its DOI nor its description, which is the dataset's, belongs to the paper."""
    nd = norm_doi(doi) or ""
    return nd.startswith(IGNORED_DOI_PREFIXES)


def openalex_lookup(doi: str | None, title: str, get_json, settings: FetchSettings, log: Log, health: SourceHealth | None = None) -> tuple[str | None, str | None]:
    health = health or SourceHealth(0)
    common = {"mailto": settings.contact_email} if settings.contact_email else {}
    attempts = []
    if doi and re.match(r"10\.\d", doi):
        attempts.append(("doi", f"{OPENALEX}/doi:{doi}", common))
    if title:
        attempts.append(("title", OPENALEX, {**common, "filter": f"title.search:{title.replace(',', ' ').replace(chr(34), '')}", "per-page": 1}))
    for kind, url, params in attempts:
        if not health.available("OpenAlex"):
            return None, None
        try:
            data = get_json(url, params=params, headers=None, timeout=settings.lookup_timeout)
            work = data if kind == "doi" else ((data.get("results") or [None])[0])
            health.ok("OpenAlex")
        except Exception as e:  # noqa: BLE001
            health.failed("OpenAlex")
            log(f"    [enrich] OpenAlex {kind} lookup failed: {str(e)[:120]}")
            continue
        if not work:
            continue
        if kind == "title" and norm_title(work.get("title", "")) != norm_title(title):
            continue
        if _ignored_hit(work.get("doi")):
            continue
        abstract = reconstruct_abstract(work.get("abstract_inverted_index"))
        if abstract:
            return abstract, work.get("doi")
    return None, None


def reconstruct_abstract(inv: dict | None) -> str | None:
    if not inv:
        return None
    positions: dict[int, str] = {}
    for word, idxs in inv.items():
        for i in idxs:
            positions[i] = word
    return " ".join(positions[i] for i in sorted(positions)) or None


def scrape_abstract(url: str | None, get, settings: FetchSettings) -> str:
    """Last resort: the publisher's page (ScienceDirect and Wiley blocks, else meta tags)."""
    if not url or url == "N/A":
        return ""
    try:
        if settings.polite_sleep:
            time.sleep(min(2.0, settings.polite_sleep * 10))
        resp = get(url, timeout=max(settings.timeout - 5, 5))
        if getattr(resp, "status_code", 0) != 200:
            return ""
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(resp.content, "html.parser")
        if "sciencedirect.com" in url:
            div = soup.find("div", class_=re.compile("abstract", re.IGNORECASE))
            if div:
                for h2 in div.find_all("h2"):
                    h2.decompose()
                return clean_html(div.get_text(separator=" ", strip=True))
        elif "wiley.com" in url:
            sec = soup.find("section", class_=re.compile("abstract", re.IGNORECASE))
            if sec:
                return clean_html(sec.get_text(separator=" ", strip=True))
        meta = soup.find("meta", attrs={"name": re.compile(r"description|citation_abstract", re.IGNORECASE)})
        if meta and meta.get("content"):
            content = clean_html(meta["content"])
            if len(content) > 100 and "publication date:" not in content.lower():
                return content
    except Exception:  # noqa: BLE001, S110 - a failed scrape just leaves the paper title-only
        pass
    return ""
