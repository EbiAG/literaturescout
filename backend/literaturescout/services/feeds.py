"""
Feeds: the feed list joined with the latest scout run report and the app's
own metadata (display names). Edits go through `vault_write`, with a backup
and a history line for every change.
"""

from __future__ import annotations

import difflib
import json
import logging
import re
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel

from literaturescout_pipeline.scout import crossref_feed

from ..config import Config
from ..parsers.feed_list import IMPLICIT_SECTION, URL_RE, FeedListDoc
from .runs import RunsService, run_note
from .vault_write import replace_retry, vault_write

log = logging.getLogger(__name__)


def _mark(fr, pending: dict | None, started: str | None) -> tuple[str, int, str] | None:
    """(when, entries, "run" | "check") of the newest sign that a feed may be missing papers:
    a check since the latest run, else the latest run's report row."""
    if pending and pending.get("at"):
        return str(pending["at"]), int(pending.get("entries") or 0), "check"
    if fr is not None and fr.missing_at:
        return fr.missing_at, fr.missing_entries, "run" if fr.missing_at == started else "check"
    return None


# ---- models ------------------------------------------------------------------
class FeedRow(BaseModel):
    url: str
    name: str
    name_source: str  # "user" | "feed" | "url"
    section: str
    paused: bool
    # from the latest run report (None when the feed was not in it)
    in_report: bool = False
    ok: bool | None = None  # 200 and no error; None when not in the report
    status: int | None = None
    error: str | None = None
    entries: int | None = None
    new: int | None = None
    seconds: float | None = None
    last_ok: str | None = None  # `started` of the newest report in which the feed was OK
    # none of its papers had been collected before, at a check or at the latest run: some may have dropped off
    missing_at: str | None = None
    missing_entries: int | None = None
    missing_where: str | None = None  # "run" (the latest Fetch feeds) | "check" (an hourly check before it)
    hourly: str | None = None  # "new" | "busy": the hourly checks read it (Check busy feeds every hour on)


class FeedSection(BaseModel):
    name: str
    feeds: list[FeedRow]
    failing: int
    paused: int


class ReportSummary(BaseModel):
    started: str
    finished: str | None
    new_papers: int | None
    ok: int
    failed: int
    digest: str | None
    keep: int | None
    maybe: int | None
    note: str | None = None  # Home's one line when the run deserves a look
    stages: dict[str, float] | None = None
    resources: dict | None = None


class FeedsOverview(BaseModel):
    sections: list[FeedSection]
    section_names: list[str]
    totals: dict[str, int]
    report: ReportSummary | None
    writable: bool
    path: str | None


class HistoryEntry(BaseModel):
    at: str
    action: str
    url: str | None = None
    section: str | None = None
    name: str | None = None
    backup: str | None = None  # the list before this change
    detail: str | None = None
    version: str | None = None  # the backup holding the list after this change; None for the newest (the current list)


class BackupInfo(BaseModel):
    name: str
    at: str
    size: int


class FeedsHistory(BaseModel):
    entries: list[HistoryEntry]  # newest first
    backups: list[BackupInfo]  # newest first


class TestFetchResult(BaseModel):
    url: str
    ok: bool
    status: int
    title: str | None = None
    entries: int = 0
    newest: str | None = None
    sample_titles: list[str] = []
    error: str | None = None
    seconds: float


