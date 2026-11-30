"""
Tag hygiene (contracts/tags.md): the topics vocabulary across the
paper notes, suggestions for topics that are probably the same, and the
three bulk operations (rename, merge, remove) with a short undo.

Only the model's topics (`topics:` in the frontmatter) are read and written;
Zotero tags stay in Zotero. Every write goes note by note through
`note_edit.set_topics` with the mtime the caller saw, so a note changed on
disk meanwhile is skipped and named, never overwritten.

Suggestions are rules, no model: two topics are "probably the same" when
their keys collide (separators, British/American spelling, plurals) or when
the keys of two long topics differ by one edit.
"""

from __future__ import annotations

import json
import logging
import re
import uuid
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from pathlib import Path

from pydantic import BaseModel

from literaturescout_pipeline.tag_style import british_tag

from .note_edit import EditConflict, EditRefused, norm_topic, read_note, set_topics, write_note
from .notes_index import NoteMeta, NotesIndex

log = logging.getLogger(__name__)

UNDO_KEEP = 10  # the last ten operations, not a journal
NEAR_MIN_LEN = 8  # one-edit matches only on topics at least this long
CO_TAGS = 3


# ---- models ------------------------------------------------------------------
class TagRow(BaseModel):
    tag: str
    notes: int
    last_used: str | None  # the newest note's `created`
    co: list[str]  # top co-occurring topics
    similar: list[str]  # the other members of its suggestion group, if any


class Suggestion(BaseModel):
    tags: list[str]  # most used first; the first is the proposed survivor
    counts: list[int]
    reason: str  # separator | spelling | plural | near


class UndoEntry(BaseModel):
    id: str
    when: str
    op: str
    from_tag: str
    to_tag: str | None
    notes: int


class TagsResponse(BaseModel):
    rows: list[TagRow]
    totals: dict[str, int]  # topics, notes, with_topics, once, three_plus, suggestions
    suggestions: list[Suggestion]
    undo: list[UndoEntry]
    editable: bool


class GraphNode(BaseModel):
    tag: str
    notes: int
    last_used: str | None
    stems: list[str]  # the notes carrying it


class GraphLink(BaseModel):
    a: str
    b: str
    shared: int  # notes carrying both


class GraphNote(BaseModel):
    stem: str
    title: str | None
    authors_short: str
    year: int | None
    publisher: str | None


class GraphResponse(BaseModel):
    nodes: list[GraphNode]  # most used first
    links: list[GraphLink]
    notes: dict[str, GraphNote]  # every stem a node lists
    min_notes: int
    min_shared: int
    totals: dict[str, int]  # topics, drawn, unlinked (used enough, share nothing), below (used less than min_notes)


class NoteRef(BaseModel):
    stem: str
    title: str | None
    mtime: float


class PreviewResponse(BaseModel):
    op: str
    from_tag: str
    to_tag: str | None
    merge: bool  # rename into a name that exists already
    notes: list[NoteRef]


class ApplyResult(BaseModel):
    changed: list[str]
    skipped: list[dict[str, str]]  # {stem, reason}
    undo_id: str | None


# ---- the vocabulary ----------------------------------------------------------
def _topic_notes(notes: list[NoteMeta]) -> list[NoteMeta]:
    return [m for m in notes if m.summary and m.topics]


def vocabulary(notes: list[NoteMeta]) -> tuple[Counter, dict[str, str | None], dict[str, Counter]]:
    """(count per topic, newest `created` per topic, co-occurrence per topic)."""
    counts: Counter = Counter()
    last: dict[str, str | None] = {}
    co: dict[str, Counter] = defaultdict(Counter)
    for m in _topic_notes(notes):
        topics = list(dict.fromkeys(m.topics))
        for t in topics:
            counts[t] += 1
            if m.created and (last.get(t) is None or m.created > (last[t] or "")):
                last[t] = m.created
            last.setdefault(t, None)
        for a, b in combinations(topics, 2):
            co[a][b] += 1
            co[b][a] += 1
    return counts, last, co


# ---- suggestions -------------------------------------------------------------
_SPELLING = (
    (re.compile(r"our$"), "or"),  # behaviour, colour, labour, harbour
    (re.compile(r"isation$"), "ization"),
    (re.compile(r"ise$"), "ize"),
    (re.compile(r"yse$"), "yze"),
    (re.compile(r"^oe"), "e"),  # oestrogen
    (re.compile(r"ae"), "e"),  # haemolymph, larvae -> larve (both sides change the same way)
)


