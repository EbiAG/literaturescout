"""
The paper-note prompt as a JSON schema.

The paper text is in the prompt, the model answers one JSON object with a
field per section, and `render.py` turns it into the note template, so a
weak answer loses one section rather than the file and every model produces
the same layout. Change the section rules with care: where the wording
carries the judgement, it is deliberate.
"""

from __future__ import annotations

SYSTEM = """\
You write literature notes for a researcher{interests}. You work only from the paper you are \
given: no web search, no outside literature to judge it. You answer only with JSON that follows \
the schema you are given."""


def system_for(interests: list[str] | None = None) -> str:
    """The opening line, naming the researcher's interests (Settings → Interests) when there are any."""
    names = [n.strip() for n in interests or [] if n and n.strip()]
    return SYSTEM.format(interests=f" whose interests are: {'; '.join(names)}" if names else "")

INSTRUCTIONS = """\
Write the note for the paper below. Read all of it before answering: main text, figure and \
table legends, and the reference list if present. Zotero metadata (may be empty):

{metadata}

The note has two parts.

Part 1, "What the paper reports", is a faithful record of the paper. Paraphrase the authors \
and attribute their conclusions ("The authors conclude..."). Add no judgement: no words like \
rigorous, robust, convincing, elegant, weak or limited. Report numbers as the paper gives them, \
with n and statistics in parentheses after the finding. Part 1 is read at a glance: respect the \
length limits.

Part 2, "Critical assessment", is a science check of that record: can the methods answer the \
aims, do the results follow from the methods, do the inferences follow from the results. Every \
point rests on what the paper says, shows or omits, and names the exact place (section, figure, \
table, model). General methodological knowledge may be used. Do not judge novelty, importance, \
writing quality, figure design, typos, data availability or journal fit, and do not recompute \
anything.

Fields:
- "tags": 4 to 5 scientific concept tags, lowercase and hyphenated (working-memory, \
gene-regulation). No author names, years, journals or filler like "research". Reuse a \
Zotero tag from the metadata when it fits. British spelling. Topics already used in this \
researcher's notes, most used first with the number of notes: {topics}. Reuse one of these \
whenever it fits, spelled exactly as listed; coin a new tag in the same style only when none fits.
- "meta": fill ONLY when the Zotero metadata above is empty, from the paper's first page; \
otherwise leave every field empty.
- "key_takeaways": 3 or 4 one-line bullets: the question, system and approach; the authors' main \
claim; their second claim; optionally a third. Faithful, no evaluation.
- "synthesis": the authors' conclusions and how they connect, attributed to them. At most 120 words.
- "hypothesis": the stated aims, hypotheses and the gap they address. At most 60 words.
- "foundational_evidence": the prior work or logic the authors use to justify the hypothesis. \
At most 60 words.
- "results": at most 6 findings, each a short label and one line with effect size, n and \
statistic as reported; group related results into one entry. "source" is "text" when a sentence \
of the main text reports the finding, "table" or "figure" when only a table or figure does, \
"none" when the paper does not state it directly. With "text", "quote" is the sentence that \
reports it, copied exactly as printed: one or two consecutive sentences of the main text, no \
ellipses, no paraphrase. A script finds the quote in the PDF and shows it under the finding. \
"page" is the number in its [page N] marker. Otherwise "quote" is "" and "page" is 0.
- "methods": "species_model" (the study system: species, model organism, cells, samples, \
dataset or model), "sample_size" (in the units reported: individuals, groups, samples, runs), \
"setup", "observation_type" (how the data were collected: by hand, recorded, automated, by an \
instrument, simulated, other), "sampling_effort" (total duration, frequency or extent), and "summary": the design as one prose paragraph of at most 200 \
words: treatments, controls, measurements and analyses. For a model or theory paper the details \
describe the model (type, agents or units, key parameters, simulation effort); for a review, \
species_model is "Not applicable (review)" plus the scope.
- "methods_assessment": "implicit_aims" (an aim the design assumes but does not state; empty if \
none), "items" (one per major method or design choice: which aim it serves and whether it can \
answer it, assumptions and whether the data meet them, missing controls and confounds, unit of \
replication and pseudoreplication; about 10 items at most), "statistics" (suitability of tests \
or models, random effects, multiple comparisons, smaller analytical points, in one entry), \
"sound" (what is well designed, one or two lines), "verdict" (one sentence: can the methods \
answer the aims?).
- "results_against_methods": mismatches between methods and results or between text, tables and \
figures (direction, size, n, which model or panel); displayed results, especially null or \
contradictory ones, that the text skips. An empty list means none were found. For a review: one \
entry "Not applicable (review)."
- "inferences": one entry per major claim in the abstract, results and discussion: "claim" \
(short), "rests_on" (Fig. X / Table Y / section), "verdict" one of justified, overstated, \
unsupported, contradicted, "reasoning" (one line), and "quote" and "page": the sentence where \
the authors make the claim, copied exactly in the same way, or "" and 0 when the authors do not \
state it themselves. Watch for causal claims from \
correlational designs, generalisation beyond the species or conditions tested, mechanisms \
asserted but not measured, alternatives the data cannot exclude. Then "verdict": one sentence.
- "key_issues": 2 to 5 issues ranked by how much they affect the conclusions. Each has either \
"fix" (what a revision of this paper could do) or "not_correctable" true with "new_study" \
(what a new study would need), never both.
- "open_questions": 2 to 3 unresolved questions raised or implied by the discussion, plus any \
direct follow-up relevant to this researcher's interests.
- "keywords": 4 to 5 entries: a general, reusable concept name in Title Case and British \
spelling (other notes link to it) and one sentence on how this paper advances, challenges or \
uses it. Reuse a name from this list when it fits, spelled exactly: {concepts}
- "citations": 2 to 3 references cited in the Introduction or Discussion that are foundational \
to the study's framework or outlook, each present in the reference list, not Methods-only. \
"citekey" is built from the reference, lowercase, accents removed, surname parts joined: one \
author lastname_year (seeley_1995); two lastname1.lastname2_year (beshers.fewell_2001); three or \
more lastname1.etal_year (oxley.etal_2014). Plus one sentence on the reference's role. Also copy the reference off the reference list, so it can be found in the reader's library: "authors" as the paper cites it in the text (Seeley; Beshers and Fewell; Oxley et al.), "year", "title" exactly as printed there, and "doi" as printed there, or "" when it has none.
- "passages": 12 to 20 passages to highlight in the PDF. A script finds each quote in the PDF \
text, so "quote" must be copied exactly as printed: one sentence or clause of 10 to 50 words from \
the main text, never from figures, tables, captions, headers, footers or equations, and never \
from the acknowledgements, funding, data availability, ethics, author contributions or AI-use \
statements, which are not science. Never spanning two pages, no ellipses, no paraphrase. "page" \
is the number in the [page N] marker above the text. "category" is one of main (main ideas and \
conclusions), question (questions, \
hypotheses, the gap), result, important (background, context, claims worth remembering), caveat \
(weaknesses, limitations, assumptions that matter), definition, future (future directions), \
method. "comment": at most 20 words in your own words on why it matters to this reader. Spread \
the passages through the paper; always include some method, result and caveat passages.

Writing: short, dense bullets; density over length, but never drop a mechanism or logical step. \
Confident, declarative statements without overclaiming. No em dashes. Key numbers and statistics \
in parentheses after the finding. British spelling in the text, tags and concept names. Keep the paper's \
defined terms exactly as the authors use them.

The paper:

{paper}"""

