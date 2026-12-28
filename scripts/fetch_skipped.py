#!/usr/bin/env python3
"""Fetch metadata for papers I read in Feedly but never saved: the classifier's "no" examples.

    python scripts/fetch_skipped.py --from 2026-01-01 --to 2026-11-24

Asks arXiv for all of astro-ph by submission date, a month at a time, and stores only the
skipped papers. Safe to repeat. Papers I never opened are ignored: they are not a "no".
"""
import argparse
import time
from datetime import date, timedelta

from db import connect
from fetch_arxiv import search


def months(start, end):
    while start <= end:
        last = min((start.replace(day=1) + timedelta(days=32)).replace(day=1) - timedelta(days=1), end)
        yield start, last
        start = last + timedelta(days=1)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="start", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    ap.add_argument("--to", dest="end", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    args = ap.parse_args()
    con = connect()
    # Reading after the end date is left out: those papers were not really looked at
    wanted = {r[0] for r in con.execute(
        "SELECT arxiv_id FROM feedly_read WHERE read_at <= ? "
        "AND arxiv_id NOT IN (SELECT arxiv_id FROM paper_boards)", (f"{args.end}T23:59:59",))}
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
