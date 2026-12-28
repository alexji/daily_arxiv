#!/usr/bin/env python3
"""Build the public website: the files in web/, the settings, and JSON made from the saved papers.

    python scripts/build_site.py --data ../daily_arxiv_data --out _site

Only the fields named in PUBLIC leave the private repo. Skips, queue, predictions and
citations are never read here.
"""
import argparse
import html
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


def write_settings(settings, out):
    constants = {"API": "https://api.github.com", "DATA_REPO": settings["data_repo"],
                 "NAME": settings["name"], "GISCUS": settings["giscus"]}
    (out / "config.js").write_text("// Made by build_site.py from settings.json\n" + "".join(
        f"export const {k} = {json.dumps(v)};\n" for k, v in constants.items()), encoding="utf-8")
    dump(out / "boards.json", settings["boards"])
    for page in out.rglob("*.html"):
        text = page.read_text(encoding="utf-8")
        for key in ("name", "home"):
            text = text.replace("{{%s}}" % key, html.escape(settings[key]))
        page.write_text(text, encoding="utf-8")


def starred_at(p):
    return (p.get("starred") or p["added"]) if p["star"] else ""


def build(store, out):
    if out.exists():
        if any(out.iterdir()) and not (out / ".nojekyll").exists():
            raise SystemExit(f"{out} exists and was not made by this script; not overwriting it")
        shutil.rmtree(out)
    shutil.copytree(ROOT / "web", out)
    (out / ".nojekyll").touch()
    write_settings(store.settings, out)
    papers = sorted(store.papers().values(), key=lambda p: (p["added"], p["id"]), reverse=True)
    friends = {i: e for i, e in store.read_json("friends.json", {}).items()
               if i not in store.settings["hidden"]}
    since = (datetime.now(timezone.utc) - timedelta(days=RECENT_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Journal club: what I saved or starred lately, and what friends starred lately
    recent = []
    for p in papers:
        who = friends.get(p["id"], {}).get("by", {})
        recent.append((max(p["added"], starred_at(p), *who.values()),
                       {**{k: p[k] for k in PUBLIC}, "abstract": p["abstract"], "by": sorted(who)}))
    mine = {p["id"] for p in papers}
    theirs = [{**{k: e[k] for k in ("id", "title", "authors", "categories", "abstract")}, "boards": [],
               "star": False, "added": min(e["by"].values()), "by": sorted(e["by"])}
              for i, e in friends.items() if i not in mine]
    recent += [(max(friends[p["id"]]["by"].values()), p) for p in theirs]
    recent.sort(key=lambda r: (r[0], r[1]["id"]), reverse=True)
    dump(out / "data" / "recent.json", [p for when, p in recent if when >= since])
    dump(out / "data" / "friends.json", theirs)       # keeps links to these papers working later on
    # For others who follow this site; see friends.py
    dump(out / "data" / "stars.json", [{"id": p["id"], "starred": starred_at(p)}
                                       for p in papers if starred_at(p) >= since][:200])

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
