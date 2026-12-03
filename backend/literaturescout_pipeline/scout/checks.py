"""
Hourly checks of new and busy feeds, between runs of Fetch feeds.

A feed lists only its newest entries (Nature Communications: 8). When the
journal adds more than that between two reads, the oldest drop off before
the app sees them. Between daily runs the app reads the feeds most at risk
every hour and sets their new papers aside (`feeds_held.json`, not
enriched); the next Fetch feeds collects them with the rest and enriches them
all together. The checks change nothing else: no pool, no tracker, no digest.

Which feeds: a *new* feed (first read in the last 7 days) and a *busy* one
(on at least 4 of its last 7 runs, half or more as many new papers as it
lists). The record per feed is `feed_checks.json` (state folder):

    {url: {"first_seen": "2026-11-30", "checked": iso, "etag": ..., "modified": ...,
           "runs": {"2026-11-30": {"new": 28, "entries": 30}},
           "missing": {"at": iso, "entries": 8}}}       # since the last run
    "_last": {"at": iso, "set_aside": 12}                 # the latest check

A feed *may be missing papers* when a read finds at least `MISSING_MIN`
entries and none of them known (collected or set aside) although the feed
was read before. A new issue looks the same; Help says how to tell.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

Log = Callable[[str], None]

NEW_DAYS = 7  # a feed is checked every hour for its first week
BUSY_RUNS = 7  # the runs the busy rule looks at
BUSY_NEEDED = 4  # of those, the runs with half or more of the feed new
MISSING_MIN = 8  # fewer entries than this: an issue feed's new issue, not a loss
KEEP_RUNS = 14
LAST = "_last"


# ------------------------------------------------------------------ state --
def load_state(path: Path | None) -> dict:
    if path is None:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(path: Path | None, state: dict) -> None:
    if path is None:
        return
    from .fetch import write_json

    write_json(Path(path), state)


def load_held(path: Path | None) -> list[dict]:
    if path is None:
        return []
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [p for p in data if isinstance(p, dict)] if isinstance(data, list) else []


def clear_held(path: Path | None) -> None:
    if path is not None:
        Path(path).unlink(missing_ok=True)


def read_before(state: dict, url: str) -> bool:
    rec = state.get(url)
    return isinstance(rec, dict) and bool(rec.get("first_seen"))


def note_read(state: dict, url: str, today: str, headers=None) -> dict:
    """The feed's record, created on its first read; the server's validators kept for a conditional read."""
    rec = state.setdefault(url, {})
    rec.setdefault("first_seen", today)
    for name, key in (("ETag", "etag"), ("Last-Modified", "modified")):
        value = (headers or {}).get(name) if hasattr(headers, "get") else None
        if value:
            rec[key] = value
        else:
            rec.pop(key, None)
    return rec


def note_missing(rec: dict, at: str, entries: int) -> None:
    rec["missing"] = {"at": at, "entries": entries}


def note_run(state: dict, url: str, day: str, new: int, entries: int) -> None:
    """A Fetch feeds run: the day's new papers (with the ones set aside) for the busy rule."""
    rec = state.setdefault(url, {})
    rec.setdefault("first_seen", day)
    runs = rec.setdefault("runs", {})
    old = runs.get(day) or {}
    runs[day] = {"new": int(old.get("new", 0)) + new, "entries": max(int(old.get("entries", 0)), entries)}
    for d in sorted(runs)[:-KEEP_RUNS]:
        del runs[d]


def kind(state: dict, url: str, today: str) -> str | None:
    """"new", "busy" or None: whether the hourly checks read this feed.
    Never a Crossref feed: each fetch asks for everything since the last one."""
    from .crossref_feed import is_feed

    if is_feed(url):
        return None
    rec = state.get(url)
    if not isinstance(rec, dict) or not rec.get("first_seen"):
        return "new"
    try:
        age = (datetime.fromisoformat(today) - datetime.fromisoformat(rec["first_seen"])).days
    except ValueError:
        age = NEW_DAYS
    if age < NEW_DAYS:
        return "new"
    runs = rec.get("runs") or {}
    recent = [runs[d] for d in sorted(runs)[-BUSY_RUNS:]]
    busy = sum(1 for r in recent if r.get("entries") and 2 * r.get("new", 0) >= r["entries"])
    return "busy" if busy >= BUSY_NEEDED else None


