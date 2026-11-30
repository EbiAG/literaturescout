"""
Zotero read model (contracts/zotero.md).

Credentials come from the environment variables named in config; when they
are missing the service reports `available = False` and every lookup is
empty. The index (top-level items minus excluded collections) is cached in
`<app_state>/zotero_index.json` and refreshed incrementally with
`since=<library version>`. Nothing is ever written to Zotero.

The pyzotero client is created by `client_factory` so tests can inject a
fake with the same four methods.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any, Protocol

from pydantic import BaseModel

from literaturescout_pipeline.zotero import local as zlocal
from literaturescout_pipeline.zotero_items import excluded_by

from ..config import Config
from ..parsers.digest import norm_doi
from .vault_write import replace_retry

log = logging.getLogger(__name__)
SCHEMA = 4  # 3: items carry their citekey, date added and second author; 4: a paper is left out only when all its collections are excluded, and the left-out keys are kept. An older index is read, then refreshed in full


class ZoteroClient(Protocol):
    def top(self, **kw: Any) -> Any: ...
    def everything(self, query: Any) -> Any: ...
    def collections(self, **kw: Any) -> Any: ...
    def deleted(self, **kw: Any) -> Any: ...
    def last_modified_version(self, **kw: Any) -> int: ...


def pyzotero_factory(user_id: str, api_key: str) -> ZoteroClient:
    """The app's own client: a 429 waits 10 s, then 30 s, and tries again (polite.py)."""
    from pyzotero import zotero

    from literaturescout_pipeline.zotero.polite import APP_WAITS, PoliteZotero

    return PoliteZotero(zotero.Zotero(user_id, "user", api_key), waits=APP_WAITS, log=log.warning)


# ---- models ------------------------------------------------------------------
class ZoteroItem(BaseModel):
    key: str
    title: str
    doi: str | None
    tags: list[str]
    collections: list[str]  # collection paths, "Parent/Child"
    modified: str | None
    item_type: str
    date: str | None
    first_author: str | None
    n_creators: int
    citekey: str | None = None  # Zotero's citation key, else Extra's, else the computed one (as the note is named)
    added: str | None = None  # dateAdded: Show No note lists the papers added last first
    second_author: str | None = None  # "Kay and Keller" for two authors
    replaces: list[str] = []  # item keys merged into this one (Zotero's dc:replaces): their notes are this item's


class ZoteroBadges(BaseModel):
    key: str
    in_zotero: bool = True
    queued: bool = False
    in_progress: bool = False
    failed: bool = False
    done: bool = False
    tags: list[str] = []


class ZoteroStatus(BaseModel):
    available: bool
    reason: str | None
    fetched: str | None
    version: int | None
    items: int
    excluded: int
    counts: dict[str, int]
    refreshing: bool
    stale: bool
    error: str | None
    source: str | None = None  # "local": last read from the desktop app on this computer; "web": from zotero.org
    # Read from Zotero on this computer: whether the desktop app answered when last looked for
    # (None: the switch is off, or not looked for yet). False shows the Zotero setting it needs.
    local_answers: bool | None = None
    user_id_env: str
    api_key_env: str


