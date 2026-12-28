"""Score papers with the classifier. Uses only the standard library, so the nightly job stays simple.

The model (model/model.json.gz in the private repo) is made by train.py. Each queued paper gets
    "relevance": 0..1                          how likely I am to save it; sorts the list
    "suggested": [{"board": name, "score": 0..1, "select": bool}]
                                               select=True pre-selects, False is only suggested
Every board has its own two cutoffs, "select" and "suggest", stored in the model.
"""
import gzip
import json
import math
import re
import unicodedata
from collections import Counter

# Pre-select boards above the "select" cutoff? If False they are only suggested, so going past a
# paper never saves it by itself.
PRESELECT = False

WORD = re.compile(r"[a-z0-9]+(?:[-+/][a-z0-9]+)*\+*")


def _words(s):
    s = re.sub(r"\\[a-zA-Z]+|[${}^_\\]", " ", s or "")          # drop LaTeX commands, keep symbols' text
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return WORD.findall(s.lower())


def _pairs(words):
    return words + [f"{a} {b}" for a, b in zip(words, words[1:])]


def _authors(s):
    """'Alexander P. Ji (Chicago)' -> 'ji a', the same for initials and full names."""
    out = []
    for name in re.sub(r"\([^()]*\)", "", s or "").split(","):
        parts = _words(name.replace(".", " "))
        if parts:
            out.append(f"{parts[-1]} {parts[0][0]}")
    return out


# Each block is weighted and normalised on its own, then all are added up
BLOCKS = {
    "title": lambda p: _pairs(_words(p["title"])),
    "text": lambda p: _pairs(_words(p["title"]) + _words(p["abstract"])),
    "authors": lambda p: _authors(p["authors"]),
    "categories": lambda p: (p["categories"] or "").split(),
}


def load(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def score(model, paper):
    """Return {label: probability}; the labels are the boards plus "relevance"."""
    sums = list(model["intercepts"])
    for name, features in BLOCKS.items():
        table = model["blocks"].get(name, {})                          # word -> [idf, one weight per label]
        found = [(table[w], n) for w, n in Counter(features(paper)).items() if w in table]
        values = [(1 + math.log(n)) * row[0] for row, n in found]
        norm = math.sqrt(sum(v * v for v in values)) or 1
        for (row, _), v in zip(found, values):
            for k in range(len(sums)):
                sums[k] += v / norm * row[k + 1]
    return {label: 1 / (1 + math.exp(-max(-30, min(30, s)))) for label, s in zip(model["labels"], sums)}


def annotate(papers, model_dir, boards):
    """Add predictions to queue entries in place. Returns True if a model was used.

    Only the given boards are suggested: the model may come from someone with other boards.
    """
    path = model_dir / "model.json.gz"
    if not path.exists():
        return False
    model = load(path)
    for p in papers:
        if p.get("model") == model["made"]:
            continue
        s = score(model, p)
        p["model"] = model["made"]
        p["relevance"] = round(s.pop("relevance"), 4)
        p["suggested"] = sorted(
            ({"board": b, "score": round(v, 3), "select": PRESELECT and v >= model["cutoffs"][b]["select"]}
             for b, v in s.items() if b in boards and v >= model["cutoffs"][b]["suggest"]), key=lambda x: -x["score"])
    return True
