#!/usr/bin/env python3
"""Build the public website: the files in web/ plus JSON made from the boarded papers.

    python scripts/build_site.py --data ../daily_arxiv_data --out _site

Only the fields named in PUBLIC leave the private repo. Skips, queue, predictions and
citations are never read here.
"""
import argparse
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from store import ROOT, Store

PUBLIC = ("id", "title", "authors", "categories", "boards", "star", "added")
RECENT_DAYS = 31


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def build(store, out):
    if out.exists():
        if any(out.iterdir()) and not (out / ".nojekyll").exists():
            raise SystemExit(f"{out} exists and was not made by this script; not overwriting it")
        shutil.rmtree(out)
    shutil.copytree(ROOT / "web", out)
    (out / ".nojekyll").touch()
    papers = sorted(store.papers().values(), key=lambda p: (p["added"], p["id"]), reverse=True)
    since = (datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    dump(out / "data" / "recent.json",
         [{k: p[k] for k in PUBLIC + ("abstract",)} for p in papers if p["added"] >= since])
    # Everything: a light list, with abstracts in one file per month, loaded when opened
    listing, abstracts = [], {}
    for p in papers:
        row = {k: p[k] for k in PUBLIC}
        names = row["authors"].split(", ")
        if len(names) > 12:
            row["authors"] = ", ".join(names[:10]) + f", ... ({len(names)} authors)"
        listing.append(row)
        month = p["id"].split("/")[-1][:4]
        abstracts.setdefault(month, {})[p["id"]] = p["abstract"]
    dump(out / "data" / "all.json", listing)
    for month, items in abstracts.items():
        dump(out / "data" / "abstracts" / f"{month}.json", items)
    return len(papers)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    print(f"{build(Store(args.data), args.out)} papers published to {args.out}")


if __name__ == "__main__":
    main()
