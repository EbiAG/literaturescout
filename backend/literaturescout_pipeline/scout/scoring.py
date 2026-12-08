"""
Score a batch of candidate papers with the configured model
(contracts/llm.md).

Input: the papers the fetch writes to `daily_batch.json`
(title, journal, doi, link, abstract, abstract_status; an embed_score may be
present but is never shown to the model).
Output: one `Scored` per paper with the model's score, tags and sentence,
or the paper in `unscored` when the model's answer for it could not be read
after a retry alone. Buckets: keep >= 7,
maybe 5-6, drop below. Nothing here raises for a bad answer; only an
unreachable model (`LLMUnavailable`) stops the run.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from ..llm.base import LLM, LLMBadResponse, LLMError, LLMTimeout, LLMUnavailable
from ..llm.jsonrepair import JSONRepairError, parse_json
from ..tag_style import topic_tag
from . import prompts

KEEP_MIN = 7
MAYBE_MIN = 5
MAX_BATCH = 25  # papers per call even with a huge window: answers degrade past this
MIN_BATCH = 1
CHARS_PER_TOKEN = 4  # rough, deliberately pessimistic for English prose
ANSWER_TOKENS_PER_PAPER = 120  # the model's JSON per paper, reserved out of the window
# The longest answer a call may give: about 80 tokens per paper is usual, so this is room for four
# times that. A model that runs on (2026-12-04: one batch generated for 10 minutes) stops in about
# a minute and a half on a GPU instead, and the papers its cut-off answer misses are asked again alone.
ANSWER_CAP_PER_PAPER = 300
ANSWER_CAP_BASE = 500

Log = Callable[[str], None]


@dataclass
class Scored:
    paper: dict
    score: int
    tags: list[str]
    relevance: str

    @property
    def bucket(self) -> str:
        return "keep" if self.score >= KEEP_MIN else "maybe" if self.score >= MAYBE_MIN else "drop"

    @property
    def title_only(self) -> bool:
        return self.paper.get("abstract_status") == "title-only" or not (self.paper.get("abstract") or "").strip()


@dataclass
class ScoreRun:
    scored: list[Scored] = field(default_factory=list)
    unscored: list[dict] = field(default_factory=list)
    calls: int = 0
    batches: int = 0
    retries: int = 0
    timeouts: int = 0  # calls that hit the time limit
    splits: int = 0  # batches retried as two halves after a time-out
    seconds: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    json_enforced: str = ""
    errors: list[str] = field(default_factory=list)

    def bucket(self, name: str) -> list[Scored]:
        rows = [s for s in self.scored if s.bucket == name]
        rows.sort(key=lambda s: -s.score)
        return rows

    @property
    def counts(self) -> dict[str, int]:
        return {
            "candidates": len(self.scored) + len(self.unscored),
            "keep": len(self.bucket("keep")),
            "maybe": len(self.bucket("maybe")),
            "drop": len(self.bucket("drop")),
            "unscored": len(self.unscored),
        }


# ----------------------------------------------------------------- public --
def score_papers(
    llm: LLM,
    papers: list[dict],
    rubric: str = prompts.DEFAULT_RUBRIC,
    context_tokens: int = 32000,
    log: Log = lambda s: None,
    max_batch: int = MAX_BATCH,
    instructions: str | None = None,  # a user's own template (Settings → Language model → Prompts); None = prompts.INSTRUCTIONS
    tags: list[str] | None = None,  # the tags to prefer (prompts.digest_tags: the user's own past digests)
) -> ScoreRun:
    run = ScoreRun()
    if not papers:
        return run
    instructions = fill_tags(instructions, tags)
    batches = make_batches(papers, rubric, context_tokens, max_batch, instructions)
    run.batches = len(batches)
    log(f"scoring {len(papers)} papers in {len(batches)} batch(es) with {llm.label}")
    for bi, batch in enumerate(batches, 1):
        _score_batch(llm, batch, rubric, run, log, f"batch {bi}/{len(batches)}", split=True, instructions=instructions)
    c = run.counts
    log(
        f"done: {c['keep']} keep, {c['maybe']} maybe, {c['drop']} drop, {c['unscored']} unscored; "
        f"{run.calls} call(s), {run.seconds:.0f}s"
    )
    return run


def _score_batch(llm: LLM, batch: list[dict], rubric: str, run: ScoreRun, log: Log, what: str, split: bool, instructions: str | None = None) -> None:
    """One batch. A time-out (a model pushed onto the CPU by a busy GPU)
    is retried once as two halves; a half that times out again leaves its papers
    unscored rather than starting one call per paper, which with a slow model
    would take the whole night. Answers that are merely missing are still
    retried one paper at a time."""
    try:
        answers = _ask(llm, batch, rubric, run, log, what, instructions)
    except LLMTimeout as e:
        if split and len(batch) > 1:
            half = len(batch) // 2
            run.splits += 1
            log(f"{what}: {e}; retrying as two halves of {half} and {len(batch) - half} paper(s)")
            _score_batch(llm, batch[:half], rubric, run, log, f"{what}a", split=False, instructions=instructions)
            _score_batch(llm, batch[half:], rubric, run, log, f"{what}b", split=False, instructions=instructions)
        else:
            log(f"{what}: {e}; {len(batch)} paper(s) left unscored")
            run.unscored.extend(batch)
        return
    missing = [p for i, p in enumerate(batch) if i not in answers]
    for i, p in enumerate(batch):
        if i in answers:
            run.scored.append(_to_scored(p, answers[i]))
    # retry each unanswered paper alone, once
    for p in missing:
        run.retries += 1
        try:
            single = _ask(llm, [p], rubric, run, log, f"retry '{_short_title(p)}'", instructions)
        except LLMTimeout as e:
            log(f"retry '{_short_title(p)}': {e}")
            single = {}
        if 0 in single:
            run.scored.append(_to_scored(p, single[0]))
        else:
            run.unscored.append(p)
            log(f"unscored: {_short_title(p)}")


def fill_tags(instructions: str | None, tags: list[str] | None) -> str:
    """The template with `{tag_list}` filled in, so every batch and retry asks for the same tags."""
    return (instructions or prompts.INSTRUCTIONS).replace("{tag_list}", prompts.tag_list_text(tags))


def make_batches(papers: list[dict], rubric: str, context_tokens: int, max_batch: int = MAX_BATCH, instructions: str | None = None) -> list[list[dict]]:
    """Split so that instructions + papers + the expected answer fit the window."""
    fixed = _tokens(prompts.SYSTEM) + _tokens((instructions or prompts.INSTRUCTIONS).format(n=0, criteria=rubric, rubric=rubric, papers="", tag_list=prompts.tag_list_text(None)))
    budget = max(int(context_tokens * 0.85) - fixed, 500)
    batches: list[list[dict]] = []
    cur: list[dict] = []
    used = 0
    for p in papers:
        cost = _tokens(_paper_block(0, p)) + ANSWER_TOKENS_PER_PAPER
        if cur and (used + cost > budget or len(cur) >= max_batch):
            batches.append(cur)
            cur, used = [], 0
        cur.append(p)
        used += cost
    if cur:
        batches.append(cur)
    return batches


def build_prompt(batch: list[dict], rubric: str, instructions: str | None = None, tags: list[str] | None = None) -> str:
    blocks = "\n".join(_paper_block(i + 1, p) for i, p in enumerate(batch))
    # {criteria}: the screening criteria; {rubric} is its name in texts saved before 2026-11-29
    return (instructions or prompts.INSTRUCTIONS).format(n=len(batch), criteria=rubric, rubric=rubric, papers=blocks, tag_list=prompts.tag_list_text(tags))


# ---------------------------------------------------------------- private --
def _ask(llm: LLM, batch: list[dict], rubric: str, run: ScoreRun, log: Log, what: str, instructions: str | None = None) -> dict[int, dict]:
    """One model call; returns {index in batch: answer dict} for the ids that came back valid."""
    prompt = build_prompt(batch, rubric, instructions)
    t0 = time.monotonic()
    try:
        reply = llm.complete(prompts.SYSTEM, prompt, prompts.SCORING_SCHEMA, max_tokens=answer_cap(len(batch)))
    except LLMUnavailable:
        raise
    except LLMTimeout as e:
        run.calls += 1
        run.timeouts += 1
        run.seconds += time.monotonic() - t0  # the wait counts: "done: ... 3 call(s), 1800s", not 0s
        run.errors.append(f"{what}: {e}")
        raise
    except LLMError as e:
        run.errors.append(f"{what}: {e}")
        log(f"{what}: {e}")
        run.calls += 1
        run.seconds += time.monotonic() - t0
        return {}
    run.calls += 1
    run.seconds += reply.seconds
    run.prompt_tokens += reply.prompt_tokens or 0
    run.completion_tokens += reply.completion_tokens or 0
    run.json_enforced = run.json_enforced or reply.json_enforced
    if _cut_off(reply):
        log(f"{what}: the answer reached the limit of {answer_cap(len(batch))} tokens and was cut off")
    try:
        data = parse_json(reply.text, (dict, list))
    except JSONRepairError as e:
        run.errors.append(f"{what}: {e}")
        log(f"{what}: answer was not JSON ({str(e)[:80]})")
        return {}
    rows = data.get("papers") if isinstance(data, dict) else data
    if isinstance(data, dict) and rows is None and {"id", "score"} <= set(data):
        rows = [data]  # a single object for a single paper
    out: dict[int, dict] = {}
    for row in rows if isinstance(rows, list) else []:
        a = _clean_answer(row)
        if a is None:
            continue
        idx = a["id"] - 1
        if 0 <= idx < len(batch) and idx not in out:
            out[idx] = a
    if len(out) < len(batch):
        log(f"{what}: {len(out)}/{len(batch)} answered")
    return out


def answer_cap(n_papers: int) -> int:
    """The longest answer for a call with this many papers (max_tokens)."""
    return ANSWER_CAP_BASE + ANSWER_CAP_PER_PAPER * n_papers


def _cut_off(reply) -> bool:
    """The server stopped the answer at max_tokens (OpenAI-style finish_reason "length")."""
    try:
        return reply.raw["choices"][0].get("finish_reason") == "length"
    except (TypeError, KeyError, IndexError, AttributeError):
        return False


def _clean_answer(row) -> dict | None:
    if not isinstance(row, dict):
        return None
    try:
        pid = int(str(row.get("id", "")).strip().strip("[]"))
        score = round(float(row.get("score")))
    except (TypeError, ValueError):
        return None
    score = min(max(score, 1), 10)
    tags = row.get("tags") or []
    if isinstance(tags, str):
        tags = re.split(r"[,\s]+", tags)
    tags = [_clean_tag(t) for t in tags if isinstance(t, str)]
    tags = [t for t in tags if t and len(t) <= 40][:4]  # a whole title is not a tag
    relevance = " ".join(str(row.get("relevance") or "").split())
    return {"id": pid, "score": score, "tags": tags, "relevance": relevance}


def _clean_tag(t: str) -> str:
    """A tag in the app's one style (tag_style), whatever the model wrote or a custom prompt asked for."""
    return topic_tag(t)


