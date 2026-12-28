#!/usr/bin/env python3
"""One-time: turn data/papers.db (Feedly import) into the private repo's text files.

    python scripts/seed_data.py --data ../daily_arxiv_data [--skips-from 2026]

Safe to repeat: papers already in the data repo are kept as they are. Papers read but not
boarded become skips from the given year on, so back-dating does not show them again. That is
done only the first time, so papers put back in the queue later are not skipped again.
"""
import argparse
from pathlib import Path

from db import connect
from latex import to_text
from store import Store, year_of


def stamp(iso):
    return iso[:19] + "Z"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--skips-from", default="2026", metavar="YEAR")
    args = ap.parse_args()
    store, con = Store(args.data), connect()
    papers, skips, known = store.papers(), store.skips(), store.settings["boards"]

    boards, added = {}, {}
    for i, b, at in con.execute("SELECT arxiv_id, board, added_at FROM paper_boards JOIN boards "
                                "ON board = name WHERE kind = 'topic'"):
        if b not in known:
            raise SystemExit(f"Board {b!r} is not in settings.json")
        boards.setdefault(i, []).append(b)
        added[i] = min(added.get(i, "9999"), stamp(at))
    new = 0
    for i, title, authors, abstract, cats, prim in con.execute(
            "SELECT arxiv_id, title, authors, abstract, categories, primary_category FROM papers"):
        if i in boards and i not in papers and i not in skips:
            papers[i] = {"id": i, "title": to_text(title), "authors": to_text(authors),
                         "abstract": to_text(abstract), "categories": cats or "", "primary": prim or "",
                         "boards": sorted(boards[i]), "star": False, "added": added[i]}
            new += 1
    saved = {i for i, in con.execute("SELECT arxiv_id FROM paper_boards")}
    first = not skips
    for i, at in con.execute("SELECT arxiv_id, read_at FROM feedly_read") if first else ():
        if year_of(i) >= args.skips_from and i not in saved and i not in papers and i not in skips:
            skips[i] = {"id": i, "at": stamp(at)}
    store.save_papers(papers)
    store.save_skips(skips)
    print(f"{new} papers added, {len(papers)} in total, {len(skips)} skips")
    missing = len(set(boards) - set(papers) - set(skips))
    if missing:
        print(f"{missing} boarded papers have no metadata yet: finish fetch_arxiv.py, then run this again")


if __name__ == "__main__":
    main()
