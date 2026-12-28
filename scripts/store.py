"""Read and write the private data repo (plain text files, see PLAN.md).

papers/YYYY.jsonl and skips/YYYY.jsonl are sharded by the year in the arXiv number.
"""
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ID = re.compile(r"\d{4}\.\d{4,5}|[a-z\-]+(\.[A-Z]{2})?/\d{7}")
REPO = re.compile(r"[\w.-]+/[\w.-]+")
# Used where settings.json says nothing
DEFAULTS = {"home": "/", "ads_library": "", "giscus": None, "friends": [], "hidden": []}
REQUIRED = ("name", "code_repo", "public_repo", "data_repo", "boards")


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def year_of(arxiv_id):
    yy = int(arxiv_id.split("/")[-1][:2])
    return str(1900 + yy if yy > 90 else 2000 + yy)


def _write(path, text):
    """Write through a temporary file so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


class Store:
    def __init__(self, root):
        self.root = Path(root)
        if not self.root.is_dir():
            raise SystemExit(f"Data directory not found: {self.root}")

    @property
    def settings(self):
        """settings.json with defaults filled in. Everything personal is there, not in the code."""
        s = {**DEFAULTS, **self.read_json("settings.json", {})}
        missing = [k for k in REQUIRED if not s.get(k)]
        if missing:
            raise SystemExit(f"{self.root}/settings.json lacks: {', '.join(missing)}")
        for key in ("code_repo", "public_repo", "data_repo"):
            if not REPO.fullmatch(s[key]):
                raise SystemExit(f"settings.json: {key} should look like owner/name")
        return s

    def read_json(self, name, default):
        p = self.root / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    def write_json(self, name, obj):
        _write(self.root / name, json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n")

    def _load(self, kind):
        out = {}
        for p in sorted((self.root / kind).glob("*.jsonl")):
            # split on \n only: splitlines() would also break on characters like U+2028
            for line in p.read_text(encoding="utf-8").split("\n"):
                if line.strip():
                    rec = json.loads(line)
                    out[rec["id"]] = rec
        return out

    def _save(self, kind, records):
        shards = {}
        for rec in records.values():
            shards.setdefault(year_of(rec["id"]), []).append(rec)
        for p in (self.root / kind).glob("*.jsonl"):
            if p.stem not in shards:
                p.unlink()
        for year, recs in shards.items():
            text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                           for r in sorted(recs, key=lambda r: r["id"]))
            p = self.root / kind / f"{year}.jsonl"
            if not p.exists() or p.read_text(encoding="utf-8") != text:
                _write(p, text)

    def papers(self):
        return self._load("papers")

    def save_papers(self, papers):
        self._save("papers", papers)

    def skips(self):
        return self._load("skips")

    def save_skips(self, skips):
        self._save("skips", skips)

    def queue(self):
        return self.read_json("queue.json", {"papers": []})["papers"]

    def save_queue(self, papers):
        self.write_json("queue.json", {"papers": papers})