def _to_scored(p: dict, a: dict) -> Scored:
    return Scored(paper=p, score=a["score"], tags=a["tags"], relevance=_own_words(a["relevance"], p))


def _own_words(relevance: str, p: dict) -> str:
    """Small models paste the title or the abstract instead of a reason.
    Strip a leading title; if what is left is the abstract, say so plainly."""
    title = " ".join((p.get("title") or "").split())
    rel = relevance.strip()
    if title and rel.lower().startswith(title.lower()):
        rel = rel[len(title) :].lstrip(" .:;-").strip()
    abstract = " ".join((p.get("abstract") or "").split())
    if rel and abstract and (abstract.lower().startswith(rel[:60].lower()) or rel.lower().startswith(abstract[:60].lower())):
        return "(the model repeated the abstract instead of giving a reason)"
    if any(m in rel.lower() for m in prompts.EXAMPLE_MARKERS):
        return "(the model repeated the example instead of giving a reason)"
    return rel or "(the model gave no reason)"


def _paper_block(i: int, p: dict) -> str:
    abstract = " ".join((p.get("abstract") or "").split())
    if p.get("abstract_status") == "title-only" or not abstract:
        abstract = prompts.TITLE_ONLY_TEXT
    # the embed score is deliberately NOT shown: the two stages stay independent
    return prompts.PAPER_BLOCK.format(
        id=i,
        title=" ".join((p.get("title") or "Untitled").split()),
        journal=p.get("journal") or "unknown",
        abstract=abstract,
    )


def _tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN + 1


def _short_title(p: dict) -> str:
    t = p.get("title") or "untitled"
    return t if len(t) <= 60 else t[:57] + "..."


__all__ = ["LLMBadResponse", "ScoreRun", "Scored", "build_prompt", "make_batches", "score_papers"]
