#!/usr/bin/env python3
"""Train the classifier. Needs scikit-learn; run on the Mac, about once a year.

    python scripts/train.py --data ../daily_arxiv_data                 # test only: print accuracy
    python scripts/train.py --data ../daily_arxiv_data --save          # train on everything and save

"Yes" examples are the papers in the data repo. "No" examples are papers I skipped: those in
data/papers.db that are on no board; run fetch_skipped.py first.

The test trains on papers up to --split and measures on later ones, as in real use.
"""
import argparse
import gzip
import json
from pathlib import Path

import numpy as np
from joblib import Parallel, delayed
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import KFold

from db import connect
from latex import to_text
from predict import BLOCKS
from store import ROOT, Store, now

SELECT_PRECISION = 0.75     # pre-select a board only where at least this share would be right
SUGGEST_PRECISION = 0.35    # merely suggest it from here
MIN_EXAMPLES = 10           # boards with fewer papers are left out


def load(data):
    """Return (papers, saved) with papers sorted by id and saved = {id: set of boards}."""
    papers = {i: {k: p[k] for k in ("id", "title", "abstract", "authors", "categories")}
              for i, p in Store(data).papers().items() if p["boards"]}
    saved = {i: set(p["boards"]) for i, p in Store(data).papers().items() if p["boards"]}
    con = connect()
    for i, title, authors, abstract, cats in con.execute(
            "SELECT arxiv_id, title, authors, abstract, categories FROM papers "
            "WHERE arxiv_id NOT IN (SELECT arxiv_id FROM paper_boards)"):
        if i not in papers:
            papers[i] = {"id": i, "title": to_text(title), "abstract": to_text(abstract),
                         "authors": to_text(authors), "categories": cats or ""}
    return [papers[i] for i in sorted(papers)], saved


def vectorise(train, max_features, blocks):
    vecs = {name: TfidfVectorizer(analyzer=f, sublinear_tf=True, min_df=3, max_features=max_features)
            .fit(train) for name, f in BLOCKS.items() if name in blocks}
    return vecs, lambda ps: hstack([v.transform(ps) for v in vecs.values()]).tocsr()


def fit(X, y, C):
    return LogisticRegression(C=C, solver="liblinear", max_iter=300).fit(X, y)


def out_of_fold(X, y, C):
    """Scores for the training papers from models that did not see them, to set cutoffs fairly."""
    out = np.zeros(len(y))
    for a, b in KFold(4, shuffle=True, random_state=0).split(X):
        out[b] = fit(X[a], y[a], C).predict_proba(X[b])[:, 1]
    return out


def cutoff(scores, y, precision):
    """Lowest score above which at least this share is right (and at least 5 papers are)."""
    order = np.argsort(-scores)
    hits = np.cumsum(y[order])
    good = np.nonzero((hits / np.arange(1, len(y) + 1) >= precision) & (hits >= 5))[0]
    return float(scores[order[good[-1]]]) if len(good) else 1.01      # 1.01: never


def train(papers, saved, C, max_features, blocks=tuple(BLOCKS)):
    vecs, transform = vectorise(papers, max_features, blocks)
    X = transform(papers)
    # Relevance: use saved papers only from the time that skipped ones exist for. Otherwise it would
    # learn to tell years apart ("Gaia DR2") rather than interesting from uninteresting.
    first = min((p["id"] for p in papers if p["id"] not in saved), default=None)
    if first is None:
        raise SystemExit("No skipped papers to learn from; run fetch_skipped.py first")
    recent = np.array([p["id"] >= first for p in papers])
    labels = {"relevance": np.array([p["id"] in saved for p in papers])}
    for b in sorted(set().union(*saved.values())):
        y = np.array([b in saved.get(p["id"], ()) for p in papers])
        if y.sum() >= MIN_EXAMPLES:
            labels[b] = y

    def one(name, y):
        keep = recent if name == "relevance" else np.ones(len(y), bool)
        m = fit(X[keep], y[keep], C)
        cuts = {}
        if name != "relevance":
            # Cutoffs are set on 2026 papers, where the mix of saved and skipped is realistic
            s = out_of_fold(X, y, C)[recent]
            cuts = {"select": cutoff(s, y[recent], SELECT_PRECISION),
                    "suggest": cutoff(s, y[recent], SUGGEST_PRECISION)}
        return name, m, cuts
    fitted = Parallel(n_jobs=4)(delayed(one)(n, y) for n, y in labels.items())
    return vecs, transform, {n: (m, c) for n, m, c in fitted}