def _word_key(w: str, spelling: bool, plural: bool) -> str:
    if spelling and len(w) >= 5:
        for rx, rep in _SPELLING:
            w = rx.sub(rep, w)
    if plural and len(w) >= 4 and not w.endswith("ss"):
        if w.endswith("ies"):
            w = w[:-3] + "y"
        elif w.endswith("es") and w[-3] in "sxz":
            w = w[:-2]
        elif w.endswith("s"):
            w = w[:-1]
    return w


def topic_key(tag: str, spelling: bool = True, plural: bool = True) -> str:
    """The form two topics are compared in: lower-case, one separator, American
    spelling, singular words."""
    words = [w for w in re.split(r"[\s_\-]+", tag.strip().lower()) if w]
    return "-".join(_word_key(w, spelling, plural) for w in words)


def _one_edit_apart(a: str, b: str) -> bool:
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b, strict=True)) == 1
    s, t = (a, b) if len(a) < len(b) else (b, a)  # s shorter by one
    i = 0
    while i < len(s) and s[i] == t[i]:
        i += 1
    return s[i:] == t[i + 1 :]


def suggestions(counts: Counter) -> list[Suggestion]:
    """Groups of topics that are probably the same, most used first. Spelling pairs keep the
    British name (tag_style); a tag spelled only the American way is paired with its British
    name, which no note has yet, so the merge is a rename."""
    counts = Counter(counts)
    for t in list(counts):
        uk = british_tag(t)
        if uk != t and norm_topic(t) == t and uk not in counts:
            counts[uk] = 0
    tags = sorted(counts, key=lambda t: (-counts[t], t))
    parent = {t: t for t in tags}
    reasons: dict[str, str] = {}

    def find(t):
        while parent[t] != t:
            parent[t] = parent[parent[t]]
            t = parent[t]
        return t

    def union(a, b, reason):
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        parent[rb] = ra
        reasons.setdefault(ra, reason)
        reasons.setdefault(rb, reason)

    # a tag and its British spelling (tag_style knows more words than the key's endings)
    for t in tags:
        uk = british_tag(t)
        if norm_topic(t) == t and uk != t and uk in parent:
            union(uk, t, "spelling")
    # key collisions, from the gentlest rule to the strongest so the reason is the gentlest that applies
    for reason, kw in (("separator", {"spelling": False, "plural": False}), ("spelling", {"spelling": True, "plural": False}), ("plural", {"spelling": True, "plural": True})):
        by_key: dict[str, list[str]] = defaultdict(list)
        for t in tags:
            by_key[topic_key(t, **kw)].append(t)
        for group in by_key.values():
            for other in group[1:]:
                union(group[0], other, reason)
    # one edit apart on long topics (the longer of the two at least NEAR_MIN_LEN)
    keyed = [(t, topic_key(t)) for t in tags if len(topic_key(t)) >= NEAR_MIN_LEN - 1]
    for (a, ka), (b, kb) in combinations(keyed, 2):
        if ka != kb and max(len(ka), len(kb)) >= NEAR_MIN_LEN and _one_edit_apart(ka, kb):
            union(a, b, "near")

    groups: dict[str, list[str]] = defaultdict(list)
    for t in tags:
        groups[find(t)].append(t)
    out = []
    for root, members in groups.items():
        if len(members) < 2:
            continue
        # the survivor: a name the topic editor would keep as it is (lower-case, hyphens), then the most used
        members.sort(key=lambda t: (norm_topic(t) != t, british_tag(t) != t, -counts[t], t))
        out.append(Suggestion(tags=members, counts=[counts[t] for t in members], reason=reasons.get(root, "near")))
    out.sort(key=lambda s: (-sum(s.counts), s.tags[0]))
    return out


