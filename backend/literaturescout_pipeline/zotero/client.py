"""A pyzotero client from the environment variables named in the config,
wrapped so it waits when Zotero is busy (polite.py)."""

from __future__ import annotations

ZOTERO_USER_ID_STORE = "zotero:user_id"  # credential-store entries
ZOTERO_API_KEY_STORE = "zotero:api_key"


def zotero_credentials(user_id_env: str = "ZOTERO_USER_ID", api_key_env: str = "ZOTERO_API_KEY") -> tuple[str, str] | None:
    """(user id, API key) from the named environment variables first, else
    from the system credential store where the Zotero settings page puts
    them. None when either is missing. Values are never logged or returned
    anywhere else."""
    from ..llm.keys import resolve_key

    user_id = (resolve_key(user_id_env, ZOTERO_USER_ID_STORE) or "").strip()
    api_key = (resolve_key(api_key_env, ZOTERO_API_KEY_STORE) or "").strip()
    return (user_id, api_key) if user_id and api_key else None


def make_client(user_id_env: str = "ZOTERO_USER_ID", api_key_env: str = "ZOTERO_API_KEY", log=None, waits=None, local: bool = False):
    """The web-API client, or None when the credentials are not set (see
    `zotero_credentials`). A 429 or 503 waits and tries again (`waits`,
    default a job's: 30 s, 1, 2 and 4 min); `log` hears about each wait.
    With `local`, reads go to the desktop app's local API while it is open
    (local.py); writes stay on the web."""
    creds = zotero_credentials(user_id_env, api_key_env)
    if creds is None:
        return None
    user_id, api_key = creds
    from pyzotero import zotero

    from .polite import JOB_WAITS, PoliteZotero

    from .local import local_first

    web = PoliteZotero(zotero.Zotero(user_id, "user", api_key), waits=JOB_WAITS if waits is None else waits, log=log)
    zot = local_first(web, local)
    if local and log:
        log("  Zotero: reading from the desktop app on this computer" if zot is not web else "  Zotero: the desktop app is not open; reading from zotero.org")
    return zot