# ---- service -----------------------------------------------------------------
class ZoteroService:
    def __init__(self, config: Config, client_factory: Callable[[str, str], ZoteroClient] = pyzotero_factory):
        self.config = config
        self.client_factory = client_factory
        self.path = config.app_state_dir / "zotero_index.json"
        self._lock = threading.Lock()
        self._refreshing = False
        self._error: str | None = None
        self._failures = 0  # background refreshes failed in a row (rate limit, network)
        self._last_attempt = 0.0  # time.time() of the last background attempt
        self._client: ZoteroClient | None = None
        self._doi_cache: tuple[tuple, dict[str, ZoteroItem]] | None = None
        self._reader: tuple[float, Any] | None = None  # (checked at, client): the local API is looked for once a minute
        self._data: dict[str, Any] = self._load()

    # ---- credentials -----------------------------------------------------
    def credentials(self) -> tuple[str, str] | None:
        """Environment variables first, then the credential store (the Zotero settings page)."""
        from literaturescout_pipeline.zotero.client import zotero_credentials

        return zotero_credentials(self.config.zotero.user_id_env, self.config.zotero.api_key_env)

    @property
    def available(self) -> bool:
        return self.credentials() is not None

    def _get_client(self) -> ZoteroClient:
        if self._client is None:
            creds = self.credentials()
            if creds is None:
                raise RuntimeError("Zotero credentials are not set")
            self._client = self.client_factory(*creds)
        return self._client

    def reader(self) -> Any:
        """The client to read with: the desktop app's local API while it is open
        and `zotero.local_api` is on (no rate limits), else the web client.
        Writes always go to the web (literaturescout_pipeline/zotero/local.py)."""
        web = self._get_client()
        now = time.time()
        if self._reader is not None and now - self._reader[0] < 60:
            client = self._reader[1]
            if client is web or getattr(client, "web", None) is web:
                return client
        client = zlocal.local_first(web, self.config.zotero.local_api)
        self._reader = (now, client)
        return client

    # ---- cache -------------------------------------------------------------
    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "items" in data:
                if data.get("schema") != SCHEMA:
                    data.update(version=None, fetched=None)  # due now, and in full
                return data
        except (OSError, ValueError):
            pass
        return {"schema": SCHEMA, "version": None, "fetched": None, "items": {}, "excluded": 0}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(self._data, ensure_ascii=False), encoding="utf-8")
        replace_retry(tmp, self.path)

    @property
    def items(self) -> dict[str, ZoteroItem]:
        return {k: ZoteroItem.model_validate(v) for k, v in self._data["items"].items()}

    def is_stale(self) -> bool:
        fetched = self._data.get("fetched")
        if not fetched:
            return True
        if self.config.zotero.refresh_minutes <= 0:
            return False  # background refresh disabled: whatever is cached counts as current
        try:
            age = (datetime.now() - datetime.fromisoformat(fetched)).total_seconds()
        except ValueError:
            return True
        return age > self.config.zotero.refresh_minutes * 60 * 2

    # ---- refresh -----------------------------------------------------------
    def refresh_if_due(self) -> bool:
        """Refresh when the cache is older than `refresh_minutes`. Returns True
        when a refresh ran."""
        if not self.available:
            return False
        if self._failures and time.time() - self._last_attempt < self._backoff():
            return False  # a failed refresh waits before the next try; asking at once keeps a rate limit going
        fetched = self._data.get("fetched")
        if fetched:
            try:
                age = (datetime.now() - datetime.fromisoformat(fetched)).total_seconds()
                if age < self.config.zotero.refresh_minutes * 60:
                    return False
            except ValueError:
                pass
        self._last_attempt = time.time()
        ok = self.refresh()
        self._failures = 0 if ok else self._failures + 1
        return ok

    def _backoff(self) -> float:
        """Seconds to wait after `_failures` failed tries: 2, 4, 8 minutes, then the refresh interval."""
        interval = max(self.config.zotero.refresh_minutes, 1) * 60
        return min(interval, 120 * 2 ** (self._failures - 1))

    def refresh(self, full: bool = False) -> bool:
        """Pull changes since the cached library version (or everything).
        Returns True on success; on failure the old index is kept and
        `status().error` says why."""
        if not self.available:
            self._error = "Not connected"
            return False
        if not self._lock.acquire(blocking=False):
            return False  # another refresh is running
        self._refreshing = True
        t0 = time.time()
        try:
            client = self._get_client()
            reader = self.reader()
            if zlocal.is_local(reader):
                self._refresh_local(reader.local, t0)
                return True
            version_before = None if full else self._data.get("version")
            excluded_names = sorted(self.config.zotero.excluded_collections)
            if version_before is not None and self._data.get("excluded_names") not in (None, excluded_names):
                version_before = None  # Excluded collections changed in Settings: every paper is looked at again, once
                log.info("zotero index: excluded collections changed, reading everything again")
            new_version = int(client.last_modified_version())
            if version_before is not None and new_version == version_before:
                self._data["fetched"] = _now()
                self._save()
                self._error = None
                return True
            # Collections (full list each time: cheap, and paths need the tree)
            colls = client.everything(client.collections())
            paths = _collection_paths(colls)
            if version_before is not None and self._data.get("collections") not in (None, paths):
                # a collection renamed, moved or deleted: Zotero does not mark its papers as changed
                version_before = None
                log.info("zotero index: collections changed, reading everything again")
            excluded_names_cfg = self.config.zotero.excluded_collections
            items: dict[str, Any] = {} if version_before is None else dict(self._data["items"])
            # the papers left out, by key: a changed paper moves in or out, so the count stays right
            left_out: set[str] = set() if version_before is None else set(self._data.get("excluded_items") or [])
            query = client.top(since=version_before) if version_before is not None else client.top()
            changed = client.everything(query)
            for raw in changed:
                key = raw.get("key")
                data = raw.get("data", {})
                if not key or data.get("itemType") in ("attachment", "note", "annotation"):
                    continue
                item_colls = data.get("collections") or []
                if excluded_by([paths.get(c, "") for c in item_colls], excluded_names_cfg):
                    items.pop(key, None)
                    left_out.add(key)
                    continue
                left_out.discard(key)
                items[key] = _to_item(raw, paths).model_dump()
            if version_before is not None:
                try:
                    gone = client.deleted(since=version_before) or {}
                    for key in gone.get("items", []) or []:
                        items.pop(key, None)
                        left_out.discard(key)
                except Exception as e:  # noqa: BLE001 - deletions are best effort
                    log.warning("zotero deleted() failed: %s", e)
                try:  # moved to the trash (a duplicate merged away): `top` leaves these out, `deleted` lists only emptied ones
                    for raw in client.everything(client.trash(since=version_before)):
                        items.pop(raw.get("key"), None)
                        left_out.discard(raw.get("key"))
                except AttributeError:
                    pass  # a client without trash() (tests)
                except Exception as e:  # noqa: BLE001 - best effort, like deletions
                    log.warning("zotero trash() failed: %s", e)
            self._note_citekey_changes(items)
            self._data = {
                "schema": SCHEMA,
                "version": new_version,
                "fetched": _now(),
                "items": items,
                "excluded": len(left_out),
                "excluded_items": sorted(left_out),
                "collections": paths,
                "excluded_names": excluded_names,
                "source": "web",
            }
            self._save()
            self._error = None
            log.info("zotero index: %d items, version %s, %.1fs", len(items), new_version, time.time() - t0)
            return True
        except Exception as e:  # noqa: BLE001 - any API failure keeps the old index
            self._error = str(e)[:200] or "Zotero did not answer."
            log.warning("zotero refresh failed: %s", self._error)
            return False
        finally:
            self._refreshing = False
            self._lock.release()

    @property
    def citekey_changes_path(self):
        return self.config.app_state_dir / "citekey_changes.json"

    def _note_citekey_changes(self, new_items: dict[str, Any]) -> None:
        """Papers whose citekey changed since the last copy, kept for Rename notes:
        links to a paper without a note follow its new citekey (note_rename.py)."""
        old_items = self._data.get("items") or {}
        now = _now()
        found = [
            {"key": k, "old": old["citekey"], "new": new.get("citekey"), "at": now}
            for k, old in old_items.items()
            if (new := new_items.get(k)) and old.get("citekey") and new.get("citekey") and old["citekey"] != new["citekey"]
        ]
        if not found:
            return
        try:
            kept = json.loads(self.citekey_changes_path.read_text(encoding="utf-8")).get("changes", [])
        except (OSError, ValueError):
            kept = []
        try:
            self.citekey_changes_path.write_text(json.dumps({"changes": (kept + found)[-2000:]}, indent=1), encoding="utf-8")
            log.info("zotero index: %d citekey(s) changed", len(found))
        except OSError as e:
            log.warning("citekey changes not kept: %s", e)

    def citekey_changes(self) -> list[dict]:
        try:
            return json.loads(self.citekey_changes_path.read_text(encoding="utf-8")).get("changes", [])
        except (OSError, ValueError):
            return []

    def _refresh_local(self, local: Any, t0: float) -> None:
        """Everything again from the desktop app (a few seconds, no limits). Its
        version numbers are not zotero.org's, so none is kept: the next read
        from the web, should the app be closed, is a full one."""
        excluded_names = sorted(self.config.zotero.excluded_collections)
        paths = _collection_paths(local.everything(local.collections()))
        items: dict[str, Any] = {}
        left_out: set[str] = set()
        for raw in local.everything(local.top()):
            key = raw.get("key")
            data = raw.get("data", {})
            if not key or data.get("itemType") in ("attachment", "note", "annotation") or data.get("deleted"):
                continue
            if excluded_by([paths.get(c, "") for c in data.get("collections") or []], excluded_names):
                left_out.add(key)
                continue
            items[key] = _to_item(raw, paths).model_dump()
        self._note_citekey_changes(items)
        self._data = {
            "schema": SCHEMA,
            "version": None,
            "fetched": _now(),
            "items": items,
            "excluded": len(left_out),
            "excluded_items": sorted(left_out),
            "collections": paths,
            "excluded_names": excluded_names,
            "source": "local",
        }
        self._save()
        self._error = None
        log.info("zotero index: %d items from the desktop app, %.1fs", len(items), time.time() - t0)

    # ---- queries -----------------------------------------------------------
    def status(self) -> ZoteroStatus:
        creds = self.credentials()
        z = self.config.zotero
        counts = {"queued": 0, "in_progress": 0, "failed": 0, "done": 0}
        for v in self._data["items"].values():
            tags = set(v.get("tags", []))
            counts["queued"] += z.tag_queue in tags
            counts["in_progress"] += z.tag_claimed in tags
            counts["failed"] += z.tag_failed in tags
            counts["done"] += z.tag_done in tags
        return ZoteroStatus(
            available=creds is not None,
            reason=None if creds else "enter your user ID and API key in Settings → Zotero",
            fetched=self._data.get("fetched"),
            version=self._data.get("version"),
            items=len(self._data["items"]),
            excluded=int(self._data.get("excluded", 0)),
            counts=counts,
            refreshing=self._refreshing,
            stale=self.is_stale(),
            error=self._error,
            source=self._data.get("source"),
            local_answers=zlocal.is_local(self._reader[1]) if z.local_api and self._reader is not None else None,
            user_id_env=z.user_id_env,
            api_key_env=z.api_key_env,
        )

    def by_doi(self) -> dict[str, ZoteroItem]:
        """DOI -> item, cached until the index changes."""
        stamp = (self._data.get("version"), self._data.get("fetched"), len(self._data["items"]))
        if self._doi_cache is not None and self._doi_cache[0] == stamp:
            return self._doi_cache[1]
        out: dict[str, ZoteroItem] = {}
        for v in self._data["items"].values():
            if v.get("doi"):
                out.setdefault(v["doi"], ZoteroItem.model_validate(v))
        self._doi_cache = (stamp, out)
        return out

    def badges_for(self, dois: list[str]) -> dict[str, ZoteroBadges]:
        z = self.config.zotero
        index = self.by_doi()
        out: dict[str, ZoteroBadges] = {}
        for d in dois:
            nd = norm_doi(d)
            it = index.get(nd) if nd else None
            if it is None:
                continue
            tags = set(it.tags)
            out[d] = ZoteroBadges(
                key=it.key,
                queued=z.tag_queue in tags,
                in_progress=z.tag_claimed in tags,
                failed=z.tag_failed in tags,
                done=z.tag_done in tags,
                tags=sorted(tags),
            )
        return out

    def queue(self, tag: str) -> list[ZoteroItem]:
        return [ZoteroItem.model_validate(v) for v in self._data["items"].values() if tag in v.get("tags", [])]


