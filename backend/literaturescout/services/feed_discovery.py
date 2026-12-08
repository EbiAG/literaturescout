"""
Feed discovery: from any URL a user pastes, the feeds it
could mean.

1. The URL itself, when it parses as a feed.
2. The page's `<link rel="alternate" type="application/rss+xml|atom+xml">`
   entries and anchors that say rss / atom / feed.
3. Publisher URL templates keyed by host, with the journal slug, id or
   ISSN taken from the URL or the page.
4. A few generic guesses (`/feed`, `/rss`, `/feed.xml`, ...).
5. A Crossref feed by the journal's ISSN, when the user pastes an ISSN, or
   when the page gives one and none of the publisher's feeds answered
   (publishers that block apps that fetch feeds, such as Annual Reviews).
   Only for a journal's own page: never on PubMed, and only when Crossref's
   name for the journal matches the page's title (a page listing papers
   from many journals carries their ISSNs too).

Every candidate is test-fetched (the same fetch the scout does) so the user
picks from feeds that answered, with title and entry count. Network access
is injected (`get`, `test`) so the logic is tested offline.
"""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, urlunsplit

from pydantic import BaseModel

from literaturescout_pipeline.scout import crossref_feed

from .feeds import TestFetchResult

log = logging.getLogger(__name__)

MAX_CANDIDATES = 8
ISSN_RE = re.compile(r"\b(\d{4})-?(\d{3}[\dXx])\b")
FEEDISH_RE = re.compile(r"(rss|atom|feed|\.xml)", re.IGNORECASE)
FEED_TYPES = {"application/rss+xml", "application/atom+xml", "application/rdf+xml", "application/xml", "text/xml"}


@dataclass
class Fetched:
    status: int
    content: bytes
    content_type: str = ""
    final_url: str = ""

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


Getter = Callable[[str], Fetched]
Tester = Callable[[str], TestFetchResult]
IssnLookup = Callable[[str], list[tuple[str, list[str]]]]  # query -> [(journal title, [ISSNs])]
ISSN_HOSTS = ("sciencedirect.com",)  # feeds keyed by ISSN; the page often refuses scripted clients
BLOCK_CODES = (403, 429, 503)  # how a site that blocks apps answers
BLOCKED_NOTE = (  # the page blocks the app; its other pages, and its feeds, may not
    "This site blocks automated fetches of its home page. Its other pages may still work. "
    "From the journal's home page, find the RSS link and paste the address it takes you to. "
    "If the feed is blocked too, paste the journal's ISSN."
)
BLOCKED_FEED_NOTE = (  # the feed itself blocks the app: Crossref is the way left
    "This feed blocks automated fetches. To fetch papers from this journal, paste the journal's ISSN. "
    "You'll find the ISSN on the journal's website, usually under About."
)
FEED_URL_RE = re.compile(r"(\.(xml|rss|atom)$|/rss\b|/feeds?\b|showfeed|[?&](feed|rss)=)", re.IGNORECASE)
TITLE_STOPWORDS = {"of", "the", "and", "for", "in", "on", "a", "an", "to"}


class Candidate(BaseModel):
    url: str
    source: str  # direct | link | anchor | template | guess | crossref
    label: str | None = None  # the link's title, or the template's publisher name
    test: TestFetchResult | None = None

    @property
    def ok(self) -> bool:
        return bool(self.test and self.test.ok)


class DiscoveryResult(BaseModel):
    input: str
    url: str  # the URL as fetched (scheme added)
    kind: str  # feed | page | blocked | error | issn (the input was an ISSN)
    status: int
    page_title: str | None = None
    issns: list[str] = []
    candidates: list[Candidate] = []
    note: str | None = None
    seconds: float = 0.0


