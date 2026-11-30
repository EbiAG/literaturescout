"""
Model-assisted tag merges. The
vocabulary of the summary notes goes to the configured language model in
one call when it fits the model's context (batches otherwise), and the
model proposes groups: a surviving name, the tags folding into it, the
kind (the same thing under another name, or a narrow tag into a broader
one) and a reason. Every proposal is checked here, gets the local evidence
attached (the name rules of the Tags page, the overlap of notes), and waits
in `<app_state>/tag_merge.json` for the user's decision. Nothing in
the notes changes until Apply, which runs each accepted group through the
Tags page's rename operation, so the preview contract, the conflict checks
and the undo entries are the same. Rejected groups are remembered and not
proposed again; a user's own `tag-merges.csv` (from,to) can be
imported as accepted groups.
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import threading
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from literaturescout_pipeline.llm import LLM, LLMError
from literaturescout_pipeline.llm.jsonrepair import JSONRepairError, parse_json
from literaturescout_pipeline.templates import resolve

from .note_edit import EditRefused, norm_topic
from .notes_index import NoteMeta, NotesIndex
from .tags import TagService, _one_edit_apart, _topic_notes, topic_key, vocabulary

log = logging.getLogger(__name__)

SYSTEM = "You tidy the tag vocabulary of a researcher's paper notes. Answer with JSON only, following the schema given."

INSTRUCTIONS = """Below is the complete list of tags used on {notes} paper notes ({n} tags). Each line gives the tag, how many notes carry it, the tags it most often appears with, and up to two note titles. The vocabulary has grown note by note, so many tags say the same thing in different words and many are used once; the aim is a vocabulary a reader can browse.

Go through every tag under "Decide these" and check it against the whole list. Propose groups of tags that should become one tag:
- "same": the same concept under different names: spelling (behaviour / behavior), singular and plural, separators, abbreviations, synonyms, word order (nest-architecture / architecture-of-nests), a general and a specific wording of one idea (queen-acceptance / queen-adoption).
- "broader": a tag on one or two notes that is a narrow case of a wider tag on many, when a reader searching the wider tag would want those notes too.

Rules:
- A tag belongs to at most one group. Never merge two concepts a researcher in this field keeps apart (polygyny and polyandry; nestmate recognition and kin recognition).
- The surviving name is one of the group's tags, normally the most used one: lower-case words joined by hyphens.
- One short reason per group.
- Be thorough, not timid: a vocabulary of this size usually holds dozens of groups, and a tag left alone stays a tag of its own. Tags that truly need no change are left out; an empty list is a valid answer only when nothing fits.

Tags, the whole vocabulary:
{tags}