def report(papers, saved, split, C, max_features, blocks):
    past = [p for p in papers if p["id"] < split]
    test = [p for p in papers if p["id"] >= split]
    _, transform, models = train(past, saved, C, max_features, blocks)
    Z = transform(test)
    y = np.array([p["id"] in saved for p in test])
    s = models["relevance"][0].predict_proba(Z)[:, 1]
    print(f"Trained on {len(past)} papers, tested on {len(test)} ({y.sum()} saved)\n")
    print(f"Sorting: AUC {roc_auc_score(y, s):.3f}, average precision {average_precision_score(y, s):.3f}")
    order = np.argsort(-s)
    for f in (0.05, 0.1, 0.2, 0.3, 0.5):
        k = int(f * len(test))
        print(f"  top {f:4.0%} of the feed holds {y[order[:k]].sum() / y.sum():4.0%} of the saved papers")
    print(f"\n{'board':32s} {'test':>5s} {'AP':>5s}   {'pre-selected':>22s}   {'pre-selected or suggested':>26s}")
    totals = np.zeros(5)
    for b in [n for n in models if n != "relevance"]:
        m, cut = models[b]
        t = np.array([b in saved.get(p["id"], ()) for p in test])
        v = m.predict_proba(Z)[:, 1]
        cells = []
        for key in ("select", "suggest"):
            on = v >= cut[key]
            cells.append(f"{on.sum():4d}, {t[on].mean() if on.any() else 0:4.0%} right, {t[on].sum() / max(t.sum(), 1):4.0%} found")
            totals[[0, 1] if key == "select" else [2, 3]] += on.sum(), t[on].sum()
        totals[4] += t.sum()
        print(f"{b:32s} {t.sum():5d} {average_precision_score(t, v) if t.any() else 0:5.2f}   {cells[0]}   {cells[1]}")
    print(f"\nAll boards: pre-selected {totals[1] / max(totals[0], 1):.0%} right, {totals[1] / totals[4]:.0%} found; "
          f"with suggestions {totals[3] / max(totals[2], 1):.0%} right, {totals[3] / totals[4]:.0%} found")


def export(path, vecs, models):
    labels = list(models)
    coefs, blocks, at = np.vstack([models[n][0].coef_[0] for n in labels]), {}, 0
    for name, v in vecs.items():
        words = v.vocabulary_
        blocks[name] = {w: [round(float(v.idf_[i]), 3)] + [round(float(c), 3) for c in coefs[:, at + i]]
                        for w, i in sorted(words.items())}
        at += len(words)
    path.parent.mkdir(exist_ok=True)
    with open(path, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as f:
        f.write(json.dumps({
            "made": now(), "labels": labels, "intercepts": [round(float(models[n][0].intercept_[0]), 4) for n in labels],
            "cutoffs": {n: c for n, (_, c) in models.items() if c}, "blocks": blocks,
        }, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--split", default="2609", help="test on papers from this arXiv month on (YYMM)")
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--starter", action="store_true",
                    help="the model shared publicly with new users: ignores author names, saved in setup/")
    ap.add_argument("-C", type=float, default=10)
    ap.add_argument("--max-features", type=int, default=30000, help="per block")
    args = ap.parse_args()
    papers, saved = load(args.data)
    blocks = [b for b in BLOCKS if b != "authors" or not args.starter]
    if not args.save:
        return report(papers, saved, args.split, args.C, args.max_features, blocks)
    vecs, _, models = train(papers, saved, args.C, args.max_features, blocks)
    path = ROOT / "setup" / "starter_model.json.gz" if args.starter else args.data / "model" / "model.json.gz"
    export(path, vecs, models)
    print(f"Trained on {len(papers)} papers; saved {path} ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
