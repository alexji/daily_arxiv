#!/usr/bin/env python3
"""Load the Feedly export (boards + read history) into data/papers.db. Safe to re-run.

    python scripts/import_feedly.py [path/to/feedly-...-archive]
"""
import html
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from db import ROOT, connect

LINK = re.compile(r'<A HREF="([^"]*)" ADD_DATE="(\d*)"[^>]*>(.*?)</A>', re.S)
ARXIV = re.compile(
    r"(?:arxiv\.org/(?:abs|pdf|html)/|arXiv\.org:|arXiv:)"
    r"(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})", re.I)
SUFFIX = re.compile(r"\.?\s*\(arXiv:[^)]*\)\s*$")
META = {"Saved For Later", "Unsaved"}


def entries(path):
    """Yield (arxiv_id, iso_date, title) for each arXiv link in a bookmark file."""
    for url, stamp, title in LINK.findall(path.read_text(encoding="utf-8")):
        title = html.unescape(title)
        m = ARXIV.search(html.unescape(url)) or ARXIV.search(title)
        if m:
            when = datetime.fromtimestamp(int(stamp), timezone.utc).isoformat() if stamp else None
            yield m.group(1), when, SUFFIX.sub("", title).strip()


def main():
    if len(sys.argv) > 1:
        root = Path(sys.argv[1])
    else:
        found = sorted(ROOT.glob("feedly-*-archive"))
        if not found:
            sys.exit("No feedly-*-archive directory found")
        root = found[-1]
    con = connect()
    with con:
        for f in sorted((root / "my boards").glob("board-*-bookmarks.html")):
            name = f.name[len("board-"):-len("-bookmarks.html")]
            con.execute("INSERT OR IGNORE INTO boards VALUES (?,?)",
                        (name, "meta" if name in META else "topic"))
            con.executemany("INSERT OR IGNORE INTO paper_boards VALUES (?,?,?,'feedly')",
                            ((i, name, when) for i, when, _ in entries(f)))
        for f in sorted((root / "read").glob("read-*-bookmarks.html")):
            con.executemany("INSERT OR IGNORE INTO feedly_read VALUES (?,?,?)",
                            ((i, title, when) for i, when, title in entries(f)))
    for name, kind, n in con.execute(
            "SELECT name, kind, COUNT(arxiv_id) FROM boards LEFT JOIN paper_boards ON board=name "
            "GROUP BY name ORDER BY kind DESC, name"):
        print(f"{n:6d}  {name}{'  (meta)' if kind == 'meta' else ''}")
    print("unique papers on topic boards:", con.execute(
        "SELECT COUNT(DISTINCT arxiv_id) FROM paper_boards JOIN boards ON board=name "
        "WHERE kind='topic'").fetchone()[0])
    print("read history:", con.execute("SELECT COUNT(*) FROM feedly_read").fetchone()[0])


if __name__ == "__main__":
    main()