def seed_from_reports(reports: list[dict]) -> dict:
    """A first record from the run reports of before the checks, so an
    existing install knows its busy feeds at once. A feed's first report
    counts as its first read, not as a run (every paper is new then)."""
    state: dict = {}
    for rep in sorted(reports, key=lambda r: str(r.get("started") or "")):
        day = str(rep.get("started") or "")[:10]
        if not day:
            continue
        for row in rep.get("feeds") or []:
            url, entries = row.get("url"), row.get("entries") or 0
            if not url or not entries or row.get("status") != 200:
                continue
            if url not in state:
                state[url] = {"first_seen": day}
                continue
            note_run(state, url, day, int(row.get("new") or 0), int(entries))
    return state


def ensure_state(state_file: Path | None, report_dir: Path | None) -> None:
    """No record yet: start one from the run reports (an install from before the checks)."""
    if state_file is None or Path(state_file).exists() or report_dir is None:
        return
    reports = []
    for f in sorted(Path(report_dir).glob("*.json")) if Path(report_dir).is_dir() else []:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            reports.append(data)
    state = seed_from_reports(reports)
    if state:
        save_state(state_file, state)


# ----------------------------------------------------------------- the check --
def check_feeds(settings, held_file: Path, state_file: Path, get=None, log: Log = lambda s: None, now: datetime | None = None) -> dict:
    """One hourly check: read the new and busy feeds (a conditional request:
    an unchanged feed answers 304 and costs nothing), set their new papers
    aside. A feed that fails is skipped quietly; Fetch feeds reports it.
    Returns {"checked": n, "set_aside": new this check, "held": all set aside}."""
    import feedparser

    from .fetch import default_get, entry_paper, load_tracker, paper_keys, read_feed_urls

    get = get or default_get()
    now = now or datetime.now()
    today = now.strftime("%Y-%m-%d")
    at = now.isoformat(timespec="seconds")
    state = load_state(state_file)
    held = load_held(held_file)
    _, seen_dois, seen_titles = load_tracker(settings.tracker)
    for p in held:
        dkey, tnorm = paper_keys(p)
        if dkey:
            seen_dois.add(dkey)
        if tnorm:
            seen_titles.add(tnorm)

    urls = [u for u in read_feed_urls(settings.feed_list) if kind(state, u, today)]
    added = 0
    for url in urls:
        rec = state.get(url) or {}
        headers = {}
        if rec.get("etag"):
            headers["If-None-Match"] = rec["etag"]
        if rec.get("modified"):
            headers["If-Modified-Since"] = rec["modified"]
        try:
            resp = get(url, timeout=settings.timeout, headers=headers or None)
            status = int(getattr(resp, "status_code", 0) or 0)
            if status == 304:
                state.setdefault(url, {})["checked"] = at
                continue
            if status != 200:
                log(f"  {url}: HTTP {status}, left for Fetch feeds")
                continue
            feed = feedparser.parse(resp.content)
        except Exception as e:  # noqa: BLE001 - one feed must not stop the check
            log(f"  {url}: {str(e).splitlines()[0][:120] if str(e) else type(e).__name__}, left for Fetch feeds")
            continue
        before = read_before(state, url)
        journal = feed.feed.get("title") or "Unknown Journal"
        entries = known = 0
        new: list[dict] = []
        for entry in feed.entries:
            p = entry_paper(entry, url, journal)
            if p is None:
                continue
            entries += 1
            if (p["_dkey"] and p["_dkey"] in seen_dois) or (p["_tnorm"] and p["_tnorm"] in seen_titles):
                known += 1
                continue
            if p["_dkey"]:
                seen_dois.add(p["_dkey"])
            if p["_tnorm"]:
                seen_titles.add(p["_tnorm"])
            new.append(p)
        rec = note_read(state, url, today, getattr(resp, "headers", None))
        rec["checked"] = at
        if before and entries >= MISSING_MIN and not known:
            note_missing(rec, at, entries)
        held.extend(new)
        added += len(new)
    if added:
        from .fetch import write_json

        write_json(Path(held_file), held)
    state[LAST] = {"at": at, "set_aside": len(held)}
    save_state(state_file, state)
    log(f"Checked {len(urls)} feed(s): {added} new paper(s) set aside, {len(held)} waiting for Fetch feeds.")
    return {"checked": len(urls), "set_aside": added, "held": len(held)}


def hourly_kinds(state_file: Path, urls: list[str], today: str | None = None) -> dict[str, str]:
    """{url: "new" | "busy"} for the feeds the hourly checks read."""
    state = load_state(state_file)
    today = today or datetime.now().strftime("%Y-%m-%d")
    return {u: k for u in urls if (k := kind(state, u, today))}


def last_check(state_file: Path) -> dict | None:
    """{"at": iso, "set_aside": n} of the latest check, or None."""
    last = load_state(state_file).get(LAST)
    return last if isinstance(last, dict) and last.get("at") else None