PASSAGES_INSTRUCTIONS = """\
Select 12 to 20 passages of the paper below to highlight for this researcher. A script finds each quote in the PDF text, so \
"quote" must be copied exactly as printed: one sentence or clause of 10 to 50 words from the main \
text, never from figures, tables, captions, headers, footers or equations, and never from the \
acknowledgements, funding, data availability, ethics, author contributions or AI-use statements. \
Never spanning two pages, no ellipses, no paraphrase. "page" is the number in the [page N] \
marker above the text. \
"category" is one of main, question, result, important, caveat, definition, future, method. \
"comment": at most 20 words in your own words on why it matters. Spread the passages through the \
paper; always include some method, result and caveat passages.

The paper:

{paper}"""

_str = {"type": "string"}
_strs = {"type": "array", "items": _str}
_page0 = {"type": "integer", "minimum": 0}  # a source quote's page; 0 = no quote


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required if required is not None else list(props), "additionalProperties": False}


PASSAGE_ITEM = _obj(
    {
        "quote": _str,
        "page": {"type": "integer", "minimum": 1},
        "category": {"type": "string", "enum": ["main", "question", "result", "important", "caveat", "definition", "future", "method"]},
        "comment": _str,
    }
)

NOTE_SCHEMA: dict = {
    "title": "paper_note",
    **_obj(
        {
            "tags": _strs,
            "meta": _obj({"title": _str, "authors": _strs, "year": {"type": "integer"}, "journal": _str, "doi": _str}),
            "key_takeaways": _strs,
            "synthesis": _str,
            "hypothesis": _str,
            "foundational_evidence": _str,
            "results": {"type": "array", "items": _obj({"label": _str, "finding": _str, "source": {"type": "string", "enum": ["text", "table", "figure", "none"]}, "quote": _str, "page": _page0})},
            "methods": _obj({"species_model": _str, "sample_size": _str, "setup": _str, "observation_type": _str, "sampling_effort": _str, "summary": _str}),
            "methods_assessment": _obj(
                {
                    "implicit_aims": _str,
                    "items": {"type": "array", "items": _obj({"label": _str, "text": _str})},
                    "statistics": _str,
                    "sound": _str,
                    "verdict": _str,
                }
            ),
            "results_against_methods": _strs,
            "inferences": _obj(
                {
                    "claims": {
                        "type": "array",
                        "items": _obj({"claim": _str, "rests_on": _str, "verdict": {"type": "string", "enum": ["justified", "overstated", "unsupported", "contradicted"]}, "reasoning": _str, "quote": _str, "page": _page0}),
                    },
                    "verdict": _str,
                }
            ),
            "key_issues": {"type": "array", "items": _obj({"text": _str, "fix": _str, "not_correctable": {"type": "boolean"}, "new_study": _str})},
            "open_questions": _strs,
            "keywords": {"type": "array", "items": _obj({"concept": _str, "text": _str})},
            "citations": {"type": "array", "items": _obj({"citekey": _str, "text": _str, "authors": _str, "year": {"type": "integer"}, "title": _str, "doi": _str})},
            "passages": {"type": "array", "items": PASSAGE_ITEM},
        }
    ),
}

PASSAGES_SCHEMA: dict = {"title": "passages", **_obj({"passages": {"type": "array", "items": PASSAGE_ITEM}})}

# Sections a note must have to count as written (the rest may be thin).
REQUIRED = ("key_takeaways", "synthesis", "results", "methods", "methods_assessment", "inferences", "key_issues")
