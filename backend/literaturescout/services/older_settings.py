"""
One-time moves at start for settings whose shape changed, written to the
settings overlay the way the Settings pages write it. The config file is
left as it is; the overlay wins from then on, so each move runs once.

- `[llm] notes_model` (before 2026-11-29): one optional override is left, for
  the digest. The notes model becomes the model; the old model screens the
  digest unless a screening model was set.
- `[email] daily` (before 2026-11-29): one switch, Send e-mails. Mail went out
  only with both on, so `enabled` becomes `enabled and daily`.
"""

from __future__ import annotations

import logging

from literaturescout_pipeline.llm.settings import notes_model_moved

from ..config import Config

log = logging.getLogger(__name__)


def adopt_older_settings(config: Config) -> list[str]:
    """Move the older keys; the sections changed (empty when none)."""
    from .settings_store import SettingsStore

    store = SettingsStore(config)
    done: list[str] = []
    moved = notes_model_moved(config.llm.model_dump())
    if moved:
        store.store_raw("llm", moved)
        log.info("Language model: the model for notes is now the model%s", "; the old model screens the digest" if "scoring_model" in moved else "")
        done.append("llm")
    if not config.email.daily:
        store.store_raw("email", {"enabled": False, "daily": True})
        log.info("E-mail: Send each digest was off, so Send e-mails is off")
        done.append("email")
    return done