Decide these ({focus_n} tags):
{focus}"""

SCHEMA = {
    "type": "object",
    "properties": {
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "keep": {"type": "string"},
                    "merge": {"type": "array", "items": {"type": "string"}},
                    "kind": {"type": "string", "enum": ["same", "broader"]},
                    "reason": {"type": "string"},
                },
                "required": ["keep", "merge", "kind", "reason"],
            },
        }
    },
    "required": ["groups"],
}

RESERVE_TOKENS = 6000  # room for the answer
FOCUS = 120  # tags decided per call; the whole list stays in view for the look-up
EVERY = "(every tag above)"
CO_TAGS = 3
TITLES = 2
MAX_TITLE = 90
STATUSES = ("proposed", "accepted", "rejected", "applied")


class MergeGroup(BaseModel):
    id: str
    keep: str
    merge: list[str]
    counts: dict[str, int]  # tag -> notes, for every tag of the group
    kind: str  # same | broader
    reason: str
    evidence: list[str] = []
    status: str  # proposed | accepted | rejected | applied
    source: str = "model"  # model | file
    applied: list[dict] = []  # per rename: {from, to, changed, skipped, undo_id}


class MergeView(BaseModel):
    status: str  # idle | running | done | error
    message: str | None = None
    ran_at: str | None = None
    model: str | None = None
    calls: int = 0
    call: int = 0  # the call in progress while running
    groups: list[MergeGroup] = []
    totals: dict[str, int] = {}
    can_import: bool = False
    editable: bool = True


# ---- the prompt ------------------------------------------------------------------
def merge_prompt(config) -> tuple[str | None, str]:
    """(the user's instruction template or None for the default, source)."""
    text, source = resolve(config.tags.merge_prompt, config.tags.merge_prompt_file, config.source.parent if config.source else None, INSTRUCTIONS)
    return (None if source == "default" else text), source


def tag_lines(notes: list[NoteMeta]) -> tuple[list[str], int]:
    """One line per tag, most used first; and the count of notes with tags."""
    topic_notes = _topic_notes(notes)
    counts, _last, co = vocabulary(notes)
    titles: dict[str, list[tuple[str, str]]] = {}
    for m in topic_notes:
        for t in dict.fromkeys(m.topics):
            titles.setdefault(t, []).append((m.created or "", (m.title or m.stem)[:MAX_TITLE]))
    lines = []
    for t in sorted(counts, key=lambda t: (-counts[t], t)):
        cotags = ", ".join(o for o, _ in co[t].most_common(CO_TAGS))
        recent = [title for _, title in sorted(titles.get(t, []), reverse=True)[:TITLES]]
        n = counts[t]
        line = f"{t} ({n} note{'s' if n != 1 else ''}"
        if cotags:
            line += f"; with: {cotags}"
        line += ")"
        if recent:
            line += " " + " | ".join(f'"{x}"' for x in recent)
        lines.append(line)
    return lines, len(topic_notes)


def build_prompt(lines: list[str], notes: int, instructions: str | None = None, total: int | None = None, focus: list[str] | None = None) -> str:
    """`total`: the vocabulary's size when `lines` is only part of it (a preview);
    `focus`: the tags this call decides, None = every tag listed."""
    n = total if total is not None else len(lines)
    return (instructions or INSTRUCTIONS).format(notes=notes, n=n, tags="\n".join(lines), focus_n=len(focus) if focus else n, focus="\n".join(focus) if focus else EVERY)


def estimate_tokens(text: str) -> int:
    return len(text) // 4 + 1


def make_calls(lines: list[str], notes: int, instructions: str | None, context_tokens: int) -> list[dict]:
    """The calls: `{"tags": the lines listed, "focus": the lines decided or None}`.
    A small vocabulary is one call. A larger one is decided in slices of FOCUS
    tags with the whole list in view, because a model asked for everything at
    once answers with a handful; when even that does not fit the context, each
    slice goes alone."""
    head = estimate_tokens(build_prompt([], notes, instructions))
    budget = max(500, int(context_tokens * 0.9) - RESERVE_TOKENS - head)
    full = sum(estimate_tokens(ln) for ln in lines)
    if len(lines) <= FOCUS and full <= budget:
        return [{"tags": lines, "focus": None}]
    slices = [lines[i : i + FOCUS] for i in range(0, len(lines), FOCUS)]
    out: list[dict] = []
    for sl in slices:
        if full + sum(estimate_tokens(ln) for ln in sl) <= budget:
            out.append({"tags": lines, "focus": sl})
        elif sum(estimate_tokens(ln) for ln in sl) <= budget:
            out.append({"tags": sl, "focus": None})
        else:  # a slice too big for the context on its own: split it further
            cur: list[str] = []
            used = 0
            for ln in sl:
                t = estimate_tokens(ln)
                if cur and used + t > budget:
                    out.append({"tags": cur, "focus": None})
                    cur, used = [], 0
                cur.append(ln)
                used += t
            if cur:
                out.append({"tags": cur, "focus": None})
    return out


def parse_groups(text: str) -> list[dict]:
    """The model's groups, tolerant of a bare list or a single object."""
    data = parse_json(text, (dict, list))
    rows = data.get("groups") if isinstance(data, dict) else data
    if isinstance(data, dict) and rows is None and "keep" in data:
        rows = [data]
    return [r for r in (rows or []) if isinstance(r, dict)]


# ---- the service --------------------------------------------------------------------
def _gid(keep: str, merge: list[str]) -> str:
    return hashlib.sha1(("|".join([keep, *sorted(merge)])).encode("utf-8")).hexdigest()[:12]


def _evidence(tag: str, keep: str, counts: dict, co: dict) -> list[str]:
    out = []
    ka, kb = topic_key(tag), topic_key(keep)
    if ka == kb:
        out.append("the same name after spelling, plural and separators")
    elif _one_edit_apart(ka, kb):
        out.append("one letter apart")
    shared = co.get(tag, {}).get(keep, 0) if counts.get(tag) else 0
    if counts.get(tag):
        out.append(f"{shared} of {counts[tag]} notes also carry {keep}")
    return out


class TagMergeService:
    def __init__(
        self,
        notes: NotesIndex,
        tags_factory: Callable[[], TagService],
        state_file: Path,
        csv_file: Path,
        llm_factory: Callable[[], LLM],
        context_tokens: int,
        instructions_fn: Callable[[], str | None],
        editable: bool = True,
    ):
        self.notes = notes
        self.tags_factory = tags_factory
        self.state_file = state_file
        self.csv_file = csv_file
        self.llm_factory = llm_factory
        self.context_tokens = context_tokens
        self.instructions_fn = instructions_fn
        self.editable = editable
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._progress = {"status": "idle", "message": None, "call": 0, "calls": 0}

    # -- state --
    def _load(self) -> dict:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("groups", [])
                data.setdefault("rejected", [])
                return data
        except (OSError, ValueError):
            pass
        return {"schema": 1, "groups": [], "rejected": []}

    def _save(self, state: dict) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.state_file)

    def view(self) -> MergeView:
        state = self._load()
        groups = [MergeGroup(**g) for g in state["groups"]]
        running = self._thread is not None and self._thread.is_alive()
        status = "running" if running else (self._progress["status"] if self._progress["status"] == "error" else ("done" if state.get("ran_at") else "idle"))
        totals = {s: sum(1 for g in groups if g.status == s) for s in STATUSES}
        return MergeView(
            status=status,
            message=self._progress["message"] if status in ("running", "error") else state.get("message"),
            ran_at=state.get("ran_at"),
            model=state.get("model"),
            calls=state.get("calls", 0) if not running else self._progress["calls"],
            call=self._progress["call"] if running else 0,
            groups=groups,
            totals=totals,
            can_import=self.csv_file.is_file() and not state.get("imported"),
            editable=self.editable,
        )

    # -- the model pass --
    def run(self) -> MergeView:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                raise EditRefused("The language model is already working on the tags.")
            self._progress = {"status": "running", "message": "Starting", "call": 0, "calls": 0}
            self._thread = threading.Thread(target=self._run, name="tag-merge", daemon=True)
            self._thread.start()
        return self.view()

    def wait(self, timeout: float = 60.0) -> None:
        t = self._thread
        if t is not None:
            t.join(timeout)

    def _run(self) -> None:
        try:
            notes = self.notes.all()
            lines, n_notes = tag_lines(notes)
            if not lines:
                raise EditRefused("No tags yet.")
            instructions = self.instructions_fn()
            calls = make_calls(lines, n_notes, instructions, self.context_tokens)
            self._progress.update(calls=len(calls), message="Asking the language model")
            llm = self.llm_factory()
            raw: list[dict] = []
            call_log: list[dict] = []
            for i, call in enumerate(calls, 1):
                self._progress.update(call=i, message=f"Asking {llm.label}, call {i} of {len(calls)}")
                reply = llm.complete(SYSTEM, build_prompt(call["tags"], n_notes, instructions, total=len(lines), focus=call["focus"]), SCHEMA)
                try:
                    groups = parse_groups(reply.text)
                except JSONRepairError as e:
                    raise EditRefused(f"Unexpected answer from the language model (call {i}).") from e
                raw.extend(groups)
                call_log.append({"decided": len(call["focus"] or call["tags"]), "listed": len(call["tags"]), "groups": len(groups), "seconds": round(reply.seconds, 1)})
                log.info("tag merge call %d/%d: %d tags decided, %d groups", i, len(calls), len(call["focus"] or call["tags"]), len(groups))
            counts, _last, co = vocabulary(notes)
            state = self._load()
            self._merge_in(state, self._validate(raw, counts, co), llm.label, len(calls))
            state["call_log"] = call_log
            self._save(state)
            self._progress.update(status="done", message=None)
        except (LLMError, EditRefused, OSError) as e:
            log.warning("tag merge failed: %s", e)
            self._progress.update(status="error", message=str(e))
        except Exception as e:
            log.exception("tag merge failed")
            self._progress.update(status="error", message=str(e)[:200] or "The tag merge failed.")

    @staticmethod
    def _validate(raw: list[dict], counts: dict, co: dict) -> list[MergeGroup]:
        """Groups the vocabulary can take: known tags, a tag in one group only,
        the survivor a normal name and not among the folded tags."""
        taken: set[str] = set()
        out: list[MergeGroup] = []
        for r in raw:
            keep = norm_topic(str(r.get("keep") or ""))
            merge_raw = r.get("merge") if isinstance(r.get("merge"), list) else []
            merge = []
            for t in merge_raw:
                t = str(t or "").strip()
                if t and t in counts and t != keep and t not in taken and t not in merge:
                    merge.append(t)
            if not keep or not merge or keep in taken:
                continue
            kind = r.get("kind") if r.get("kind") in ("same", "broader") else "same"
            taken.update(merge)
            taken.add(keep)
            evidence = [e for t in merge for e in _evidence(t, keep, counts, co)]
            group_counts = {t: counts.get(t, 0) for t in [keep, *merge]}
            out.append(MergeGroup(id=_gid(keep, merge), keep=keep, merge=merge, counts=group_counts, kind=kind, reason=str(r.get("reason") or "").strip()[:300], evidence=evidence, status="proposed"))
        return out

    @staticmethod
    def _merge_in(state: dict, new: list[MergeGroup], model: str, calls: int) -> None:
        """Accepted and applied groups stay; rejected tag sets are not proposed
        again; the old proposals give way to the new ones."""
        kept = [g for g in state["groups"] if g.get("status") in ("accepted", "applied")]
        busy = {t for g in kept for t in [g["keep"], *g["merge"]]}
        rejected = [set(x) for x in state.get("rejected", [])]
        fresh = []
        for g in new:
            tags = {g.keep, *g.merge}
            if tags & busy or any(tags <= r for r in rejected):
                continue
            fresh.append(g.model_dump())
        state["groups"] = kept + fresh
        state["ran_at"] = datetime.now().isoformat(timespec="seconds")
        state["model"] = model
        state["calls"] = calls
        state["message"] = f"{len(fresh)} new group{'s' if len(fresh) != 1 else ''}." if fresh else "No new groups."

    # -- decisions --
    def decide(self, group_id: str, status: str, keep: str | None = None) -> MergeView:
        if status not in ("proposed", "accepted", "rejected"):
            raise EditRefused(f"unknown status {status!r}")
        state = self._load()
        g = next((x for x in state["groups"] if x["id"] == group_id), None)
        if g is None:
            raise EditRefused("That group is no longer listed.")
        if g["status"] == "applied":
            raise EditRefused("That group is already applied.")
        tags = [g["keep"], *g["merge"]]
        if keep:
            keep = norm_topic(keep)
            if keep not in tags:
                raise EditRefused("The surviving name must be one of the group's tags.")
            g["keep"], g["merge"] = keep, [t for t in tags if t != keep]
        tagset = sorted(tags)
        rejected = [x for x in state.get("rejected", []) if sorted(x) != tagset]
        if status == "rejected":
            rejected.append(tagset)
        state["rejected"] = rejected
        g["status"] = status
        self._save(state)
        return self.view()

    def apply(self) -> dict:
        """Every accepted group through the Tags page's rename, one tag at a time."""
        if not self.editable:
            raise EditRefused("Editing notes is off: switch it on in Settings → Notes folder.")
        state = self._load()
        tags = self.tags_factory()
        groups_done, changed, skipped = 0, 0, []
        for g in state["groups"]:
            if g["status"] != "accepted":
                continue
            results = []
            for t in g["merge"]:
                try:
                    pv = tags.preview("rename", t, g["keep"])
                    res = tags.apply("rename", t, g["keep"], {r.stem: r.mtime for r in pv.notes})
                except EditRefused as e:
                    results.append({"from": t, "to": g["keep"], "changed": 0, "skipped": [{"stem": "", "reason": str(e)}], "undo_id": None})
                    skipped.append({"tag": t, "reason": str(e)})
                    continue
                results.append({"from": t, "to": g["keep"], "changed": len(res.changed), "skipped": res.skipped, "undo_id": res.undo_id})
                changed += len(res.changed)
                skipped.extend({"tag": t, **s} for s in res.skipped)
            g["applied"] = results
            g["status"] = "applied"
            groups_done += 1
        self._save(state)
        log.info("tag merge apply: %d group(s), %d note(s) changed, %d skipped", groups_done, changed, len(skipped))
        return {"groups": groups_done, "changed": changed, "skipped": skipped}

    def import_csv(self) -> MergeView:
        """`tag-merges.csv` in the app folder: `from,to` rows (comments with #)
        become accepted groups, one per surviving name; rows whose tag is gone
        are skipped. The file is read once."""
        if not self.csv_file.is_file():
            raise EditRefused("No merges to import.")
        counts, _last, co = vocabulary(self.notes.all())
        state = self._load()
        busy = {t for g in state["groups"] if g.get("status") != "rejected" for t in [g["keep"], *g["merge"]]}
        by_keep: dict[str, list[str]] = {}
        with self.csv_file.open(encoding="utf-8-sig", newline="") as fh:
            for row in csv.reader(fh):
                if not row or row[0].strip().startswith("#") or len(row) < 2:
                    continue
                src, dst = row[0].strip(), norm_topic(row[1].strip())
                if src.lower() == "from" or not dst or src == dst or src not in counts or src in busy or dst in busy:
                    continue
                by_keep.setdefault(dst, []).append(src)
                busy.add(src)
        added = 0
        for keep, merge in by_keep.items():
            merge = [t for t in dict.fromkeys(merge) if t != keep]
            if not merge:
                continue
            evidence = [e for t in merge for e in _evidence(t, keep, counts, co)]
            state["groups"].append(MergeGroup(id=_gid(keep, merge), keep=keep, merge=merge, counts={t: counts.get(t, 0) for t in [keep, *merge]}, kind="same", reason="from your imported merges", evidence=evidence, status="accepted", source="file").model_dump())
            added += 1
        state["imported"] = datetime.now().isoformat(timespec="seconds")
        state["message"] = f"Imported {added} merge{'s' if added != 1 else ''}."
        self._save(state)
        return self.view()