# ---- entry point ---------------------------------------------------------------
def discover(url: str, get: Getter, test: Tester, limit: int = MAX_CANDIDATES, workers: int = 4, lookup_issns: IssnLookup | None = None) -> DiscoveryResult:
    t0 = time.time()
    raw = url.strip()
    if issn := crossref_feed.normal_issn(raw):
        cands = _tested([_crossref_candidate(issn)], test, 1, 1)
        title = cands[0].test.title if cands and cands[0].ok and cands[0].test else None
        return DiscoveryResult(input=raw, url=crossref_feed.feed_url(issn), kind="issn", status=200, page_title=title, issns=[issn], candidates=cands, seconds=_since(t0))
    url = raw if re.match(r"^https?://", raw, re.IGNORECASE) else f"https://{raw}"
    host = _host(url)
    note = _host_note(host)
    on_pubmed = _is_pubmed(host)  # a search lists papers from many journals: never offer one of them
    try:
        page = get(url)
    except Exception as e:  # noqa: BLE001 - a network error is a result
        issns, title = _issns_from_lookup(url, [], lookup_issns)
        cands = _tested(_dedupe(templates_for(url, issns)), test, limit, workers)
        return DiscoveryResult(input=raw, url=url, kind="error", status=0, page_title=title, issns=issns, candidates=cands, note=note or f"Could not reach the page: {str(e)[:200]}", seconds=_since(t0))

    if page.status != 200:
        issns, title = _issns_from_lookup(url, [], lookup_issns)
        cands = _tested(_dedupe(templates_for(url, issns)), test, limit, workers)
        # the ISSNs come from the registry lookup by the journal's name in the address, not from a page: no title to match
        cands = cands if on_pubmed else _with_crossref(cands, issns, test, title, match_title=False)
        kind = "page" if any(c.ok for c in cands) else "blocked"
        blocked_note = BLOCKED_FEED_NOTE if FEED_URL_RE.search(url) else BLOCKED_NOTE
        why = blocked_note if page.status in BLOCK_CODES else f"The page answered HTTP {page.status}."
        if kind == "page":
            why = f"The page answered HTTP {page.status}, but a feed for it answered."
        return DiscoveryResult(input=raw, url=url, kind=kind, status=page.status, page_title=title, issns=issns, candidates=cands, note=note or why, seconds=_since(t0))

    if looks_like_feed(page):
        direct = Candidate(url=url, source="direct", test=test(url))
        return DiscoveryResult(input=raw, url=url, kind="feed", status=200, candidates=[direct], note=note, seconds=_since(t0))

    html = page.text
    parsed = parse_page(html, page.final_url or url)
    issns = find_issns(html)
    issns, looked_up_title = _issns_from_lookup(url, issns, lookup_issns)
    if not parsed.title and looked_up_title:
        parsed.title = looked_up_title
    cands: list[Candidate] = []
    cands += [Candidate(url=h, source="link", label=t) for h, t in parsed.alternates]
    cands += templates_for(page.final_url or url, issns)
    cands += [Candidate(url=h, source="anchor", label=t) for h, t in parsed.anchors]
    cands += guesses_for(url)
    cands = _tested(_dedupe(cands), test, limit, workers)
    if not on_pubmed:
        cands = _with_crossref(cands, issns, test, parsed.title)
    if not note and not any(c.ok for c in cands) and any(c.test and c.test.status in BLOCK_CODES for c in cands):
        note = BLOCKED_FEED_NOTE
    if not cands and not note:
        note = "No feed link on this page and no known pattern for this publisher. Look for an RSS icon on the journal's site, or paste the feed address directly."
    return DiscoveryResult(input=raw, url=url, kind="page", status=200, page_title=parsed.title, issns=issns, candidates=cands, note=note, seconds=_since(t0))


def _issns_from_lookup(url: str, issns: list[str], lookup: IssnLookup | None) -> tuple[list[str], str | None]:
    """For publishers whose feeds are keyed by ISSN, ask the registry (Crossref)
    by the journal's slug when the page gave none."""
    host = _host(url).removeprefix("www.")
    if issns or lookup is None or host not in ISSN_HOSTS:
        return issns, None
    segs = [s for s in urlsplit(url).path.split("/") if s]
    slug = segs[1] if len(segs) >= 2 and segs[0] == "journal" else (segs[-1] if segs else "")
    query = " ".join(re.split(r"[-_+]+", slug)).strip()
    if not query or query.isdigit():
        return issns, None
    try:
        hits = lookup(query)
    except Exception as e:  # noqa: BLE001 - the lookup is a convenience
        log.debug("issn lookup failed: %s", e)
        return issns, None
    for title, found in hits[:1]:
        return [i for i in found if ISSN_RE.fullmatch(i)], title
    return issns, None


