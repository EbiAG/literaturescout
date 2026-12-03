"""
Crossref feeds: one journal followed by its ISSN, for publishers that block
apps that fetch feeds (Annual Reviews answers HTTP 403 to the app).

A Crossref feed is an ordinary line in the feed list,
`https://api.crossref.org/journals/<ISSN>/works`, so pausing, renaming,
sections, health and history work unchanged. Fetch feeds adds the query:
journal articles by registration date, newest first.

- The first fetch takes the papers registered in the last `FIRST_DAYS` days,
  at most `FIRST_ROWS`, so a year of old papers does not flood the next digest.
- Later fetches take everything registered since the feed's last good
  fetch, with `OVERLAP_DAYS` days' overlap, at most `LATER_ROWS`. A busy
  journal loses nothing between two fetches, so the hourly checks leave
  Crossref feeds out.

Each work becomes a feed-entry dict for `fetch.entry_paper`: title, DOI,
link, journal and abstract (Crossref's JATS tags stripped later by
`clean_abstract`).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

FIRST_DAYS = 60
FIRST_ROWS = 100
LATER_ROWS = 1000
OVERLAP_DAYS = 2
API = "https://api.crossref.org/journals"

_FEED_RE = re.compile(r"^https?://api\.crossref\.org/journals/(\d{4}-?\d{3}[\dXx])/works/?$", re.IGNORECASE)
_ISSN_RE = re.compile(r"^\s*(\d{4})-?(\d{3}[\dXx])\s*$")
_JATS_TITLE_RE = re.compile(r"<jats:title>.*?</jats:title>", re.IGNORECASE | re.DOTALL)


def issn_of(url: str | None) -> str | None:
    """The ISSN of a Crossref feed address (NNNN-NNNX), else None."""
    m = _FEED_RE.match((url or "").strip())
    return normal_issn(m.group(1)) if m else None


def is_feed(url: str | None) -> bool:
    return issn_of(url) is not None


def normal_issn(text: str | None) -> str | None:
    """`15452069` or `1545-2069` as `1545-2069` when the check digit is right, else None."""
    m = _ISSN_RE.match(text or "")
    if not m:
        return None
    issn = f"{m.group(1)}-{m.group(2).upper()}"
    return issn if checksum_ok(issn) else None


def checksum_ok(issn: str) -> bool:
    digits = issn.replace("-", "")
    total = sum(int(d) * w for d, w in zip(digits[:7], range(8, 1, -1), strict=False))
    check = (11 - total % 11) % 11
    return digits[7] == ("X" if check == 10 else str(check))


def feed_url(issn: str) -> str:
    return f"{API}/{issn}/works"


def label(url: str) -> str | None:
    """"Crossref, ISSN 1545-2069" for a Crossref feed, else None."""
    issn = issn_of(url)
    return f"Crossref, ISSN {issn}" if issn else None


def window(rec: dict | None, today: date) -> tuple[date, int]:
    """(registered since, at most n) for this fetch. `rec` is the feed's record
    in feed_checks.json; its `runs` are the days of good fetches."""
    runs = sorted((rec or {}).get("runs") or {})
    if runs:
        try:
            last = datetime.fromisoformat(runs[-1]).date()
            return last - timedelta(days=OVERLAP_DAYS), LATER_ROWS
        except ValueError:
            pass
    return today - timedelta(days=FIRST_DAYS), FIRST_ROWS


def query(since: date, rows: int) -> dict:
    return {
        "filter": f"type:journal-article,from-created-date:{since.isoformat()}",
        "sort": "created",
        "order": "desc",
        "rows": rows,
        "select": "DOI,title,abstract,container-title,created",
    }


def entries(message: dict) -> list[dict]:
    """Crossref works -> feed-entry dicts for `fetch.entry_paper`."""
    out = []
    for w in message.get("items") or []:
        title = " ".join((w.get("title") or [""])[0].split())
        doi = w.get("DOI")
        if not title or not doi:
            continue
        out.append(
            {
                "title": title,
                "prism_doi": doi,
                "link": f"https://doi.org/{doi}",
                "summary": _JATS_TITLE_RE.sub(" ", w.get("abstract") or ""),
                "prism_publicationname": (w.get("container-title") or [None])[0],
                "created": ((w.get("created") or {}).get("date-time") or "")[:19] or None,
            }
        )
    return out


def journal_title(message: dict) -> str | None:
    """The journal's name from a works answer (its first work's container-title)."""
    for w in message.get("items") or []:
        if name := (w.get("container-title") or [None])[0]:
            return name
    return None


def fetch(get_json, url: str, since: date, rows: int, headers: dict | None, timeout: int) -> tuple[str | None, list[dict], int]:
    """(journal name, entries, total-results) for one Crossref feed. Raises
    on a network or HTTP error, as `get_json` does."""
    data = get_json(url, params=query(since, rows), headers=headers, timeout=timeout)
    message = data.get("message") or {}
    title = journal_title(message)
    if not title:  # no works in the window: ask for the journal itself
        try:
            title = (get_json(url.rsplit("/works", 1)[0], params=None, headers=headers, timeout=timeout).get("message") or {}).get("title")
        except Exception:  # noqa: BLE001 - the name is a nicety
            title = None
    return title, entries(message), int(message.get("total-results") or 0)
