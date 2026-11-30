"""
Relevant / Not relevant marks on papers, from the Digests list, the
Feeds list and the map's side panel, kept in `<app_state>/votes.json`.

A paper from the feeds that was later added to Zotero counts as a 👍 by
itself ("from Zotero"). Those are worked out on each read from the pool
files, the digests and the Zotero index, never stored; undoing one stores its
key under `ignored`, and a button vote on the paper wins over it.

Votes don't change the ranking yet (step 2). A paper is keyed by its DOI, or
"t:" and its title folded to letters and digits (as the digests match papers).

    {"schema": 1,
     "votes": {"10.1/x": {"vote": 1, "title": "...", "doi": "10.1/x", "journal": "...",
                          "link": "...", "day": "2026-11-20", "at": "2026-11-21T09:12:00"}},
     "ignored": ["10.1/y"]}
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from ..parsers.digest import norm_doi, norm_title
from .vault_write import replace_retry

log = logging.getLogger(__name__)
SCHEMA = 1


def paper_key(doi: str | None, title: str | None) -> str:
    d = norm_doi(doi)
    return d if d else "t:" + norm_title(title or "")


class VotePaper(BaseModel):
    """The paper as the list showed it."""

    title: str
    doi: str | None = None
    journal: str = ""
    link: str = ""
    day: str | None = None  # the digest or feeds day it was on


class VoteIn(VotePaper):
    vote: Literal[-1, 0, 1]  # 0 takes the vote back


class Vote(VotePaper):
    key: str
    vote: Literal[-1, 1]
    source: Literal["button", "zotero"]
    at: str | None  # when: the click, or the day it was added to Zotero


class VotesResponse(BaseModel):
    votes: list[Vote]  # newest first
    up: int
    down: int
    from_zotero: int


class Seen(BaseModel):
    """A paper the feeds brought, on the first day they brought it."""

    title: str
    doi: str | None = None
    journal: str = ""
    link: str = ""
    day: str


class VoteService:
    def __init__(self, path: Path, seen: Callable[[], Iterable[Seen]], zotero_added: Callable[[], dict[str, str]]):
        """`seen`: every paper of the stored days. `zotero_added`: paper key -> the
        date it was added to Zotero, for the papers in the library."""
        self.path = path
        self._seen = seen
        self._zotero_added = zotero_added
        self._lock = threading.Lock()

    # ---- file ----------------------------------------------------------------
    def _load(self) -> dict:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("votes"), dict):
                data.setdefault("ignored", [])
                return data
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log.warning("unreadable votes file %s: %s", self.path, e)
        return {"schema": SCHEMA, "votes": {}, "ignored": []}

    def _save(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        replace_retry(tmp, self.path)

    # ---- reads -----------------------------------------------------------------
    def _from_zotero(self, data: dict) -> list[Vote]:
        """Papers from the feeds added to Zotero on or after the day they came."""
        try:
            added = self._zotero_added()
        except Exception as e:  # noqa: BLE001 - no Zotero: no Zotero likes
            log.warning("votes: Zotero index unavailable: %s", e)
            return []
        if not added:
            return []
        skip = set(data["votes"]) | set(data["ignored"])
        out: dict[str, Vote] = {}
        for s in self._seen():
            key = paper_key(s.doi, s.title)
            when = added.get(key) or added.get(paper_key(None, s.title))  # a library item without its DOI
            if key in skip or not when or when[:10] < s.day:
                continue
            if key in out and (out[key].day or "") <= s.day:
                continue  # keep the first day it came
            out[key] = Vote(key=key, vote=1, source="zotero", at=when, title=s.title, doi=norm_doi(s.doi), journal=s.journal, link=s.link, day=s.day)
        return list(out.values())

    def get(self) -> VotesResponse:
        with self._lock:
            data = self._load()
        votes = [Vote(key=k, source="button", **v) for k, v in data["votes"].items()]
        votes += self._from_zotero(data)
        votes.sort(key=lambda v: v.at or "", reverse=True)
        return VotesResponse(
            votes=votes,
            up=sum(1 for v in votes if v.vote == 1),
            down=sum(1 for v in votes if v.vote == -1),
            from_zotero=sum(1 for v in votes if v.source == "zotero"),
        )

    # ---- writes ----------------------------------------------------------------
    def set(self, body: VoteIn, now: datetime | None = None) -> VotesResponse:
        key = paper_key(body.doi, body.title)
        with self._lock:
            data = self._load()
            if body.vote == 0:
                data["votes"].pop(key, None)
                # taking back a Zotero like: remembered, so it does not come back
                if key not in data["ignored"] and any(v.key == key for v in self._from_zotero(data)):
                    data["ignored"].append(key)
            else:
                data["votes"][key] = {
                    "vote": body.vote,
                    "title": body.title,
                    "doi": norm_doi(body.doi),
                    "journal": body.journal,
                    "link": body.link,
                    "day": body.day,
                    "at": (now or datetime.now()).isoformat(timespec="seconds"),
                }
            self._save(data)
        return self.get()
