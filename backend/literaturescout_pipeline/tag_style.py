"""One style for topic tags, in the digest and the paper notes: lowercase words joined by
hyphens, British spelling ("DivisionOfLabor", "division of labor" -> "division-of-labour").

Digest tags were CamelCase until 2026-11-30, and both kinds of tags were asked for in American
spelling. Old digests keep their tags on disk; the app reads them through `topic_tag`, so old and
new days share one set of tags. Old notes keep theirs until renamed in the Tags view, which
suggests the British name for each (services/tags.py)."""
from __future__ import annotations

import re

# American spellings common in the life sciences, word by word, and their British form;
# a word not listed (and not caught by the endings below) is kept as written
_UK = {
    "behavior": "behaviour", "behaviors": "behaviours", "behavioral": "behavioural", "behaviorally": "behaviourally",
    "labor": "labour", "color": "colour", "colors": "colours", "colored": "coloured", "coloration": "colouration",
    "odor": "odour", "odors": "odours", "favor": "favour", "favorable": "favourable", "harbor": "harbour",
    "neighbor": "neighbour", "neighbors": "neighbours", "neighborhood": "neighbourhood", "rumor": "rumour",
    "vigor": "vigour", "tumor": "tumour", "tumors": "tumours", "flavor": "flavour", "honor": "honour", "humor": "humour",
    "modeling": "modelling", "modeled": "modelled", "labeling": "labelling", "labeled": "labelled",
    "signaling": "signalling", "signaled": "signalled", "traveling": "travelling", "traveled": "travelled",
    "channeling": "channelling", "tunneling": "tunnelling", "fueling": "fuelling", "leveling": "levelling",
    "canceled": "cancelled", "center": "centre", "centers": "centres", "centered": "centred", "fiber": "fibre",
    "fibers": "fibres", "liter": "litre", "liters": "litres", "hemoglobin": "haemoglobin", "hemolymph": "haemolymph",
    "hemocyte": "haemocyte", "hemocytes": "haemocytes", "estrogen": "oestrogen", "fetal": "foetal", "fetus": "foetus",
    "anesthesia": "anaesthesia", "pediatric": "paediatric", "leukemia": "leukaemia", "anemia": "anaemia",
    "aging": "ageing", "defense": "defence", "defenses": "defences", "offense": "offence", "gray": "grey",
    "catalog": "catalogue", "analog": "analogue", "judgment": "judgement", "artifact": "artefact", "artifacts": "artefacts",
    "fulfill": "fulfil", "enrollment": "enrolment", "skeptical": "sceptical", "mold": "mould", "plow": "plough",
    "aluminum": "aluminium",
}
# words that end in -ize without being the -ise/-ize ending
_IZE_KEEP = ("size", "sized", "sizes", "sizing", "prize", "prized", "prizes", "seize", "seized", "seizes", "seizing", "maize", "baize")

# the words of a CamelCase tag: "DivisionOfLabour", "DNAMethylation", "mRNAExpression", "Covid19Spread";
# short mixed-case words stay whole: "RNAi", "eDNA", "mRNA"
_WORD = re.compile(r"[A-Z]{2,}[a-z](?![a-z])|[a-z][A-Z]{2,}(?![a-z])|[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")


def british(word: str) -> str:
    """One word, lowercased, in British spelling: organization -> organisation, analyze -> analyse."""
    w = word.lower()
    if w in _UK:
        return _UK[w]
    if not w.endswith(_IZE_KEEP):
        m = re.match(r"^(.{3,})iz(e|ed|es|ing|ation|ations|er|ers)$", w)
        if m:
            return f"{m.group(1)}is{m.group(2)}"
        m = re.match(r"^(.{3,})yz(e|ed|es|ing)$", w)  # analyze, catalyze, hydrolyze
        if m:
            return f"{m.group(1)}ys{m.group(2)}"
    return w


def british_tag(tag: str) -> str:
    """A tag already in the app's style (lowercase, hyphens), each word in British spelling."""
    return "-".join(british(w) for w in tag.split("-"))


def british_name(name: str) -> str:
    """A concept name in British spelling, its capitals kept: "Division of Labor" -> "Division of Labour"."""

    def word(w: str) -> str:
        b = british(w)
        if b == w.lower():
            return w
        return b.upper() if w.isupper() else (b[:1].upper() + b[1:] if w[:1].isupper() else b)

    def one(m: re.Match) -> str:  # a CamelCase run ("DivisionOfLabor") word by word
        w = m.group(0)
        parts = _WORD.findall(w)
        return "".join(word(x) for x in parts) if len(parts) > 1 and "".join(parts) == w else word(w)

    return re.sub(r"[A-Za-z]+", one, name)


def topic_tag(text: str) -> str:
    """A topic tag in the app's style, or "" when nothing is left."""
    words: list[str] = []
    for part in re.split(r"[^A-Za-z0-9]+", str(text or "")):
        words += _WORD.findall(part)
    return "-".join(british(w) for w in words)
