#!/usr/bin/env python3
"""Apply submitted choices (decisions/*.json) to papers, skips and the queue.

    python scripts/merge_decisions.py --data ../daily_arxiv_data

Each file is {"submitted": time, "decisions": [{"id", "boards": [...], "star": bool}]}.
No boards and no star means skip. {"id", "requeue": true} puts a skipped paper back in the queue.
{"id", "edit": true, "boards", "star"} replaces the choices of a saved paper; with no boards and no
star it is removed. Files are applied in name (time) order, then deleted; applying one twice gives the same result.
Apart from edits, a paper that is already saved never loses anything, because a second device may have submitted
from an old list: a skip leaves it alone, and new boards or a star are added to what it has.

A file may also have "ignore" and "unignore": bibcodes of your papers whose citations do not count.

Skips are remembered forever by number. skipped.json also keeps the full entries of recent ones,
so that the triage page can list and restore them.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import citations
from fetch_arxiv import fetch
from store import ID, Store, now

FIELDS = ("id", "title", "authors", "abstract", "categories", "primary")
KEEP_SKIPPED_DAYS = 14
BIBCODE = re.compile(r"\d{4}[\w.&]{15}")


def check(doc, boards):
    """Raise ValueError unless doc has the expected shape."""
    if not isinstance(doc, dict) or not isinstance(doc.get("decisions"), list):
        raise ValueError("no decisions list")
    for key in ("ignore", "unignore"):
        if not isinstance(doc.get(key, []), list) or not all(BIBCODE.fullmatch(str(b)) for b in doc.get(key, [])):
            raise ValueError(f"bad bibcode in {key}")
    for d in doc["decisions"]:
        if not isinstance(d, dict) or not ID.fullmatch(str(d.get("id"))):
            raise ValueError(f"bad arXiv number in {d!r}")
        if d.get("requeue") is True:
            continue
        if not isinstance(d.get("boards"), list) or not all(b in boards for b in d["boards"]):
            raise ValueError(f"unknown board in {d!r}")
        if not isinstance(d.get("star", False), bool):
            raise ValueError(f"bad star in {d!r}")


def star_date(new, old, when):
    """The time of the star: kept from before if it already had one, None without a star."""
    if not new:
        return None
    return (old.get("starred") or old["added"]) if old.get("star") else when


def merge(store, lookup=fetch):
    papers, skips, boards = store.papers(), store.skips(), store.settings["boards"]
    queue = {p["id"]: p for p in store.queue()}
    recent = {p["id"]: p for p in store.read_json("skipped.json", {"papers": []})["papers"]}
    ignored, rejected = set(store.read_json("citation_ignore.json", [])), set()
    done, bad, counts = [], [], {"boarded": 0, "skipped": 0, "requeued": 0, "edited": 0}
    for path in sorted((store.root / "decisions").glob("*.json")):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
            check(doc, boards)
        except ValueError as err:           # includes malformed JSON
            bad.append(f"{path.name}: {err}")
            continue
        when = str(doc.get("submitted") or now())
        wanted = [d["id"] for d in doc["decisions"]
                  if not d.get("edit") and (d.get("requeue") or d["boards"] or d.get("star"))]
        # Normally still at hand; ask arXiv only for a paper that was skipped long ago
        lost = [i for i in wanted if i not in queue and i not in papers and i not in recent]
        found = {r[0]: dict(zip(("id", "title", "authors", "abstract", "categories", "primary"), r))
                 for r in lookup(lost)} if lost else {}
        if set(lost) - set(found):
            bad.append(f"{path.name}: no metadata for {sorted(set(lost) - set(found))}")
            continue
        ignored = (ignored | set(doc.get("ignore", []))) - set(doc.get("unignore", []))
        for d in doc["decisions"]:
            i = d["id"]
            if d.get("edit"):
                old = papers.get(i)
                if not old:                     # removed meanwhile on another device
                    continue
                if d["boards"] or d.get("star"):
                    papers[i] = {**old, "boards": sorted(set(d["boards"])), "star": d.get("star", False),
                                 "starred": star_date(d.get("star"), old, when)}
                else:
                    del papers[i]
                    rejected.add(i)
                    recent[i] = {**{k: old[k] for k in FIELDS}, "type": "restored", "skipped": when}
                    skips[i] = {"id": i, "at": when}
                counts["edited"] += 1
            elif d.get("requeue"):
                if i in papers or i in queue:
                    continue
                src = recent.pop(i, None) or {**found[i], "type": "restored"}
                queue[i] = {**{k: v for k, v in src.items() if k != "skipped"}, "queued": now()}
                skips.pop(i, None)
                counts["requeued"] += 1
            elif d["boards"] or d.get("star"):
                old = papers.get(i, {})
                src = old or queue.get(i) or recent.get(i) or found[i]
                papers[i] = {**{k: src.get(k) or "" for k in FIELDS},
                             "boards": sorted({*d["boards"], *old.get("boards", [])}),
                             "star": d.get("star", False) or old.get("star", False),
                             "starred": star_date(d.get("star") or old.get("star"), old, when),
                             "added": old.get("added") or when}
                skips.pop(i, None)
                recent.pop(i, None)
                queue.pop(i, None)
                counts["boarded"] += 1
            elif i in papers:
                queue.pop(i, None)
            else:
                entry = queue.pop(i, None)
                if entry:
                    recent[i] = {**entry, "skipped": when}
                    if entry.get("cites"):
                        rejected.add(i)
                skips[i] = {"id": i, "at": when}
                counts["skipped"] += 1
        done.append(path)
    if done:
        store.save_papers(papers)
        store.save_skips(skips)
        store.save_queue(list(queue.values()))
        since = (datetime.now(timezone.utc) - timedelta(days=KEEP_SKIPPED_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        store.write_json("skipped.json", {"papers": sorted(
            (p for p in recent.values() if p["skipped"] >= since),
            key=lambda p: (p["skipped"], p["id"]), reverse=True)})
        known = store.read_json("citations.json", {})
        if rejected & set(known):           # you knew it cites you, so the monthly check leaves it alone
            for i in rejected & set(known):
                known[i]["checked"] = now()
            store.write_json("citations.json", known)
        if sorted(ignored) != store.read_json("citation_ignore.json", []):
            store.write_json("citation_ignore.json", sorted(ignored))
            citations.mark_queue(store)
        for path in done:                   # last, so a crash above loses nothing
            path.unlink()
    return counts, bad


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, required=True)
    counts, bad = merge(Store(ap.parse_args().data))
    print(f"{counts['boarded']} boarded, {counts['skipped']} skipped, {counts['requeued']} put back, {counts['edited']} edited")
    if bad:
        sys.exit("Left in decisions/ because of problems:\n  " + "\n  ".join(bad))


if __name__ == "__main__":
    main()
