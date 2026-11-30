"""
A pyzotero client that waits when Zotero is busy, instead of failing.

Zotero's web API limits requests per API key without a published number.
When it is too busy it answers 429 (or 503). pyzotero waits by itself when
the answer says how long (Backoff / Retry-After); without that it raises
`TooManyRetriesError` at once. `PoliteZotero` catches those answers, waits
and tries the same call again, the waits growing (`waits`); after the last
one it raises `ZoteroBusy`.

A 429 slows every client in this process (the app's index refresh, the
Papers page's checks and a running Paper notes job share one API key):
`PoliteZotero.busy_until` is shared, and each call first waits until then,
or raises `ZoteroBusy` at once when that is longer than the client's
longest wait (the Papers page does not hang for minutes).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

JOB_WAITS = (30, 60, 120, 240)  # a note run: about 7.5 minutes in all, then the run stops
APP_WAITS = (10, 30)  # the app's own calls: a page is waiting

_RATE_LIMITED = ("TooManyRetriesError", "TooManyRequestsError")


class ZoteroBusy(Exception):
    """Zotero kept answering 'too many requests' after every wait."""


def rate_limited(e: BaseException) -> bool:
    """A 429 or a 503 from Zotero (pyzotero's classes, or the code in its message)."""
    if type(e).__name__ in _RATE_LIMITED:
        return True
    text = str(e)
    return any(f"Code: {c}" in text or f"'{c} " in text for c in (429, 503))


class PoliteZotero:
    busy_until: float = 0.0  # shared: time.time() before which no client in this process asks Zotero
    _lock = threading.Lock()

    def __init__(
        self,
        zot: Any,
        waits: tuple[int, ...] = JOB_WAITS,
        log: Callable[[str], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.time,
    ):
        object.__setattr__(self, "_zot", zot)
        object.__setattr__(self, "_waits", tuple(waits))
        object.__setattr__(self, "_log", log or (lambda s: None))
        object.__setattr__(self, "_sleep", sleep)
        object.__setattr__(self, "_clock", clock)

    def __getattr__(self, name: str) -> Any:
        attr = getattr(self._zot, name)
        if not callable(attr) or name.startswith("_"):
            return attr
        return lambda *a, **kw: self._call(name, attr, a, kw)

    def everything(self, query: Any) -> list:
        """All pages of `query` (the first page, already fetched), each further
        page retried on its own: pyzotero's own `everything` starts a new list
        on each call, so retrying it whole after a refused page would drop the
        pages before it."""
        items = list(query)
        while (getattr(self._zot, "links", None) or {}).get("next"):
            page = self._call("follow", self._zot.follow, (), {})
            if not page:
                break
            items.extend(page)
        return items

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._zot, name, value)  # pyzotero keeps request state (links, params) on the client

    def _call(self, name: str, fn: Callable, a: tuple, kw: dict) -> Any:
        longest = max(self._waits, default=0)
        waits = list(self._waits)
        while True:
            pause = PoliteZotero.busy_until - self._clock()
            if pause > 0:
                if pause > longest:
                    raise ZoteroBusy(f"Zotero asks for a pause of {_minutes(pause)}; try again then.")
                self._sleep(pause)
            try:
                return fn(*a, **kw)
            except Exception as e:
                if not rate_limited(e):
                    raise
                if not waits:
                    raise ZoteroBusy("Zotero kept answering 'too many requests'; try again in a few minutes.") from e
                wait = waits.pop(0)
                with PoliteZotero._lock:
                    PoliteZotero.busy_until = max(PoliteZotero.busy_until, self._clock() + wait)
                self._log(f"    [zotero] too many requests ({name}); waiting {wait} s and trying again")


def _minutes(seconds: float) -> str:
    return f"{round(seconds)} s" if seconds < 90 else f"{round(seconds / 60)} min"
