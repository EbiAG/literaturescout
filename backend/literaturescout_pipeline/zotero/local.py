"""
Reading Zotero through its local API (the desktop app, when it is open)
instead of the web API: no rate limits, and the whole library in seconds.

Zotero 7+ serves the web API's read endpoints at http://127.0.0.1:23119/api/
when "Allow other applications on this computer to communicate with Zotero"
is on (Settings → Advanced). `LocalFirst` sends every read there and every
write (tags, highlights, file downloads) through the web client, which is
also what a write must read first (an item's version, the library version):
the local API numbers versions differently, so a version read locally would
make Zotero refuse the write. See `web_of`.

The local library's version numbers are not the web's, and changes made in
the desktop app only get a version when they sync. So nothing compares local
versions: whoever reads through `LocalFirst` reads everything it needs
(`is_local` tells it), which takes seconds locally.

When Zotero is closed, or `zotero.local_api` is off, everything goes to the
web as before.
"""

from __future__ import annotations

from typing import Any

LOCAL_URL = "http://127.0.0.1:23119/api"
LOCAL_LIBRARY = "users/0"  # the local API's name for the user's own library

ANNOTATIONS_TTL = 60  # seconds a read of all annotations serves `annotations_of` (one note run, or a page's checks)

# pyzotero calls that only read; anything else (update_item, dump, create_items, ...) goes to the web
READS = frozenset({"item", "items", "top", "children", "collections", "collections_top", "collections_sub", "everything", "follow", "trash", "num_items", "item_template"})


def local_up(timeout: float = 1.5, http: Any = None) -> bool:
    """True when the desktop app answers on its local API."""
    try:
        if http is None:
            import requests as http  # noqa: N811 - a stand-in for tests
        r = http.get(f"{LOCAL_URL}/{LOCAL_LIBRARY}/items/top", params={"limit": 1, "format": "keys"}, timeout=timeout)
        return r.status_code == 200
    except Exception:  # noqa: BLE001 - not running, port closed, setting off
        return False


class LocalFirst:
    """Reads from the local API, writes (and the reads a write depends on) through `web`."""

    is_local = True

    def __init__(self, local: Any, web: Any, clock=None):
        import time

        object.__setattr__(self, "local", local)
        object.__setattr__(self, "web", web)
        object.__setattr__(self, "_clock", clock or time.time)
        object.__setattr__(self, "_annotations", None)  # (read at, {attachment key: [annotation, ...]})

    def annotations_of(self, attachment_key: str) -> list[dict]:
        """The annotations on one attachment. The local API does not list them as
        the attachment's children (it answers none), only in the library's list of
        annotations: that list is read once (seconds) and kept for a minute."""
        cached = self._annotations
        if cached is None or self._clock() - cached[0] > ANNOTATIONS_TTL:
            by_parent: dict[str, list[dict]] = {}
            for a in self.local.everything(self.local.items(itemType="annotation")):
                parent = a.get("data", {}).get("parentItem")
                if parent:
                    by_parent.setdefault(parent, []).append(a)
            cached = (self._clock(), by_parent)
            object.__setattr__(self, "_annotations", cached)
        return list(cached[1].get(attachment_key, []))

    def __getattr__(self, name: str) -> Any:
        if name in READS:
            return getattr(self.local, name)
        if self.web is None:
            raise AttributeError(f"{name}: no web client (the Zotero account is not set)")
        return getattr(self.web, name)  # writes, last_modified_version, library_id, api_key, ...

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self.local, name, value)


def web_of(zot: Any) -> Any:
    """The client a write must use, with the reads it depends on."""
    return getattr(zot, "web", zot)


def web_version_now(zot: Any) -> int | None:
    """zotero.org's library version, asked once without waiting (the polite
    client's waits skipped): None when zotero.org is busy or unreachable."""
    web = web_of(zot)
    raw = getattr(web, "_zot", web)
    try:
        return int(raw.last_modified_version())
    except Exception:  # noqa: BLE001 - busy (429), offline: the caller keeps what it had
        return None


def is_local(zot: Any) -> bool:
    return bool(getattr(zot, "is_local", False))


def local_first(web: Any, enabled: bool = True, up=None) -> Any:
    """`web` wrapped to read locally when that is on and the desktop app answers; else `web`."""
    if not enabled or not (up or local_up)():  # looked up when called, so tests can close the local API
        return web
    from pyzotero import zotero

    return LocalFirst(zotero.Zotero(0, "user", local=True), web)
