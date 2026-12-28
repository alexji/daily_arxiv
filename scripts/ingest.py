#!/usr/bin/env python3
"""Add new astro-ph papers to the queue, from today's RSS feed or from a past date range.

    python scripts/ingest.py --data ../daily_arxiv_data
    python scripts/ingest.py --data ../daily_arxiv_data --from 2026-12-01 --to 2026-12-10

Papers already queued, boarded or skipped are left alone, so repeating a run is harmless.
The date range uses the submission date (UTC), which is usually 1-3 days before the
announcement date.
"""
import argparse
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from pathlib import Path

import predict
from fetch_arxiv import parse, request
from latex import to_text
from store import Store, now

RSS = "https://rss.arxiv.org/rss/astro-ph"
RSS_NS = {"arxiv": "http://arxiv.org/schemas/atom", "dc": "http://purl.org/dc/elements/1.1/"}
TOTAL = "{http://a9.com/-/spec/opensearch/1.1/}totalResults"
SEARCH = " OR ".join(f"cat:astro-ph.{c}" for c in ("GA", "SR", "HE", "CO", "IM", "EP"))
PAGE = 200
STALE_DAYS = 6      # longer than a weekend or the Christmas break


def clean(s):
    return re.sub(r"\s+", " ", s or "").strip()


def parse_rss(xml):
    """Return queue entries for new papers and cross-lists; replacements are ignored."""
    out = []
    for item in ET.fromstring(xml).iter("item"):
        kind = clean(item.findtext("arxiv:announce_type", "", RSS_NS))
        if kind not in ("new", "cross"):
            continue
        m = re.search(r"/abs/(.+?)(?:v\d+)?$", clean(item.findtext("link")))
        if not m:
            raise ValueError(f"RSS item without an arXiv link: {clean(item.findtext('title'))!r}")
        cats = [clean(c.text) for c in item.findall("category")]
        out.append({
            "id": m.group(1),
            "title": clean(item.findtext("title")),
            "authors": clean(item.findtext("dc:creator", "", RSS_NS)),
            "abstract": clean(item.findtext("description")).split("Abstract: ", 1)[-1],
            "categories": " ".join(cats),
            "primary": cats[0] if cats else "",
            "type": kind,
        })
    return out


def get_rss(tries=4):
    req = urllib.request.Request(RSS, headers={"User-Agent": "daily-arxiv/0.1"})
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return parse_rss(r.read())
        except (urllib.error.URLError, TimeoutError, ConnectionError, ET.ParseError) as err:
            if attempt == tries:
                raise
            print(f"  RSS: {err}; retrying", flush=True)
            time.sleep(30 * attempt)


def search_range(start, end, get=request, delay=4):
    """All astro-ph papers submitted from start to end, inclusive."""
    query = f"({SEARCH}) AND submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
    out, offset, total, empty = {}, 0, None, 0
    while total is None or offset < total:
        xml = get({"search_query": query, "start": offset, "max_results": PAGE,
                   "sortBy": "submittedDate", "sortOrder": "ascending"})
        total = int(ET.fromstring(xml).findtext(TOTAL))
        rows = parse(xml)
        if not rows and offset < total:      # the API sometimes returns an empty page; ask again
            empty += 1
            if empty > 4:
                raise RuntimeError(f"arXiv keeps returning empty pages at {offset} of {total}")
            time.sleep(delay * 3)
            continue
        empty = 0
        for r in rows:
            out[r[0]] = {"id": r[0], "title": r[1], "authors": r[2], "abstract": r[3],
                         "categories": r[4], "primary": r[5] or "", "type": "backdated"}
        offset += len(rows)
        print(f"  {offset}/{total}", flush=True)
        if offset < total:
            time.sleep(delay)
    return list(out.values())


def add_to_queue(store, found):
    queue = store.queue()
    known = {p["id"] for p in queue} | set(store.papers()) | set(store.skips())
    fresh = []
    for p in found:
        if p["id"] not in known:
            known.add(p["id"])
            text = {k: to_text(p[k]) for k in ("title", "authors", "abstract")}
            fresh.append({**p, **text, "queued": now()})
    if predict.annotate(fresh, store.root / "model"):
        print("predictions added")
    if fresh or not (store.root / "queue.json").exists():    # the triage page needs the file
        store.save_queue(queue + fresh)
    return len(fresh)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True, help="path to the daily_arxiv_data checkout")
    ap.add_argument("--from", dest="start", type=date.fromisoformat, metavar="YYYY-MM-DD")
    ap.add_argument("--to", dest="end", type=date.fromisoformat, metavar="YYYY-MM-DD")
    args = ap.parse_args()
    if bool(args.start) != bool(args.end) or (args.start and args.start > args.end):
        ap.error("give both --from and --to, with --from first")
    store = Store(args.data)

    if args.start:
        found = search_range(args.start, args.end)
        print(f"{len(found)} papers in range, {add_to_queue(store, found)} added to the queue")
        return

    found = get_rss()
    print(f"{len(found)} papers in the feed, {add_to_queue(store, found)} added to the queue")
    state = store.read_json("state.json", {})
    if found:
        state["last_feed"] = now()
        store.write_json("state.json", state)
    elif "last_feed" in state:
        last = datetime.strptime(state["last_feed"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - last).days
        if age >= STALE_DAYS:
            sys.exit(f"The arXiv feed has been empty for {age} days; something is probably wrong.")


if __name__ == "__main__":
    main()
