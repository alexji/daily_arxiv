#!/usr/bin/env python3
"""Find recent arXiv papers that cite the ADS library in settings.json, and mark them in the queue.

    python scripts/citations.py --data ../daily_arxiv_data [--days 60]

Reads the ADS key from ADS_API_TOKEN, ADS_DEV_KEY or ~/.ads/dev_key and never prints it.
ADS lags arXiv, so every run looks back over the whole window.
"""
import argparse
import html
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

from store import Store, now

API = "https://api.adsabs.harvard.edu/v1/search/query"
ROWS = 2000


def token():
    for name in ("ADS_API_TOKEN", "ADS_DEV_KEY"):
        if os.environ.get(name, "").strip():
            return os.environ[name].strip()
    path = Path("~/.ads/dev_key").expanduser()
    if path.exists():
        return path.read_text().strip()
    raise SystemExit("No ADS key found")


def query(q, fl, **extra):
    url = API + "?" + urllib.parse.urlencode({"q": q, "fl": fl, "rows": ROWS, **extra})
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token()})
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.load(r)["response"]
    if res["numFound"] > len(res["docs"]):
        print(f"  warning: ADS has {res['numFound']} results, only {len(res['docs'])} used")
    return res["docs"]


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s or ""))).strip()


def label(doc):
    names = [a.split(",")[0] for a in doc.get("author") or ["?"]]
    if len(names) > 2:
        who = names[0] + " et al."
    else:
        who = " & ".join(names)
    return f"{who} {doc.get('year', '')}".strip()


def arxiv_id(doc):
    for ident in doc.get("identifier") or []:
        m = re.fullmatch(r"arXiv:(\d{4}\.\d{4,5}|[a-z\-]+/\d{7})", ident)
        if m:
            return m.group(1)
    return None


def update(store, days, ask=query):
    LIBRARY = f"docs(library/{store.settings['ads_library']})"
    mine = {d["bibcode"]: {"bibcode": d["bibcode"], "label": label(d),
                           "title": clean((d.get("title") or [""])[0])}
            for d in ask(LIBRARY, "bibcode,title,author,year")}
    if not mine:
        raise SystemExit("ADS returned an empty library; leaving citations.json unchanged")
    known = store.read_json("citations.json", {})
    new, unresolved = 0, 0
    for doc in ask(f"citations({LIBRARY}) AND entdate:[NOW-{days}DAYS TO NOW]",
                   "bibcode,identifier,title,author,year,reference", sort="entry_date desc"):
        i = arxiv_id(doc)
        if not i:
            continue
        old = known.get(i)
        cited = set(doc.get("reference") or []) & set(mine)
        if not cited:
            if old:
                continue
            # The reference list can use another bibcode for the same paper; let ADS resolve it
            found = ask(f'references(bibcode:"{doc["bibcode"]}") AND {LIBRARY}', "bibcode")
            cited = {d["bibcode"] for d in found} & set(mine)
        if not cited:
            unresolved += 1
            continue
        if not old:
            new += 1
        known[i] = {"id": i, "title": clean((doc.get("title") or [""])[0]), "by": label(doc),
                    "cites": sorted((mine[b] for b in cited), key=lambda c: c["bibcode"]),
                    "found": old["found"] if old else now()}
    store.write_json("citations.json", known)

    queue = store.queue()
    marked = [{**p, "cites": known[p["id"]]["cites"]} if p["id"] in known else p for p in queue]
    if marked != queue:
        store.save_queue(marked)
    return new, len(known), unresolved


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--days", type=int, default=60)
    args = ap.parse_args()
    store = Store(args.data)
    if not store.settings["ads_library"]:
        print("No ads_library in settings.json; skipping citations")
        return
    new, total, unresolved = update(store, args.days)
    print(f"{new} newly found citing papers, {total} in total, {unresolved} ADS could not match")


if __name__ == "__main__":
    main()
