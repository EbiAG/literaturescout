"""
The names an install registers on the computer: the autostart entry, the
shortcut and its app folder. An *instance* name (config `[server] instance`,
`install.ps1 -Instance test`) gives a second install its own set, so it runs
beside the first without touching it: for testing a release before it
replaces the install in use. The usual install has none.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

APP = "LiteratureScout"


@dataclass(frozen=True)
class Names:
    instance: str  # "" for the usual install
    app: str  # shown to the user: shortcut, app bundle, messages
    task: str  # Windows Task Scheduler
    agent: str  # macOS launch agent label
    unit: str  # Linux systemd user service
    desktop: str  # Linux .desktop file name, without the suffix
    folder: str  # the app folder's name under the system's app-data folder


def clean(instance: str | None) -> str:
    """Lowercase letters, digits and hyphens: safe in every one of the names above."""
    return re.sub(r"[^a-z0-9]+", "-", (instance or "").lower()).strip("-")


def names(instance: str | None = None) -> Names:
    s = clean(instance)
    if not s:
        return Names("", APP, f"{APP} app", "com.literaturescout.app", "literaturescout.service", "literaturescout", APP)
    return Names(s, f"{APP} ({s})", f"{APP} app ({s})", f"com.literaturescout.app.{s}", f"literaturescout-{s}.service", f"literaturescout-{s}", f"{APP}-{s}")
