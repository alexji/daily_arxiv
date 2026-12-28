#!/usr/bin/env python3
"""Collect the papers starred on other people's daily_arxiv sites, for my journal club page.

    python scripts/friends.py --data ../daily_arxiv_data

Whom to follow is set in settings.json:  "friends": [{"name": "Alice", "site": "https://..."}]
Their sites publish data/stars.json. Only arXiv numbers and dates are taken from it; titles and
abstracts come from my own data or arXiv, so a broken file cannot put anything odd on my page.
Nothing here touches my queue. A site that is down keeps the stars it had.
"""
import argparse
import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fetch_arxiv import fetch
from latex import to_text
from store import ID, Store, now

FIELDS = ("id", "title", "authors", "abstract", "categories")
DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
MAX_STARS = 200         # per person and month
UNSTAR_DAYS = 28        # their file covers 31 days; older stars are kept when they drop out of it


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "daily-arxiv/0.1"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read(1_000_001)
    if len(body) > 1_000_000:
        raise ValueError("file is too large")
    return json.loads(body)


def read_stars(doc):
    """Return {arxiv id: date}, or raise ValueError if the file is not what we expect."""
    if not isinstance(doc, list) or len(doc) > MAX_STARS:
        raise ValueError("not a list of stars, or too many")
    out = {}
    for s in doc:
        if not (isinstance(s, dict) and ID.fullmatch(str(s.get("id"))) and DATE.fullmatch(str(s.get("starred")))):
            raise ValueError("unexpected entry")
        out[s["id"]] = min(s["starred"], now())
    return out


def update(store, get=get_json, lookup=fetch):
    friends = store.settings["friends"]
    known = store.read_json("friends.json", {})
    by = {i: dict(e["by"]) for i, e in known.items()}
    cutoff = (datetime.now(timezone.utc) - timedelta(days=UNSTAR_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    problems = []
    for f in friends:
        try:
            if not f["site"].startswith("https://"):
                raise ValueError("the address must start with https://")
            stars = read_stars(get(f["site"].rstrip("/") + "/data/stars.json"))
        except (OSError, ValueError) as err:            # includes HTTP errors and bad JSON
            problems.append(f"{f['name']}: {err}")
            continue
        for i, names in by.items():
            if i not in stars and names.get(f["name"], "") >= cutoff:
                del names[f["name"]]                    # they took the star back
        for i, when in stars.items():
            by.setdefault(i, {})[f["name"]] = when
    names = {f["name"] for f in friends}
    by = {i: {n: d for n, d in who.items() if n in names} for i, who in by.items()}
    by = {i: who for i, who in by.items() if who}

    mine = {}
    for source in (store.read_json("skipped.json", {"papers": []})["papers"], store.queue(), store.papers().values()):
        mine.update((p["id"], p) for p in source)
    lost = [i for i in by if i not in known and i not in mine]
    for n in range(0, len(lost), 100):
        for row in lookup(lost[n:n + 100]):
            p = dict(zip(FIELDS, row))
            mine[p["id"]] = {**p, **{k: to_text(p[k]) for k in ("title", "authors", "abstract")}}
    out = {}
    for i, who in by.items():
        src = known.get(i) or mine.get(i)
        if src:
            out[i] = {**{k: src.get(k) or "" for k in FIELDS}, "by": who}
        else:
            problems.append(f"{i}: arXiv has no such paper")
    if out != known:
        store.write_json("friends.json", out)
    return len(out), problems


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    n, problems = update(Store(ap.parse_args().data))
    print(f"{n} papers starred by friends")
    for p in problems:              # shown on the GitHub run page, without failing the run
        print("::warning::" + re.sub(r"\s+", " ", p))


if __name__ == "__main__":
    main()