# ---- service -----------------------------------------------------------------
class FeedService:
    def __init__(self, config: Config, runs: RunsService | None = None):
        self.config = config
        self.runs = runs or RunsService(config.state_dir)
        self.app_state = config.app_state_dir
        self.meta_path = self.app_state / "feeds_meta.json"
        self.history_path = self.app_state / "feeds_history.json"
        self.backups_dir = self.app_state / "backups"

    # ---- files -----------------------------------------------------------
    @property
    def path(self) -> Path | None:
        return self.config.feed_list_path

    def _read(self) -> tuple[bytes, FeedListDoc]:
        if self.path is None:
            raise FileNotFoundError("feed list not found")
        if not self.path.is_file():
            return b"", FeedListDoc.parse("")  # a new install: an empty list, created by the first Add feed
        raw = self.path.read_bytes()
        return raw, FeedListDoc.parse(raw.decode("utf-8-sig"))

    def _load_json(self, path: Path, default: Any) -> Any:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    def _save_json(self, path: Path, data: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        replace_retry(tmp, path)

    # ---- read model -------------------------------------------------------
    def feed_titles(self) -> set[str]:
        """Every feed's RSS title as last seen. A paper whose `journal` is one of
        these carries its feed's title, not the journal it was published in."""
        meta = self._load_json(self.meta_path, {})
        return {m["last_title"] for m in meta.values() if isinstance(m, dict) and m.get("last_title")}

    def display_names_by_title(self) -> dict[str, str]:
        """Feed title as it appears in digests (`Journal` field) -> the user's
        display name, for feeds that were renamed. Used by the Digests view.
        A title that several feeds share (Springer's "Latest Results") names no
        feed in particular and is left out; such papers get their name by URL
        from the day's pool instead."""
        meta = self._load_json(self.meta_path, {})
        users: dict[str, int] = {}
        for m in meta.values():
            if isinstance(m, dict) and m.get("last_title"):
                users[m["last_title"]] = users.get(m["last_title"], 0) + 1
        out: dict[str, str] = {}
        for m in meta.values():
            if isinstance(m, dict) and m.get("name") and m.get("last_title") and users[m["last_title"]] == 1:
                out[m["last_title"]] = m["name"]
        return out

    def overview(self) -> FeedsOverview:
        writable = bool(self.path)  # a feed list to edit (the [feeds] allow_write lock went on 2026-11-29)
        if self.path is None:
            return FeedsOverview(
                sections=[], section_names=[], totals={"feeds": 0}, report=None, writable=writable, path=None
            )
        _, doc = self._read()
        meta = self._load_json(self.meta_path, {})
        report = self.runs.latest()
        by_url = {f.url: f for f in report.feeds} if report else {}
        last_ok = self.runs.last_ok_by_url() if report else {}

        # remember the last title seen for every feed, so names survive outages
        changed = False
        history = list(reversed(self.runs.reports())) if report else []
        if report and (not history or history[-1].started != report.started):
            history.append(report)
        for rep in history:  # oldest first, so the newest title wins
            for f in rep.feeds:
                if f.title:
                    m = meta.setdefault(f.url, {})
                    if m.get("last_title") != f.title:
                        m["last_title"] = f.title
                        changed = True
        if changed:
            try:
                self._save_json(self.meta_path, meta)
            except OSError as e:
                log.warning("could not save feeds_meta.json: %s", e)

        hourly, pending = self._hourly([u for _, u, _, p in doc.feeds() if not p])
        rows: list[FeedRow] = []
        for _, url, section, paused in doc.feeds():
            m = meta.get(url, {})
            if m.get("name"):
                name, source = m["name"], "user"
            elif m.get("last_title"):
                name, source = m["last_title"], "feed"
            else:
                name, source = name_from_url(url), "url"
            fr = by_url.get(url)
            mark = _mark(fr, pending.get(url), report.started if report else None) if not paused else None
            rows.append(
                FeedRow(
                    url=url,
                    name=name,
                    name_source=source,
                    section=section,
                    paused=paused,
                    in_report=fr is not None,
                    ok=fr.ok if fr else None,
                    status=fr.status if fr else None,
                    error=fr.error if fr else None,
                    entries=fr.entries if fr else None,
                    new=fr.new if fr else None,
                    seconds=fr.seconds if fr else None,
                    last_ok=last_ok.get(url),
                    missing_at=mark[0] if mark else None,
                    missing_entries=mark[1] if mark else None,
                    missing_where=mark[2] if mark else None,
                    hourly=hourly.get(url),
                )
            )

        sections: dict[str, list[FeedRow]] = {}
        for name, _ in doc.sections():
            sections.setdefault(name, [])
        for r in rows:
            sections.setdefault(r.section, []).append(r)

        def failing(r: FeedRow) -> bool:
            return not r.paused and r.in_report and not r.ok

        out_sections = [
            FeedSection(name=n, feeds=fs, failing=sum(failing(r) for r in fs), paused=sum(r.paused for r in fs))
            for n, fs in sections.items()
        ]
        totals = {
            "feeds": len(rows),
            "active": sum(not r.paused for r in rows),
            "paused": sum(r.paused for r in rows),
            "ok": sum(1 for r in rows if not r.paused and r.in_report and r.ok),
            "failing": sum(failing(r) for r in rows),
            "no_report": sum(1 for r in rows if not r.paused and not r.in_report),
            "missing": sum(1 for r in rows if r.missing_at),
        }
        summary = None
        if report:
            summary = ReportSummary(
                started=report.started,
                finished=report.finished,
                new_papers=report.totals.get("new_papers"),
                ok=report.totals.get("ok", sum(f.ok for f in report.feeds)),
                failed=report.totals.get("failed", sum(not f.ok for f in report.feeds)),
                digest=report.digest,
                keep=report.keep,
                maybe=report.maybe,
                note=run_note(report, history),
                stages=report.stages,
                resources=report.resources,
            )
        return FeedsOverview(
            sections=out_sections,
            section_names=[n for n, _ in doc.sections()],
            totals=totals,
            report=summary,
            writable=writable,
            path=str(self.path),
        )

    # ---- writes -----------------------------------------------------------
    def _hourly(self, urls: list[str]) -> tuple[dict[str, str], dict[str, dict]]:
        """({url: "new" | "busy"} of the feeds the hourly checks read, {} with the checks off;
        {url: {"at", "entries"}} of the marks the checks made since the latest run)."""
        from literaturescout_pipeline.scout import checks

        from .pipeline_jobs import checks_file

        try:
            state = checks.load_state(checks_file(self.config))
            kinds = checks.hourly_kinds(checks_file(self.config), urls) if self.config.jobs.check_hourly else {}
        except Exception as e:  # noqa: BLE001 - the page shows without the label
            log.warning("feed checks record unreadable: %s", e)
            return {}, {}
        pending = {u: r["missing"] for u, r in state.items() if isinstance(r, dict) and isinstance(r.get("missing"), dict)}
        return kinds, pending

    def _apply(self, action: str, fn: Callable[[FeedListDoc], None], **entry: Any) -> None:
        raw, doc = self._read()
        fn(doc)
        new = doc.render().encode("utf-8")
        if raw.startswith(b"\xef\xbb\xbf"):
            new = b"\xef\xbb\xbf" + new
        if new == raw:
            return
        backup = self._backup(raw)
        vault_write(self.config, self.path, new)  # type: ignore[arg-type]
        self._history_append(action, backup=backup, **entry)
        self._prune_backups()

    def pause(self, url: str) -> None:
        self._apply("pause", lambda d: d.pause(url), url=url)

    def resume(self, url: str) -> None:
        self._apply("resume", lambda d: d.resume(url), url=url)

    def remove(self, url: str) -> None:
        _, doc = self._read()
        section = doc.section_of(doc.find(url))
        self._apply("remove", lambda d: d.remove(url), url=url, section=section)

    def add(self, url: str, section: str, name: str | None = None) -> None:
        url = url.strip()
        section = (section or IMPLICIT_SECTION).strip() or IMPLICIT_SECTION
        if not URL_RE.match(url):
            raise ValueError("A feed URL must start with http:// or https://")
        self._apply("add", lambda d: d.add(url, section), url=url, section=section, name=name)
        if name:
            self.rename(url, name, record=False)

    def move(self, url: str, section: str) -> None:
        section = section.strip() or IMPLICIT_SECTION
        self._apply("move", lambda d: d.move(url, section), url=url, section=section)

    def rename_section(self, old: str, new: str) -> None:
        new = new.strip()
        if not new or re.search(r"-{3,}", new):
            raise ValueError("Section names cannot be empty or contain ---")
        self._apply("rename_section", lambda d: d.rename_section(old, new), section=new, detail=old)

    def rename(self, url: str, name: str, record: bool = True) -> None:
        """Display name, stored in the app's feeds_meta.json (not in the vault)."""
        meta = self._load_json(self.meta_path, {})
        m = meta.setdefault(url, {})
        name = name.strip()
        if name:
            m["name"] = name
            m["renamed"] = _now()
        else:
            m.pop("name", None)
        self._save_json(self.meta_path, meta)
        if record:
            self._history_append("rename", url=url, name=name or None)

    # ---- backups and history ---------------------------------------------
    def _backup(self, raw: bytes) -> str:
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"rss_feeds_list_{stamp}.txt"
        path = self.backups_dir / name
        n = 1
        while path.exists():
            n += 1
            name = f"rss_feeds_list_{stamp}_{n}.txt"
            path = self.backups_dir / name
        path.write_bytes(raw)
        return name

    def _prune_backups(self) -> None:
        keep = max(1, self.config.feeds.backups_keep)
        files = sorted(self.backups_dir.glob("rss_feeds_list_*.txt"))
        for p in files[:-keep]:
            try:
                p.unlink()
            except OSError:
                pass

    def _history_append(self, action: str, **entry: Any) -> None:
        hist = self._load_json(self.history_path, [])
        hist.append({"at": _now(), "action": action, **{k: v for k, v in entry.items() if v is not None}})
        self._save_json(self.history_path, hist[-500:])

    def history(self) -> FeedsHistory:
        """Every change, newest first. An entry stands for the list after its change (F37): its
        `version` is the backup taken before the next change to the file, so Restore goes to
        that version; the newest change is the current list and has none."""
        entries = [HistoryEntry.model_validate(e) for e in self._load_json(self.history_path, [])]
        later: str | None = None
        for e in reversed(entries):
            if e.backup is None:
                continue  # a rename lives in feeds_meta.json, not in the list file
            if later and (self.backups_dir / later).is_file():
                e.version = later
            later = e.backup
        backups = []
        if self.backups_dir.is_dir():
            for p in sorted(self.backups_dir.glob("rss_feeds_list_*.txt"), reverse=True):
                m = re.search(r"(\d{8})-(\d{6})", p.name)
                at = (
                    datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").isoformat(timespec="seconds")
                    if m
                    else ""
                )
                backups.append(BackupInfo(name=p.name, at=at, size=p.stat().st_size))
        return FeedsHistory(entries=list(reversed(entries)), backups=backups)

    def backup_path(self, name: str) -> Path:
        if not re.fullmatch(r"rss_feeds_list_[\d\-_]+\.txt", name):
            raise FileNotFoundError(name)
        p = self.backups_dir / name
        if not p.is_file():
            raise FileNotFoundError(name)
        return p

    def diff(self, name: str) -> str:
        """Unified diff from the backup to the current file."""
        old = self.backup_path(name).read_text(encoding="utf-8-sig").splitlines()
        raw, _ = self._read()
        new = raw.decode("utf-8-sig").splitlines()
        return "\n".join(difflib.unified_diff(old, new, fromfile=name, tofile="rss_feeds_list.txt", lineterm=""))

    def restore(self, name: str) -> None:
        data = self.backup_path(name).read_bytes()
        raw, _ = self._read()
        if data == raw:
            return
        backup = self._backup(raw)
        vault_write(self.config, self.path, data)  # type: ignore[arg-type]
        self._history_append("restore", backup=backup, detail=name)

    # ---- discovery ---------------------------------------------------------
    def discover(self, url: str, timeout: int = 20):
        """Any URL -> the feeds it could mean (services/feed_discovery.py),
        each test-fetched the way the scout fetches."""
        import cloudscraper

        from .feed_discovery import Fetched, crossref_issn_lookup, discover

        scraper = cloudscraper.create_scraper(browser={"browser": "chrome", "platform": "windows", "desktop": True})

        def get(u: str) -> Fetched:
            resp = scraper.get(u, timeout=timeout)
            return Fetched(status=resp.status_code, content=resp.content or b"", content_type=resp.headers.get("content-type", ""), final_url=str(resp.url or u))

        def get_json(u: str) -> dict:
            resp = scraper.get(u, timeout=timeout, headers={"Accept": "application/json"})
            resp.raise_for_status()
            return resp.json()

        return discover(url, get, lambda u: self.test_fetch(u, timeout), lookup_issns=crossref_issn_lookup(get_json))

    # ---- test fetch -------------------------------------------------------
    def test_fetch(self, url: str, timeout: int = 20) -> TestFetchResult:
        """Fetch one feed the way the scout does (cloudscraper + feedparser)."""
        url = url.strip()
        t0 = time.time()
        if not URL_RE.match(url):
            return TestFetchResult(url=url, ok=False, status=0, error="Not an http(s) URL", seconds=0.0)
        if crossref_feed.is_feed(url):
            return self._test_crossref(url, timeout, t0)
        try:
            import cloudscraper
            import feedparser

            scraper = cloudscraper.create_scraper(
                browser={"browser": "chrome", "platform": "windows", "desktop": True}
            )
            resp = scraper.get(url, timeout=timeout)
            seconds = round(time.time() - t0, 2)
            if resp.status_code != 200:
                return TestFetchResult(
                    url=url, ok=False, status=resp.status_code, error=f"HTTP {resp.status_code}", seconds=seconds
                )
            feed = feedparser.parse(resp.content)
            entries = list(feed.entries)
            newest = None
            for e in entries:
                for key in ("published_parsed", "updated_parsed"):
                    tp = e.get(key)
                    if tp:
                        iso = time.strftime("%Y-%m-%dT%H:%M:%S", tp)
                        newest = iso if newest is None or iso > newest else newest
                        break
            title = feed.feed.get("title") or None
            if not entries and not title:
                return TestFetchResult(
                    url=url, ok=False, status=200, error="Reached the URL but it is not a feed", seconds=seconds
                )
            return TestFetchResult(
                url=url,
                ok=bool(entries),
                status=200,
                title=title,
                entries=len(entries),
                newest=newest,
                sample_titles=[_strip_tags(e.get("title", "")) for e in entries[:3]],
                error=None if entries else "The feed has 0 entries",
                seconds=seconds,
            )
        except Exception as e:  # noqa: BLE001 - any network or parse error is a result, not a crash
            return TestFetchResult(url=url, ok=False, status=0, error=str(e)[:300], seconds=round(time.time() - t0, 2))

    def _test_crossref(self, url: str, timeout: int, t0: float) -> TestFetchResult:
        """A Crossref feed's first fetch: the journal's name and its papers of the
        last 60 days. `entries` is how many; a quiet journal is still a good feed."""
        from datetime import date

        import requests

        email = self.config.scout.contact_email
        headers = {"User-Agent": f"LiteratureScout (mailto:{email})" if email else "LiteratureScout"}

        def get_json(u: str, params: dict | None = None, headers: dict | None = None, timeout: int = 20) -> dict:
            r = requests.get(u, params=params, headers=headers, timeout=timeout)
            r.raise_for_status()
            return r.json()

        since, _ = crossref_feed.window(None, date.today())
        try:
            title, items, total = crossref_feed.fetch(get_json, url, since, 3, headers, timeout)
        except Exception as e:  # noqa: BLE001 - an answer is a result, not a crash
            status = getattr(getattr(e, "response", None), "status_code", None) or 0
            error = "Crossref has no journal with this ISSN." if status == 404 else (f"HTTP {status}" if status else str(e)[:300])
            return TestFetchResult(url=url, ok=False, status=status, error=error, seconds=round(time.time() - t0, 2))
        if not title:
            return TestFetchResult(url=url, ok=False, status=200, error="Crossref has no journal with this ISSN.", seconds=round(time.time() - t0, 2))
        return TestFetchResult(
            url=url,
            ok=True,
            status=200,
            title=title,
            entries=total,
            newest=items[0]["created"] if items else None,
            sample_titles=[e["title"] for e in items[:3]],
            seconds=round(time.time() - t0, 2),
        )


# ---- helpers -----------------------------------------------------------------
def name_from_url(url: str) -> str:
    """Readable fallback: host without www, plus the most telling path part."""
    parts = urlsplit(url)
    if label := crossref_feed.label(url):
        return label
    host = parts.netloc.lower().removeprefix("www.")
    path = parts.path.rstrip("/")
    tail = path.rsplit("/", 1)[-1] if path else ""
    if tail.lower() in ("rss", "feed", "atom", "current", "recent.xml", "current.xml", "index.rss2", "most-recent"):
        tail = path.rstrip("/").rsplit("/", 2)[-2] if path.count("/") >= 2 else ""
    return f"{host} · {tail}" if tail else host


def _strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s or "").strip()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
