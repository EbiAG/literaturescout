"""
Every folder, tag name and Zotero location the pipeline needs, as one
explicit object.

The app builds one of these from its own config; tests build
them from temporary folders. Nothing here touches the filesystem.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class PipelineSettings:
    # ---- folders -----------------------------------------------------------
    notes_dir: Path  # where paper notes live
    attachments_dir: Path | None = None  # image highlights; default <notes_dir>/attachments
    feeds_dir: Path | None = None  # daily digests
    state_dir: Path | None = None  # machine-local state (reading_state.json, note_failures.json)
    staging_dir: Path | None = None  # scratch output (previews, batches)
    # Root that `![[...]]` embed paths are written relative to. With an external
    # notes folder this is that folder (-> "02-Papers/attachments/x.png"); None
    # writes the bare file name, which Obsidian and the app both resolve.
    embed_root: Path | None = None

    # ---- Zotero -------------------------------------------------------------
    zotero_data_dir: Path = field(default_factory=lambda: Path.home() / "Zotero")
    linked_base_dir: str = ""  # Zotero "Linked Attachment Base Directory", if used
    excluded_collections: list[str] = field(default_factory=list)

    # ---- workflow tags (kept in Zotero, never written into notes) -----------
    tag_queue: str = "note-queued"
    tag_claimed: str = "note-in-progress"
    tag_done: str = "note-done"
    tag_failed: str = "note-failed"
    highlight_tag: str = "model-highlight"  # on the model's highlights in Zotero (categories.highlight_tag)
    tag_backfill: str = "backfill"
    other_workflow_tags: list[str] = field(default_factory=lambda: ["unread", "ObsCite"])
    tags_cleared_on_done: list[str] = field(default_factory=list)

    # ---- rendering ----------------------------------------------------------
    image_dpi: int = 150
    reading_suffix: str = "_reading"

    # ---- derived -------------------------------------------------------------
    @property
    def images_dir(self) -> Path:
        return self.attachments_dir or (self.notes_dir / "attachments")

    @property
    def workflow_tags(self) -> set[str]:
        return {
            self.tag_queue,
            self.tag_claimed,
            self.tag_done,
            self.tag_failed,
            self.tag_backfill,
            *self.other_workflow_tags,
        }

    def __post_init__(self) -> None:
        from .categories import set_highlight_tag

        set_highlight_tag(self.highlight_tag)

    @property
    def pipeline_tags(self) -> set[str]:
        """The tags the note writer manages (excluded from a note's zotero_tags)."""
        return {
            self.tag_queue,
            self.tag_done,
            self.tag_failed,
            self.tag_claimed,
            self.tag_backfill,
            *self.tags_cleared_on_done,
        }

    @classmethod
    def for_vault(cls, vault: Path, local: Path | None = None, **overrides) -> PipelineSettings:
        """The Obsidian vault layout: 01-Feeds, 02-Papers, attachments under it,
        machine-local state under `local` (default %LOCALAPPDATA%/LiteratureScout)."""
        vault = Path(vault)
        local = Path(local) if local else _default_local()
        kw: dict = dict(  # noqa: C408 - keyword form reads better here
            notes_dir=vault / "02-Papers",
            attachments_dir=vault / "02-Papers" / "attachments",
            feeds_dir=vault / "01-Feeds",
            state_dir=local / "state",
            staging_dir=local / "staging",
            embed_root=vault,
        )
        kw.update(_zotero_env())
        kw.update(overrides)
        return cls(**kw)

    @classmethod
    def for_app_folder(cls, data_dir: Path, **overrides) -> PipelineSettings:
        """The app-owned layout: notes, digests and state under one data
        folder; embeds by bare file name. The app passes its own folders
        (an external notes folder included) as overrides."""
        data_dir = Path(data_dir)
        kw: dict = dict(  # noqa: C408
            notes_dir=data_dir / "notes",
            attachments_dir=data_dir / "notes" / "attachments",
            feeds_dir=data_dir / "digests",
            state_dir=data_dir / "state",
            staging_dir=data_dir / "staging",
            embed_root=None,
        )
        kw.update(_zotero_env())
        kw.update(overrides)
        return cls(**kw)


def _zotero_env() -> dict:
    """ZOTERO_DATA_DIR / ZOTERO_LINKED_BASE_DIR, when set: where the PDFs are."""
    kw: dict = {}
    env_zd = os.environ.get("ZOTERO_DATA_DIR")
    if env_zd:
        kw["zotero_data_dir"] = Path(env_zd)
    env_lb = os.environ.get("ZOTERO_LINKED_BASE_DIR")
    if env_lb:
        kw["linked_base_dir"] = env_lb
    return kw


def _default_local() -> Path:
    import platform

    system = platform.system()
    if system == "Windows":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "LiteratureScout"
    if system == "Darwin":
        return Path.home() / "Library" / "Application Support" / "LiteratureScout"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "literaturescout"
