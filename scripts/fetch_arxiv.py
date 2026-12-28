#!/usr/bin/env python3
"""Fetch arXiv metadata for papers on the boards that are not in the database yet.

Resumable: each batch is committed, so stop with Ctrl-C and re-run any time.

    python scripts/fetch_arxiv.py --limit 10     # small test
    python scripts/fetch_arxiv.py                # 17 topic boards
    python scripts/fetch_arxiv.py --all-boards   # also Saved For Later / Unsaved
"""
import argparse
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from db import connect

API = "https://export.arxiv.org/api/query"
TOTAL = "{http://a9.com/-/spec/opensearch/1.1/}totalResults"
ASTRO_PH = " OR ".join(f"cat:astro-ph.{c}" for c in ("GA", "SR", "HE", "CO", "IM", "EP"))
PAGE = 2000         # arXiv's maximum per request for searches
NS = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}


def text(node, path):
    el = node.find(path, NS)
    return re.sub(r"\s+", " ", el.text).strip() if el is not None and el.text else None


def parse(xml):
    """Return one tuple per entry, in papers-table column order."""
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for e in ET.fromstring(xml).findall("a:entry", NS):
        m = re.search(r"/abs/(.+?)(?:v\d+)?$", text(e, "a:id") or "")
        if not m:            # arXiv reports errors as an <entry> too
            continue
        prim = e.find("x:primary_category", NS)
        rows.append((
            m.group(1), text(e, "a:title"),
            ", ".join(filter(None, (text(a, "a:name") for a in e.findall("a:author", NS)))),
            text(e, "a:summary"),
            " ".join(c.get("term") for c in e.findall("a:category", NS)),
            prim.get("term") if prim is not None else None,
            text(e, "a:published"), text(e, "a:updated"), text(e, "x:comment"),
            text(e, "x:journal_ref"), text(e, "x:doi"), now))
    return rows


def request(params, tries=8):
    """GET the API and return the XML, waiting out rate limits. HTTP 400/414 are raised at once."""
    query = urllib.parse.urlencode(params, safe=",/")
    req = urllib.request.Request(f"{API}?{query}", headers={"User-Agent": "daily-arxiv/0.1"})
    wait = 30
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                xml = r.read()
            ET.fromstring(xml)       # a truncated reply counts as a failure
            return xml
        except (urllib.error.URLError, TimeoutError, ConnectionError, ET.ParseError) as err:
            code = getattr(err, "code", None)
            if attempt == tries or (code and code not in (429, 500, 502, 503, 504)):
                raise
            retry_after = err.headers.get("Retry-After", "") if code else ""
            pause = max(wait, int(retry_after) if retry_after.isdigit() else 0)
            print(f"  {err}; waiting {pause}s", flush=True)
            time.sleep(pause)
            wait = min(wait * 2, 600)


def fetch(ids):
    # max_results matters: without it the API returns only 10 entries.
    try:
        return parse(request({"id_list": ",".join(ids), "max_results": len(ids)}))
    except urllib.error.HTTPError as err:
        if err.code not in (400, 414):
            raise
        time.sleep(4)
        if len(ids) == 1:
            print(f"  arXiv rejects id {ids[0]}", flush=True)
            return []
        # URL too long, or one bad id: split to isolate it
        print(f"  {err}; splitting batch of {len(ids)}", flush=True)
        half = len(ids) // 2
        first = fetch(ids[:half])
        time.sleep(4)
        return first + fetch(ids[half:])


def search(start, end, get=request, delay=4):
    """Yield papers-table rows for all astro-ph papers submitted from start to end, inclusive.

    Much faster than asking by id: arXiv allows 2000 results per request here, while a list of
    ids has to fit in the web address (200 works, 500 is refused).
    """
    query = f"({ASTRO_PH}) AND submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
    offset, total, empty = 0, None, 0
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
        yield from rows
        offset += len(rows)
        print(f"  {start} to {end}: {offset}/{total}", flush=True)
        if offset < total:
            time.sleep(delay)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, help="fetch at most this many papers")
    ap.add_argument("--batch", type=int, default=200)
    ap.add_argument("--delay", type=float, default=4, help="seconds between requests (arXiv asks for >=3)")
    ap.add_argument("--all-boards", action="store_true")
    args = ap.parse_args()

    con = connect()
    kinds = "('topic','meta')" if args.all_boards else "('topic')"
    todo = [r[0] for r in con.execute(f"""
        SELECT DISTINCT arxiv_id FROM paper_boards JOIN boards ON board = name
        WHERE kind IN {kinds}
          AND arxiv_id NOT IN (SELECT arxiv_id FROM papers)
          AND arxiv_id NOT IN (SELECT arxiv_id FROM fetch_missing)
        ORDER BY arxiv_id DESC""")]
    todo = todo[:args.limit]
    print(f"{len(todo)} papers to fetch", flush=True)
    for start in range(0, len(todo), args.batch):
        if start:
            time.sleep(args.delay)
        ids = todo[start:start + args.batch]
        rows = fetch(ids)
        missing = set(ids) - {r[0] for r in rows}
        with con:
            con.executemany(f"INSERT OR REPLACE INTO papers VALUES ({','.join('?' * 12)})", rows)
            if rows:         # an entirely empty reply is an API hiccup, not missing papers
                con.executemany("INSERT OR REPLACE INTO fetch_missing VALUES (?, datetime('now'))",
                                ((i,) for i in missing))
        print(f"{start + len(ids)}/{len(todo)}  got {len(rows)}/{len(ids)}", flush=True)


if __name__ == "__main__":
    main()