def crossref_issn_lookup(get_json: Callable[[str], dict], rows: int = 3) -> IssnLookup:
    """Crossref's journals index, no key needed: title words -> ISSNs."""

    def lookup(query: str) -> list[tuple[str, list[str]]]:
        from urllib.parse import quote

        data = get_json(f"https://api.crossref.org/journals?query={quote(query)}&rows={rows}")
        out = []
        for item in (data.get("message") or {}).get("items") or []:
            out.append((str(item.get("title") or query), [str(i) for i in item.get("ISSN") or []]))
        return out

    return lookup


# ---- the page ------------------------------------------------------------------
@dataclass
class ParsedPage:
    title: str | None = None
    alternates: list[tuple[str, str | None]] | None = None  # (href, title)
    anchors: list[tuple[str, str | None]] | None = None

    def __post_init__(self) -> None:
        self.alternates = self.alternates or []
        self.anchors = self.anchors or []


class _Collector(HTMLParser):
    def __init__(self, base: str):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.page = ParsedPage()
        self._in_title = False
        self._anchor: tuple[str, list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "title" and self.page.title is None:
            self._in_title = True
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            typ = a.get("type", "").lower().split(";")[0].strip()
            if "alternate" in rel and typ in FEED_TYPES and a.get("href"):
                self.page.alternates.append((urljoin(self.base, a["href"]), a.get("title") or None))  # type: ignore[union-attr]
        elif tag == "a" and a.get("href"):
            self._anchor = (urljoin(self.base, a["href"]), [])

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.page.title = (self.page.title or "") + data
        if self._anchor is not None:
            self._anchor[1].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "a" and self._anchor is not None:
            href, parts = self._anchor
            text = " ".join(" ".join(parts).split())
            feedish = FEEDISH_RE.search(href.rsplit("/", 1)[-1]) or re.search(r"\b(rss|atom|feed)\b", text, re.IGNORECASE)
            harmless = not href.lower().startswith(("mailto:", "javascript:")) and not re.search(r"feedback|feed-?forward|newsfeed-settings", href, re.IGNORECASE)
            if feedish and harmless:
                self.page.anchors.append((href, text or None))  # type: ignore[union-attr]
            self._anchor = None


def parse_page(html: str, base: str) -> ParsedPage:
    c = _Collector(base)
    try:
        c.feed(html[:1_500_000])
    except Exception as e:  # noqa: BLE001 - a broken page still gives what was read
        log.debug("page parse stopped: %s", e)
    if c.page.title:
        c.page.title = " ".join(c.page.title.split())[:200]
    return c.page


def looks_like_feed(page: Fetched) -> bool:
    ct = (page.content_type or "").lower()
    if any(t in ct for t in ("rss", "atom", "xml")) and "html" not in ct:
        return True
    head = page.content[:600].lstrip().lower()
    return head.startswith((b"<?xml", b"<rss", b"<feed")) or b"<rss" in head or b"<feed" in head


def find_issns(html: str) -> list[str]:
    """ISSNs on the page, most frequent first, as NNNN-NNNX."""
    counts: dict[str, int] = {}
    for m in ISSN_RE.finditer(html):
        a, b = m.group(1), m.group(2).upper()
        if a.startswith(("19", "20")) and b.isdigit() and len(html) > 0 and _looks_like_year_range(m, html):
            continue
        issn = f"{a}-{b}"
        if _issn_checksum_ok(issn):
            counts[issn] = counts.get(issn, 0) + 1
    return [k for k, _ in sorted(counts.items(), key=lambda kv: -kv[1])]


def _looks_like_year_range(m: re.Match, html: str) -> bool:
    """`2019-2024` is a year range, not an ISSN; the checksum catches most, this the rest."""
    tail = html[m.end() : m.end() + 1]
    return tail.isdigit()


def _issn_checksum_ok(issn: str) -> bool:
    digits = issn.replace("-", "")
    total = sum(int(d) * w for d, w in zip(digits[:7], range(8, 1, -1), strict=False))
    check = (11 - total % 11) % 11
    want = "X" if check == 10 else str(check)
    return digits[7] == want


# ---- publishers -------------------------------------------------------------------
def templates_for(url: str, issns: list[str]) -> list[Candidate]:
    """Feed URLs this publisher is known to serve, from the URL's host and
    path (journal slug, id or code) or the page's ISSN."""
    parts = urlsplit(url)
    host = parts.netloc.lower().removeprefix("www.")
    segs = [s for s in parts.path.split("/") if s]
    out: list[Candidate] = []

    def add(u: str, label: str) -> None:
        out.append(Candidate(url=u, source="template", label=label))

    if host == "nature.com" and segs:
        slug = segs[0]
        if slug not in ("articles", "search", "subjects", "collections"):
            add(f"https://www.nature.com/{slug}.rss", "Nature Portfolio")
    elif host == "sciencedirect.com":
        for issn in issns[:2]:
            add(f"https://rss.sciencedirect.com/publication/science/{issn.replace('-', '')}", "ScienceDirect")
        if len(segs) >= 2 and segs[0] == "journal" and not issns:
            add(f"https://rss.sciencedirect.com/publication/science/{segs[1]}", "ScienceDirect")
    elif host.endswith("onlinelibrary.wiley.com"):
        ids = [segs[1]] if len(segs) >= 2 and segs[0] == "journal" else []
        ids += [i.replace("-", "") for i in issns[:2]]
        for jid in dict.fromkeys(ids):
            add(f"https://{parts.netloc}/feed/{_wiley_issn(jid)}/most-recent", "Wiley")
            add(f"https://{parts.netloc}/action/showFeed?jc={jid}&type=etoc&feed=rss", "Wiley")
    elif host == "link.springer.com" and len(segs) >= 2 and segs[0] == "journal":
        add(f"https://link.springer.com/journal/{segs[1]}.rss", "Springer")
        add(f"https://link.springer.com/search.rss?facet-journal-id={segs[1]}&facet-content-type=Article", "Springer")
    elif host == "tandfonline.com":
        code = segs[1] if len(segs) >= 2 and segs[0] in ("journals", "toc", "loi") else None
        if code:
            add(f"https://www.tandfonline.com/feed/rss/{code}", "Taylor & Francis")
    elif host == "journals.plos.org" and segs:
        add(f"https://journals.plos.org/{segs[0]}/feed/atom", "PLOS")
    elif host == "frontiersin.org" and len(segs) >= 2 and segs[0] == "journals":
        add(f"https://www.frontiersin.org/journals/{segs[1]}/rss", "Frontiers")
    elif host == "elifesciences.org":
        add("https://elifesciences.org/rss/recent.xml", "eLife")
    elif host == "royalsocietypublishing.org" and len(segs) >= 2 and segs[0] == "journal":
        add(f"https://royalsocietypublishing.org/action/showFeed?type=etoc&feed=rss&jc={segs[1]}", "Royal Society")
    elif host == "pnas.org":
        add("https://www.pnas.org/action/showFeed?type=etoc&feed=rss&jc=pnas", "PNAS")
    elif host == "science.org" and len(segs) >= 2 and segs[0] == "journal":
        add(f"https://www.science.org/action/showFeed?type=etoc&feed=rss&jc={segs[1]}", "Science")
    elif host == "cell.com" and segs:
        add(f"https://www.cell.com/{segs[0]}/current.rss", "Cell Press")
        add(f"https://www.cell.com/{segs[0]}/inpress.rss", "Cell Press (in press)")
    elif host == "mdpi.com" and len(segs) >= 2 and segs[0] == "journal":
        add(f"https://www.mdpi.com/rss/journal/{segs[1]}", "MDPI")
    # Not derivable (checked live 2026-11-09): Oxford Academic (rss/site_<n>/<m>.xml), Royal Society
    # (rss/site_<n>/<m>.xml; showFeed is kept above because it works elsewhere), bioRxiv collections.
    return out


def _crossref_candidate(issn: str) -> Candidate:
    return Candidate(url=crossref_feed.feed_url(issn), source="crossref", label="Crossref")


def _with_crossref(cands: list[Candidate], issns: list[str], test: Tester, page_title: str | None, match_title: bool = True) -> list[Candidate]:
    """When none of the publisher's feeds answered: the journal through Crossref,
    by the page's ISSN (print and online ISSN name the same journal, so the
    first that Crossref knows). Only a Crossref feed that answered is added, and,
    with `match_title`, only when Crossref's name for the journal is in the
    page's title: an ISSN on a page that lists other journals' papers is not
    the page's journal."""
    if not issns or any(c.ok for c in cands):
        return cands
    for issn in issns[:2]:
        tried = _tested([_crossref_candidate(issn)], test, 1, 1)
        if not (tried and tried[0].ok):
            continue
        if match_title and not _names_journal(page_title, tried[0].test.title if tried[0].test else None):
            continue
        return tried + cands
    return cands


def _title_words(text: str) -> set[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z0-9]+", plain) if w not in TITLE_STOPWORDS}


def _names_journal(page_title: str | None, journal: str | None) -> bool:
    """Every word of the journal's name is in the page's title ("Annual Review of
    Entomology" in "Annual Review of Entomology | Annual Reviews")."""
    if not page_title or not journal:
        return False
    words = _title_words(journal)
    return bool(words) and words <= _title_words(page_title)


def _is_pubmed(host: str) -> bool:
    return "pubmed.ncbi.nlm.nih.gov" in host or host.endswith("ncbi.nlm.nih.gov")


def _wiley_issn(jid: str) -> str:
    """Wiley feed paths take the ISSN with its hyphen (1365-2656); journal ids on
    the site drop it (13652656)."""
    digits = jid.replace("-", "")
    return f"{digits[:4]}-{digits[4:]}" if len(digits) == 8 else jid


def guesses_for(url: str) -> list[Candidate]:
    parts = urlsplit(url)
    origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
    path = parts.path.rstrip("/")
    here = urlunsplit((parts.scheme, parts.netloc, path, "", ""))
    out = []
    seen = set()
    for u in (f"{here}/feed", f"{here}/rss", f"{here}/feed.xml", f"{here}/rss.xml", f"{origin}/feed", f"{origin}/rss.xml", f"{origin}/feed.xml", f"{origin}/atom.xml"):
        if u not in seen:
            seen.add(u)
            out.append(Candidate(url=u, source="guess"))
    return out


def _host_note(host: str) -> str | None:
    if _is_pubmed(host):
        return (
            "To follow a PubMed search, run the search on PubMed and click Create RSS under the search box. "
            "Under Number of items displayed, choose a number based on how many papers on your topic come out in a day. "
            "Click Create RSS, then Copy, and paste the address here."
        )
    if "scholar.google" in host:
        return "Google Scholar has no RSS feeds. Its alerts come only by e-mail."
    if host.endswith("biorxiv.org"):  # the pages block the app, the subject feeds (connect.biorxiv.org) do not
        return (
            "bioRxiv lists its subject feeds at biorxiv.org/alertsrss. The app can't open that page, "
            "so copy the link of the subject you want and paste the link here."
        )
    if host.endswith("academic.oup.com"):  # the pages block the app, the feeds (/rss/site_...) do not
        return (
            "Oxford Academic blocks the app from its pages, but not from its feeds. From the journal's home page, "
            "find the RSS link. Copy the link of the feed you want and paste the link here."
        )
    return None


# ---- testing the candidates ---------------------------------------------------------------
def _dedupe(cands: list[Candidate]) -> list[Candidate]:
    seen: set[str] = set()
    out = []
    for c in cands:
        key = c.url.rstrip("/").lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(c)
    return out


def _tested(cands: list[Candidate], test: Tester, limit: int, workers: int) -> list[Candidate]:
    # the cheap guesses go last and only fill what the page and the templates left
    firsts = [c for c in cands if c.source != "guess"][:limit]
    room = limit - len(firsts)
    chosen = firsts + ([c for c in cands if c.source == "guess"][:room] if room > 0 else [])
    if not chosen:
        return []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(chosen)))) as pool:
        results = list(pool.map(lambda c: _safe_test(test, c.url), chosen))
    for c, r in zip(chosen, results, strict=False):
        c.test = r
    order = {"direct": 0, "link": 1, "template": 2, "anchor": 3, "guess": 4, "crossref": 5}
    chosen.sort(key=lambda c: (0 if c.ok else 1, -(c.test.entries if c.test else 0), order.get(c.source, 9)))
    # guesses are a fallback: once a linked or templated feed answered they only repeat it
    if any(c.ok and c.source != "guess" for c in chosen):
        chosen = [c for c in chosen if c.source != "guess"]
    elif any(c.ok for c in chosen):
        chosen = [c for c in chosen if c.ok or c.source != "guess"]
    else:
        chosen = [c for c in chosen if c.source != "guess"] or chosen[:1]
    return chosen


def _safe_test(test: Tester, url: str) -> TestFetchResult:
    try:
        return test(url)
    except Exception as e:  # noqa: BLE001
        return TestFetchResult(url=url, ok=False, status=0, error=str(e)[:200], seconds=0.0)


def _host(url: str) -> str:
    return urlsplit(url).netloc.lower()


def _since(t0: float) -> float:
    return round(time.time() - t0, 2)
