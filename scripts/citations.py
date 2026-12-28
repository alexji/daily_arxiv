#!/usr/bin/env python3
"""Find recent arXiv papers that cite the ADS library in settings.json, and mark them in the queue.

    python scripts/citations.py --data ../daily_arxiv_data [--days 60] [--check]

Once a month (or with --check) it also puts citing papers that were skipped or never seen in the
queue, each only once: "checked" in citations.json says when that was, or when you skipped the paper
although it was marked as citing you. Citations to papers in citation_ignore.json do not count.

Reads the ADS key from ADS_API_TOKEN, ADS_DEV_KEY or ~/.ads/dev_key and never prints it.
ADS lags arXiv, so every run looks back over the whole window.
"""
import argparse
import html
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

import predict
from fetch_arxiv import fetch
from store import Store, now

API = "https://api.adsabs.harvard.edu/v1/search/query"
ROWS = 2000
CHECK_DAYS = 120     # the monthly check looks further back, for reference lists that ADS added late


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


def counted(store):
    """Citing papers -> the cited papers of yours, without the ones you ignore."""
    ignored = set(store.read_json("citation_ignore.json", []))
    out = {i: [x for x in c["cites"] if x["bibcode"] not in ignored]
           for i, c in store.read_json("citations.json", {}).items()}
    return {i: cites for i, cites in out.items() if cites}


def mark_queue(store):
    cites, queue = counted(store), store.queue()
    marked = [{**{k: v for k, v in p.items() if k != "cites"},
               **({"cites": cites[p["id"]]} if p["id"] in cites else {})} for p in queue]
    if marked != queue:
        store.save_queue(marked)


def check_missed(store, lookup=fetch):
    """Queue citing papers that are not saved. Returns how many."""
    known, cites = store.read_json("citations.json", {}), counted(store)
    papers, skips, queue = store.papers(), store.skips(), store.queue()
    waiting = {p["id"] for p in queue}
    missed = sorted(i for i in cites if not known[i].get("checked") and i not in papers and i not in waiting)
    found = []
    for start in range(0, len(missed), 200):
        if start:
            time.sleep(4)
        found += lookup(missed[start:start + 200])
    fresh = []
    for r in found:             # one that arXiv did not return is tried again next month
        i = r[0]
        fresh.append({"id": i, "title": r[1], "authors": r[2], "abstract": r[3], "categories": r[4],
                      "primary": r[5] or "", "type": "citation", "queued": now(), "cites": cites[i],
                      **({"skipped_before": skips.pop(i)["at"]} if i in skips else {})})
        known[i]["checked"] = now()
    if fresh:
        predict.annotate(fresh, store.root / "model", store.settings["boards"])
        store.save_queue(queue + fresh)
        store.save_skips(skips)
        store.write_json("citations.json", known)
    return len(fresh)


def update(store, days, ask=query):
    LIBRARY = f"docs(library/{store.settings['ads_library']})"
    mine = {d["bibcode"]: {"bibcode": d["bibcode"], "label": label(d),
                           "title": clean((d.get("title") or [""])[0])}
            for d in ask(LIBRARY, "bibcode,title,author,year")}
    if not mine:
        raise SystemExit("ADS returned an empty library; leaving citations.json unchanged")
    store.write_json("library.json", sorted(mine.values(), key=lambda m: m["bibcode"]))
    known = store.read_json("citations.json", {})
    first = not known       # in a new copy, papers from before it existed were not missed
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
        checked = now() if first else (old or {}).get("checked")
        known[i] = {**({"checked": checked} if checked else {}), "id": i, "title": clean((doc.get("title") or [""])[0]), "by": label(doc),
                    "cites": sorted((mine[b] for b in cited), key=lambda c: c["bibcode"]),
                    "found": old["found"] if old else now()}
    store.write_json("citations.json", known)

    mark_queue(store)
    return new, len(known), unresolved


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--check", action="store_true", help="look for missed papers now, not only once a month")
    args = ap.parse_args()
    store = Store(args.data)
    if not store.settings["ads_library"]:
        print("No ads_library in settings.json; skipping citations")
        return
    state = store.read_json("state.json", {})
    # By month and not by date, so a failed or dropped run is made up for the next night
    check = args.check or state.get("citation_check", "")[:7] != now()[:7]
    new, total, unresolved = update(store, max(args.days, CHECK_DAYS) if check else args.days)
    print(f"{new} newly found citing papers, {total} in total, {unresolved} ADS could not match")
    if check:
        print(f"Monthly check: {check_missed(store)} citing papers that were not saved added to the queue")
        store.write_json("state.json", {**state, "citation_check": now()})


if __name__ == "__main__":
    main()
