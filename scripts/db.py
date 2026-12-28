"""SQLite schema shared by the scripts. Primary key everywhere: version-less arXiv id."""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "papers.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS papers (
    arxiv_id         TEXT PRIMARY KEY,
    title            TEXT,
    authors          TEXT,   -- comma-separated
    abstract         TEXT,
    categories       TEXT,   -- space-separated, e.g. "astro-ph.GA astro-ph.SR"
    primary_category TEXT,
    published        TEXT,   -- v1 date
    updated          TEXT,
    comment          TEXT,
    journal_ref      TEXT,
    doi              TEXT,
    fetched_at       TEXT
);
CREATE TABLE IF NOT EXISTS boards (
    name TEXT PRIMARY KEY,
    kind TEXT NOT NULL       -- 'topic' = one of the 17 boards; 'meta' = Saved For Later / Unsaved
);
CREATE TABLE IF NOT EXISTS paper_boards (
    arxiv_id TEXT NOT NULL,
    board    TEXT NOT NULL REFERENCES boards(name),
    added_at TEXT,
    source   TEXT NOT NULL,  -- 'feedly' or 'web'
    PRIMARY KEY (arxiv_id, board)
);
CREATE TABLE IF NOT EXISTS feedly_read (  -- everything opened/marked read: source of negatives
    arxiv_id TEXT PRIMARY KEY,
    title    TEXT,
    read_at  TEXT
);
CREATE TABLE IF NOT EXISTS fetch_missing ( -- ids arXiv returned nothing for
    arxiv_id TEXT PRIMARY KEY,
    tried_at TEXT
);
"""


def connect(path=DB_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=60)
    con.executescript(SCHEMA)
    return con