# ---- the service -------------------------------------------------------------
class TagService:
    def __init__(self, notes: NotesIndex, notes_dir: Path, state_file: Path, editable: bool):
        self.notes = notes
        self.notes_dir = notes_dir
        self.state_file = state_file
        self.editable = editable

    # -- read --
    def overview(self) -> TagsResponse:
        notes = self.notes.all()
        counts, last, co = vocabulary(notes)
        sugg = suggestions(counts)
        similar = {t: [o for o in s.tags if o != t] for s in sugg for t in s.tags}
        rows = [
            TagRow(tag=t, notes=counts[t], last_used=last.get(t), co=[o for o, _ in co[t].most_common(CO_TAGS)], similar=similar.get(t, []))
            for t in sorted(counts, key=lambda t: (-counts[t], t))
        ]
        with_topics = len(_topic_notes(notes))
        totals = {
            "topics": len(counts),
            "notes": len([m for m in notes if m.summary]),
            "with_topics": with_topics,
            "once": sum(1 for c in counts.values() if c == 1),
            "three_plus": sum(1 for c in counts.values() if c >= 3),
            "suggestions": len(sugg),
        }
        return TagsResponse(rows=rows, totals=totals, suggestions=sugg, undo=self.undo_entries(), editable=self.editable)

    def graph(self, min_notes: int = 3, min_shared: int = 2) -> GraphResponse:
        """The co-occurrence graph (the Graph view): topics on at least
        `min_notes` notes, linked when they share at least `min_shared` notes. A
        topic that qualifies but shares nothing is counted, not drawn."""
        min_notes, min_shared = max(1, min_notes), max(1, min_shared)
        notes = _topic_notes(self.notes.all())
        counts, last, co = vocabulary(notes)
        cand = {t for t, c in counts.items() if c >= min_notes}
        links = [GraphLink(a=a, b=b, shared=n) for a in sorted(cand) for b, n in co[a].items() if b in cand and a < b and n >= min_shared]
        linked = {link.a for link in links} | {link.b for link in links}
        stems: dict[str, list[str]] = defaultdict(list)
        for m in notes:
            for t in dict.fromkeys(m.topics):
                if t in linked:
                    stems[t].append(m.stem)
        nodes = [GraphNode(tag=t, notes=counts[t], last_used=last.get(t), stems=stems[t]) for t in sorted(linked, key=lambda t: (-counts[t], t))]
        used = {s for n in nodes for s in n.stems}
        gnotes = {m.stem: GraphNote(stem=m.stem, title=m.title, authors_short=m.authors_short, year=m.year, publisher=m.publisher) for m in notes if m.stem in used}
        totals = {"topics": len(counts), "drawn": len(nodes), "unlinked": len(cand) - len(linked), "below": len(counts) - len(cand)}
        return GraphResponse(nodes=nodes, links=links, notes=gnotes, min_notes=min_notes, min_shared=min_shared, totals=totals)

    # -- operations --
    def _check(self, op: str, from_tag: str, to_tag: str | None) -> tuple[str, str | None]:
        """`from_tag` is matched exactly as it stands in the notes (an older note may carry
        `Temnothorax`); `to_tag` is normalised like the paper page's editor, so renaming
        `Temnothorax` to `temnothorax` is a real change."""
        if op not in ("rename", "remove"):
            raise EditRefused(f"unknown operation {op!r}")
        src = (from_tag or "").strip()
        if not src:
            raise EditRefused("no tag given")
        dst = norm_topic(to_tag or "") if op == "rename" else None
        if op == "rename" and not dst:
            raise EditRefused("Enter a new name.")
        if op == "rename" and dst == src:
            raise EditRefused("The new name is the same as the old one.")
        return src, dst

    def _new_topics(self, topics: list[str], src: str, dst: str | None) -> list[str] | None:
        """The note's topics after the operation, or None when it has nothing to change."""
        if src not in topics:
            return None
        out = []
        for t in topics:
            t2 = dst if t == src else t
            if t2 is not None and t2 not in out:
                out.append(t2)
        return out

    def preview(self, op: str, from_tag: str, to_tag: str | None) -> PreviewResponse:
        src, dst = self._check(op, from_tag, to_tag)
        counts, _, _ = vocabulary(self.notes.all())
        refs = [NoteRef(stem=m.stem, title=m.title, mtime=m.modified) for m in _topic_notes(self.notes.all()) if src in m.topics]
        return PreviewResponse(op=op, from_tag=src, to_tag=dst, merge=bool(dst) and dst in counts, notes=refs)

    def apply(self, op: str, from_tag: str, to_tag: str | None, seen: dict[str, float]) -> ApplyResult:
        """`seen`: stem -> the mtime the preview showed; a note whose file moved on
        is skipped. Notes not in `seen` are skipped too (the preview is the contract)."""
        if not self.editable:
            raise EditRefused("Editing notes is off: switch it on in Settings → Notes folder.")
        src, dst = self._check(op, from_tag, to_tag)
        changed, skipped, undo_notes = [], [], []
        for m in _topic_notes(self.notes.all()):
            if src not in m.topics:
                continue
            if m.stem not in seen:
                skipped.append({"stem": m.stem, "reason": "not in the preview"})
                continue
            path = self.notes_dir / f"{m.stem}.md"
            try:
                text, nl, mtime = read_note(path)
                if abs(mtime - seen[m.stem]) > 1e-6:
                    raise EditConflict("changed on disk since the preview")
                before = list(dict.fromkeys(m.topics))  # as written; set_topics normalises on the way out
                new = self._new_topics(before, src, dst)
                if new is None:
                    continue
                after_mtime = write_note(path, set_topics(text, new), nl, mtime)
            except (OSError, EditConflict, EditRefused) as e:
                skipped.append({"stem": m.stem, "reason": str(e)})
                continue
            changed.append(m.stem)
            undo_notes.append({"stem": m.stem, "topics_before": before, "mtime_after": after_mtime})
        undo_id = self._record(op, src, dst, undo_notes) if undo_notes else None
        log.info("tags %s %s -> %s: %d note(s) changed, %d skipped", op, src, dst, len(changed), len(skipped))
        return ApplyResult(changed=changed, skipped=skipped, undo_id=undo_id)

    # -- undo --
    def _load(self) -> list[dict]:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            return list(data.get("edits", [])) if isinstance(data, dict) else []
        except (OSError, ValueError):
            return []

    def _save(self, edits: list[dict]) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"schema": 1, "edits": edits[-UNDO_KEEP:]}, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.state_file)

    def _record(self, op: str, src: str, dst: str | None, notes: list[dict]) -> str:
        edits = self._load()
        entry = {"id": uuid.uuid4().hex[:12], "when": datetime.now().isoformat(timespec="seconds"), "op": op, "from": src, "to": dst, "notes": notes}
        edits.append(entry)
        self._save(edits)
        return entry["id"]

    def undo_entries(self) -> list[UndoEntry]:
        return [UndoEntry(id=e["id"], when=e["when"], op=e["op"], from_tag=e["from"], to_tag=e.get("to"), notes=len(e.get("notes", []))) for e in reversed(self._load())]

    def undo(self, edit_id: str) -> ApplyResult:
        """Put the notes of one operation back to their topics before it. A note
        written since (by a later operation, the pipeline or Obsidian) is skipped,
        so operations undo cleanly in reverse order; after a note is restored the
        previous operation on it becomes undoable again."""
        if not self.editable:
            raise EditRefused("Editing notes is off: switch it on in Settings → Notes folder.")
        edits = self._load()
        pos = next((i for i, e in enumerate(edits) if e["id"] == edit_id), None)
        if pos is None:
            raise EditRefused("That change can no longer be undone.")
        entry = edits[pos]
        changed, skipped = [], []
        for n in entry.get("notes", []):
            path = self.notes_dir / f"{n['stem']}.md"
            try:
                text, nl, mtime = read_note(path)
                if abs(mtime - float(n["mtime_after"])) > 1e-6:
                    raise EditConflict("changed since this edit")
                restored = write_note(path, set_topics(text, list(n["topics_before"])), nl, mtime)
            except (OSError, EditConflict, EditRefused) as e:
                skipped.append({"stem": n["stem"], "reason": str(e)})
                continue
            changed.append(n["stem"])
            # the note is now as the previous operation on it left it: let that one undo too
            for older in reversed(edits[:pos]):
                hit = next((x for x in older.get("notes", []) if x["stem"] == n["stem"]), None)
                if hit:
                    hit["mtime_after"] = restored
                    break
        # restored notes leave the entry; it stays while a skipped note could still be restored later
        entry["notes"] = [n for n in entry.get("notes", []) if n["stem"] not in changed]
        self._save([e for e in edits if e["id"] != edit_id or e["notes"]])
        log.info("tags undo %s: %d note(s) restored, %d skipped", edit_id, len(changed), len(skipped))
        return ApplyResult(changed=changed, skipped=skipped, undo_id=None)
