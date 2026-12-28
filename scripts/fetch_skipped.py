#!/usr/bin/env python3
"""Fetch metadata for skipped papers: the classifier's "no" examples. Run before train.py.

    python scripts/fetch_skipped.py --data ../daily_arxiv_data --from 2026-01-01 --to 2026-11-24

Asks arXiv for all of astro-ph by submission date, a month at a time, and stores only papers that
were skipped on the triage page (or read but not saved in Feedly) in data/papers.db. Safe to repeat.
Papers never looked at are ignored: they are not a "no".
"""
import argparse
import time
from datetime import date, timedelta
from pathlib import Path

from db import connect
from fetch_arxiv import search
from store import Store


def months(start, end):
    while start <= end:
        last = min((start.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1), end)
        yield start, last
        start = last + timedelta(days=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--from", dest="start", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    ap.add_argument("--to", dest="end", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    args = ap.parse_args()
    con, store = connect(), Store(args.data)
    # The data repo's skips include the Feedly ones that were really looked at
    wanted = set(store.skips()) - set(store.papers())
    total = 0
    for n, (first, last) in enumerate(months(args.start, args.end)):
        if n:
            time.sleep(4)
        rows = [r for r in search(first, last) if r[0] in wanted]
        with con:
            con.executemany(f"INSERT OR REPLACE INTO papers VALUES ({','.join('?' * 12)})", rows)
        total += len(rows)
        print(f"{first:%Y-%m}: {len(rows)} skipped papers stored, {total} so far", flush=True)


if __name__ == "__main__":
    main()
