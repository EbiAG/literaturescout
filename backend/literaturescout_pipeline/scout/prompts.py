"""
The scout's scoring prompt, for a model that gets the papers in the prompt
and answers JSON.

Nothing here belongs to one field: the research profile comes from the
user's interests (`rubric_from_themes`) or their own rubric, and the tags
the model is asked to prefer from the tags in their own past digests
(`digest_tags`).
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from ..tag_style import topic_tag

GENERIC_RUBRIC = """\
Score every paper 1-10 on how well it matches the researcher's interests.
No interests have been written down yet: score on general scientific interest, and lean toward \
recall.
"""
DEFAULT_RUBRIC = GENERIC_RUBRIC  # used when a caller passes no rubric


def rubric_from_themes(themes) -> str:
    """The scoring rubric built from the interest statements,
    so the ranking and the model read the same profile. `themes` are Theme
    objects or dicts with `name` and `text`; weights are ignored here.
    Without any theme the generic rubric is returned."""
    rows = []
    for t in themes or []:
        name = (getattr(t, "name", None) or (t.get("name") if isinstance(t, dict) else None) or "").strip()
        text = (getattr(t, "text", None) or (t.get("text") if isinstance(t, dict) else None) or "").strip()
        if not text and not name:
            continue
        rows.append(f"{len(rows) + 1}. **{name or 'Interest'}**: {text or name}")
    if not rows:
        return GENERIC_RUBRIC
    return "Score every paper 1-10 on how well it matches this research profile:\n" + "\n".join(rows) + "\n"


SYSTEM = """\
You are "LiteratureScout", a research librarian with broad expertise across the sciences. You \
read candidate papers and score each one against a researcher's profile. You answer only with \
JSON that follows the schema you are given."""

INSTRUCTIONS = """\
Below are {n} candidate papers, numbered. They have ALREADY been prefiltered by an embedding \
model, so treat them as a pre-screened shortlist, not raw noise. Each has a title, journal, and \
abstract; judge each paper on its abstract.

Papers marked "(title only: no abstract available)" had no abstract from any source. Judge them \
from the title alone and lean toward inclusion when the title is plausibly on-topic; never invent \
an abstract.

**Screening criteria.**
{criteria}
Because the list is already relevance-prefiltered, lean toward recall: when torn between two \
scores, choose the higher one.

Scores: 7-10 = keep (shortlist), 5-6 = maybe (borderline), 1-4 = drop.

**For every paper** return one object with these four fields:
- "id": the paper's number as given in square brackets;
- "score": an integer from 1 to 10;
- "tags": 2 or 3 broad topic tags, lowercase and hyphenated (division-of-labour), British spelling, \
without the # sign. Prefer these: {tag_list}. Add another tag in the same style only when none of \
them fits. Never use words from the title as tags.
- "relevance": your own sentences about THIS paper. Shortlist (7-10): one or two sentences on \
specifically why it matches the profile. Borderline (5-6): two or three sentences on what is \
promising and what held it back. Drop (1-4): one short sentence on why it is off-topic.

Example of one object, for an invented paper and an invented profile on sleep and memory (write \
your own sentences about each real paper; never copy its title or abstract into "relevance"):
{{"id": 3, "score": 8, "tags": ["sleep", "memory-consolidation", "hippocampus"], "relevance": "It \
tests whether replay during deep sleep predicts next-day recall, a direct test of how sleep \
consolidates memory. The recordings in freely moving animals are a methodological plus."}}

Return every id exactly once, in a JSON object {{"papers": [...]}}. Do not add text outside the JSON.

{papers}"""

# Phrases from example answers (this one, and the one in texts saved before 2026-11-22); a
# "relevance" containing one was copied from the example.
EXAMPLE_MARKERS = ("replay during deep sleep predicts next-day recall", "recruit nestmates to competing nest sites")

NO_TAGS_YET = "none yet, so choose short, general tags that later papers can share"
NOT_TOPICS = {"TitleOnly", "Unsorted", "Unscored"}  # marks a digest adds, not topics


def tag_list_text(tags: list[str] | None) -> str:
    """What fills `{tag_list}`: the tags to prefer, or words saying there are none yet."""
    return ", ".join(tags) if tags else NO_TAGS_YET


def digest_tags(digests_dir: Path | str | None, limit: int = 40, files: int = 60) -> list[str]:
    """The tags used most in the latest `files` digests, most used first, in the
    app's tag style (older digests' CamelCase tags read as the same tags). The
    model is asked to reuse them, so a day's tags match earlier days'. Empty
    before the first digest."""
    folder = Path(digests_dir) if digests_dir else None
    if folder is None or not folder.is_dir():
        return []
    counts: Counter[str] = Counter()
    for path in sorted(folder.glob("Daily_Digest_*.md"), reverse=True)[:files]:
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for line in re.findall(r"^- \*\*Tags\*\*: (.+)$", text, re.M):
            counts.update(topic_tag(t) for t in re.findall(r"#([A-Za-z0-9][A-Za-z0-9-]*)", line) if t not in NOT_TOPICS)
    return [t for t, _n in counts.most_common(limit)]

PAPER_BLOCK = """\
[{id}] {title}
Journal: {journal}
Abstract: {abstract}
"""

TITLE_ONLY_TEXT = "(title only: no abstract available)"

# Strict schema: every property required, no extras (Anthropic's compatibility
# endpoint and OpenAI both insist on that; Ollama and LM Studio accept it).
SCORING_SCHEMA: dict = {
    "title": "scout_scores",
    "type": "object",
    "properties": {
        "papers": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "score": {"type": "integer", "minimum": 1, "maximum": 10},
                    "tags": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4},
                    "relevance": {"type": "string"},
                },
                "required": ["id", "score", "tags", "relevance"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["papers"],
    "additionalProperties": False,
}

TEST_PROMPT = "Reply with the single word OK."