# ---- helpers -----------------------------------------------------------------
def _collection_paths(colls: list[dict]) -> dict[str, str]:
    by_key = {c["key"]: c.get("data", {}) for c in colls if c.get("key")}

    def path(key: str, depth: int = 0) -> str:
        d = by_key.get(key, {})
        name = d.get("name", key)
        parent = d.get("parentCollection")
        if parent and parent in by_key and depth < 20:
            return f"{path(parent, depth + 1)}/{name}"
        return name

    # a collection in Zotero's trash is gone for the reader: zotero.org still lists it, the local API does not
    return {k: path(k) for k, d in by_key.items() if not d.get("deleted")}


def _to_item(raw: dict, paths: dict[str, str]) -> ZoteroItem:
    d = raw.get("data", {})
    doi = norm_doi(d.get("DOI") or "")
    if not doi:
        extra = d.get("extra") or ""
        for line in extra.splitlines():
            if line.lower().startswith("doi:"):
                doi = norm_doi(line.split(":", 1)[1])
                break
    creators = d.get("creators") or []
    names = [n for c in creators if c.get("creatorType") in (None, "author") and (n := c.get("lastName") or c.get("name"))]
    first = names[0] if names else None
    return ZoteroItem(
        key=raw["key"],
        title=d.get("title") or "(untitled)",
        doi=doi,
        tags=sorted({t.get("tag", "") for t in d.get("tags", []) if t.get("tag")}),
        collections=sorted((paths[c] for c in d.get("collections") or [] if c in paths), key=str.lower),  # none in the trash; one order whatever the source
        modified=d.get("dateModified"),
        item_type=d.get("itemType", ""),
        date=d.get("date") or None,
        first_author=first,
        n_creators=len(creators),
        citekey=_citekey(raw),
        added=d.get("dateAdded"),
        second_author=names[1] if len(names) > 1 else None,
        replaces=_replaced(raw),
    )


def _replaced(raw: dict) -> list[str]:
    from literaturescout_pipeline.notes.owners import replaced_keys

    return replaced_keys(raw)


def _citekey(raw: dict) -> str | None:
    from literaturescout_pipeline.zotero_items import citekey_for

    try:
        return citekey_for(raw)[0] or None
    except Exception:  # noqa: BLE001 - an odd item keeps its place in the index without a key
        return None


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")
