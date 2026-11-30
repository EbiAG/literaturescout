"""
The pipeline's only Zotero writes, behind two permissions:

- `write_tags`: move the workflow tags the user configured (queue, claimed,
  done, failed, and the ones cleared on completion). No other tag on an item
  is ever added or removed.
- `write_highlights`: create highlight annotations tagged `claude` on the
  paper's PDF, and delete only such annotations that carry no comment line
  of the reader's.

Both default to off. Every write, done or withheld, is recorded in the
run's write log so the app can show exactly what happened. Nothing else on
an item is ever written.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from .. import highlights as hl
from ..settings import PipelineSettings
from .local import web_of

Log = Callable[[str], None]


@dataclass
class WriteEntry:
    item: str  # Zotero item key (or attachment key for highlights)
    citekey: str
    action: str  # "tags" | "highlights" | "highlights-removed"
    detail: str
    done: bool  # False = withheld (permission off or dry run)
    error: str | None = None


@dataclass
class ZoteroWriter:
    zot: object | None
    settings: PipelineSettings
    write_tags: bool = False
    write_highlights: bool = False
    dry: bool = False
    log: Log = lambda s: None
    entries: list[WriteEntry] = field(default_factory=list)
    highlights_error: str | None = None  # why Zotero refused the last create_highlights (None: written, or not tried)

    # ---------------------------------------------------------------- tags --
    @property
    def managed_tags(self) -> set[str]:
        return set(self.settings.pipeline_tags) | set(self.settings.tags_cleared_on_done)

    def swap_tags(self, item: dict, citekey: str, remove: list[str] = (), add: list[str] = ()) -> bool:
        """Remove/add workflow tags. Returns True when Zotero was changed."""
        ignored = [t for t in (*remove, *add) if t not in self.managed_tags]
        remove = [t for t in remove if t in self.managed_tags]
        add = [t for t in add if t in self.managed_tags]
        if ignored:
            self.log(f"    [zotero] refusing to touch tags outside the workflow set: {', '.join(ignored)}")
        detail = " ".join(filter(None, [("-" + ", -".join(remove)) if remove else "", ("+" + ", +".join(add)) if add else ""])) or "(nothing)"
        allowed = self.write_tags and not self.dry and self.zot is not None
        entry = WriteEntry(item=item.get("key", ""), citekey=citekey, action="tags", detail=detail, done=False)
        self.entries.append(entry)
        if not allowed:
            why = "dry run" if self.dry else "write_tags is off" if not self.write_tags else "no Zotero client"
            self.log(f"    [zotero] would change tags {detail} ({why})")
            return False
        try:
            web = web_of(self.zot)  # the item as zotero.org has it: its version is what the write is checked against
            fresh = web.item(item["key"])
            tags = [t for t in fresh["data"].get("tags", []) if t.get("tag") not in remove]
            have = {t.get("tag") for t in tags}
            tags += [{"tag": t} for t in add if t not in have]
            fresh["data"]["tags"] = tags
            web.update_item(fresh)
            entry.done = True
            self.log(f"    [zotero] tags {detail}")
            return True
        except Exception as e:  # noqa: BLE001 - a tag failure must not cost the note
            entry.error = str(e)[:200]
            self.log(f"    [zotero] tag change failed: {entry.error}")
            return False

    # ---------------------------------------------------------- highlights --
    def create_highlights(self, att_key: str | None, citekey: str, located: list[dict], force: bool = False) -> list[dict] | None:
        """Create highlights for the located passages. Returns the results
        with 'key' set where created, or None when nothing was written."""
        self.highlights_error = None
        found = [r for r in located if r.get("found")]
        if not att_key or not found:
            return None
        allowed = self.write_highlights and not self.dry and self.zot is not None
        entry = WriteEntry(item=att_key, citekey=citekey, action="highlights", detail=f"{len(found)} passage(s)", done=False)
        self.entries.append(entry)
        if not allowed:
            why = "dry run" if self.dry else "not on the PDF this run" if not self.write_highlights else "no Zotero client"
            self.log(f"    [zotero] would write {len(found)} highlight(s) ({why}); they stay in the note only")
            return None
        try:
            existing = hl.claude_annotations(web_of(self.zot), att_key)  # zotero.org's: the desktop app lists no annotations as children
            if existing:
                if not force:
                    entry.detail += "; the PDF already has model highlights, left as they are"
                    self.log("    [highlights] the PDF already has model highlights; left as they are (force replaces the uncommented ones)")
                    return None
                deleted, kept = hl.remove_untouched(self.zot, att_key)
                self.entries.append(WriteEntry(item=att_key, citekey=citekey, action="highlights-removed", detail=f"{deleted} untouched removed, {kept} with comments kept", done=True))
                self.log(f"    [highlights] removed {deleted} untouched model highlights, kept {kept} with your comments")
            results = hl.create(self.zot, att_key, located)
            made = sum(1 for r in results if r.get("key"))
            entry.done, entry.detail = True, f"{made}/{len(located)} written"
            self.log(f"    [highlights] {hl.summary(results)}")
            return results
        except Exception as e:  # noqa: BLE001
            entry.error = self.highlights_error = str(e)[:200]
            self.log(f"    [highlights] failed: {entry.error}")
            return None

    def report(self) -> list[dict]:
        return [asdict(e) for e in self.entries]
