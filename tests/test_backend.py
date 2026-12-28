"""Run with: python -m unittest discover tests"""
import gzip
import json
import math
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import build_site  # noqa: E402
import citations  # noqa: E402
import friends  # noqa: E402
import ingest  # noqa: E402
import predict  # noqa: E402
from latex import to_text  # noqa: E402
from merge_decisions import merge  # noqa: E402
from store import Store  # noqa: E402


def paper(i, **kw):
    return {"id": i, "title": f"T {i}", "authors": "A B, C D", "abstract": "abs", "categories": "astro-ph.GA",
            "primary": "astro-ph.GA", "type": "new", **kw}


def no_lookup(ids):
    raise AssertionError(f"unexpected arXiv request for {ids}")


def no_lookup_if_any(ids):
    return no_lookup(ids) if ids else []


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "data"
        self.dir.mkdir()
        self.store = Store(self.dir)
        self.configure()

    def configure(self, **kw):
        self.store.write_json("settings.json", {
            "name": "A <b>", "code_repo": "a/b", "public_repo": "a/b", "data_repo": "a/c",
            "ads_library": "LIB", "boards": ["Galaxies", "IMF"], **kw})

    def decide(self, name, decisions, submitted="2026-12-20T00:00:00Z"):
        (self.dir / "decisions").mkdir(exist_ok=True)
        (self.dir / "decisions" / name).write_text(json.dumps({"submitted": submitted, "decisions": decisions}))


class Latex(unittest.TestCase):
    def test_accents_outside_math_only(self):
        for tex, want in {
            r"Fern\'andez": "Fernández", r"Amor\'in": "Amorín", r"Garc\'{\i}a": "García", r"{\'E}": "É",
            r"M\"uller \"{O}": "Müller Ö", r"Fran\c{c}ois": "François", r"\v{S}ime\v cek": "Šimeček",
            r"Wo\'zniak, \L ukasz": "Woźniak, Łukasz", r"Stra\ss e": "Straße", r"S\o{}ren": "Søren",
            r"\textit{Gaia} at 5\%": "Gaia at 5%", r"$\dot{M}\,\'a$ and \'a": r"$\dot{M}\,\'a$ and á",
            r"\(\alpha\) \cite{x}": r"\(\alpha\) \cite{x}", "plain": "plain", None: "",
        }.items():
            self.assertEqual(to_text(tex), want)


class Ingest(Base):
    def test_rss_keeps_new_and_cross_only(self):
        found = ingest.parse_rss((HERE / "fixtures" / "rss.xml").read_bytes())
        self.assertEqual([p["type"] for p in found], ["new"] * 4 + ["cross"] * 2)
        for p in found:
            self.assertTrue(p["title"] and p["authors"] and p["primary"])
            self.assertNotIn("Announce Type", p["abstract"])
            self.assertRegex(p["id"], r"^\d{4}\.\d{5}$")

    def test_empty_feed_still_creates_the_queue_file(self):
        ingest.add_to_queue(self.store, [])
        self.assertTrue((self.dir / "queue.json").exists())

    def test_repeat_adds_nothing_and_known_papers_are_left_out(self):
        self.store.save_skips({"2612.00001": {"id": "2612.00001", "at": "x"}})
        found = [paper("2612.00001"), paper("2612.00002"), paper("2612.00002")]
        self.assertEqual(ingest.add_to_queue(self.store, found), 1)
        self.assertEqual(ingest.add_to_queue(self.store, found), 0)
        ingest.add_to_queue(self.store, [paper("2612.00003")])     # missed days accumulate
        self.assertEqual([p["id"] for p in self.store.queue()], ["2612.00002", "2612.00003"])

    def test_range_pages_and_retries_empty_page(self):
        def page(ids, total):
            entries = "".join(f"<entry><id>http://arxiv.org/abs/{i}v1</id><title>t</title><summary>s</summary>"
                              "<author><name>A</name></author><category term='astro-ph.GA'/></entry>" for i in ids)
            return (f"<feed xmlns='http://www.w3.org/2005/Atom' xmlns:o='http://a9.com/-/spec/opensearch/1.1/'>"
                    f"<o:totalResults>{total}</o:totalResults>{entries}</feed>").encode()
        pages, asked = [page(["2612.00001", "2612.00002"], 3), page([], 3), page(["2612.00003"], 3)], []

        def get(params):
            asked.append(params)
            return pages[len(asked) - 1]
        found = ingest.search_range(date(2026, 12, 1), date(2026, 12, 2), get=get, delay=0)
        self.assertEqual(len(found), 3)
        self.assertEqual([a["start"] for a in asked], [0, 2, 2])
        self.assertIn("submittedDate:[202612010000 TO 202612022359]", asked[0]["search_query"])


class Predict(Base):
    def test_scores_sort_and_suggest(self):
        model = {"made": "v1", "labels": ["relevance", "IMF"], "intercepts": [-1, -1],
                 "cutoffs": {"IMF": {"select": 0.8, "suggest": 0.5}},
                 "blocks": {"title": {"mass function": [1, 5, 5]}, "text": {}, "authors": {"ji a": [1, 2, 0]},
                            "categories": {}}}
        (self.dir / "model").mkdir()
        with gzip.open(self.dir / "model" / "model.json.gz", "wt") as f:
            json.dump(model, f)
        self.store.save_queue([paper("2612.00001", title="A mass function", authors="Alexander P. Ji (Chicago), B C")])
        ingest.add_to_queue(self.store, [paper("2612.00002")])      # also scores the one already waiting
        first, second = self.store.queue()
        self.assertAlmostEqual(first["relevance"], 1 / (1 + math.exp(-6)), places=3)
        self.assertEqual([(s["board"], s["select"]) for s in first["suggested"]], [("IMF", predict.PRESELECT)])
        self.assertEqual(second["suggested"], [])


class Merge(Base):
    def test_board_star_skip_and_keep(self):
        self.store.save_queue([paper(f"2612.0000{n}") for n in range(1, 5)])
        self.decide("a.json", [{"id": "2612.00001", "boards": ["IMF", "Galaxies"], "star": True},
                               {"id": "2612.00002", "boards": [], "star": False},
                               {"id": "2612.00003", "boards": [], "star": True}])
        self.assertEqual(merge(self.store, no_lookup), ({"boarded": 2, "skipped": 1, "requeued": 0, "edited": 0}, []))
        papers = self.store.papers()
        self.assertEqual(papers["2612.00001"]["boards"], ["Galaxies", "IMF"])
        self.assertTrue(papers["2612.00003"]["star"])
        self.assertEqual(set(self.store.skips()), {"2612.00002"})
        self.assertEqual([p["id"] for p in self.store.queue()], ["2612.00004"])
        self.assertEqual(list((self.dir / "decisions").iterdir()), [])

    def test_same_submission_twice_changes_nothing(self):
        self.store.save_queue([paper("2612.00001")])
        choice = [{"id": "2612.00001", "boards": ["IMF"], "star": False}]
        self.decide("a.json", choice)
        merge(self.store, no_lookup)
        before = self.store.papers()
        self.decide("b.json", choice, submitted="2026-12-25T00:00:00Z")
        merge(self.store, no_lookup)
        self.assertEqual(self.store.papers(), before)

    def test_bad_files_stay_and_good_ones_are_applied(self):
        self.store.save_queue([paper("2612.00001")])
        self.decide("a.json", [{"id": "../evil", "boards": []}])
        self.decide("b.json", [{"id": "2612.00001", "boards": ["Nonsense"]}])
        (self.dir / "decisions" / "c.json").write_text("{broken")
        self.decide("d.json", [{"id": "2612.00001", "boards": ["IMF"], "star": False}])
        _, bad = merge(self.store, no_lookup)
        self.assertEqual(len(bad), 3)
        self.assertEqual(sorted(p.name for p in (self.dir / "decisions").iterdir()), ["a.json", "b.json", "c.json"])
        self.assertIn("2612.00001", self.store.papers())

    def test_skipped_paper_can_be_boarded_later(self):
        self.store.save_skips({"2612.00001": {"id": "2612.00001", "at": "x"}})
        self.decide("a.json", [{"id": "2612.00001", "boards": ["IMF"], "star": False}])
        merge(self.store, lambda ids: [(i, "Title", "A", "abs", "astro-ph.GA", "astro-ph.GA") for i in ids])
        self.assertEqual(self.store.papers()["2612.00001"]["title"], "Title")
        self.assertEqual(self.store.skips(), {})


    def test_old_list_on_second_device_cannot_undo_a_save(self):
        self.store.save_queue([paper("2612.00001")])
        self.decide("a.json", [{"id": "2612.00001", "boards": ["IMF"], "star": True}])
        self.decide("b.json", [{"id": "2612.00001", "boards": [], "star": False}])
        merge(self.store, no_lookup)
        self.assertEqual(self.store.papers()["2612.00001"]["boards"], ["IMF"])
        self.assertEqual((self.store.skips(), self.store.queue()), ({}, []))
        self.decide("c.json", [{"id": "2612.00001", "boards": ["Galaxies"], "star": False}])
        merge(self.store, no_lookup)
        saved = self.store.papers()["2612.00001"]
        self.assertEqual((saved["boards"], saved["star"]), (["Galaxies", "IMF"], True))

    def test_edit_replaces_and_removes(self):
        self.store.save_papers({"2612.00001": {**paper("2612.00001"), "boards": ["IMF"], "star": False, "added": "x"}})
        self.decide("a.json", [{"id": "2612.00001", "edit": True, "boards": ["Galaxies"], "star": True},
                               {"id": "2612.00009", "edit": True, "boards": ["IMF"], "star": False}])
        merge(self.store, no_lookup)
        self.assertEqual(set(self.store.papers()), {"2612.00001"})
        got = self.store.papers()["2612.00001"]
        self.assertEqual((got["boards"], got["star"], got["added"], got["starred"]), (["Galaxies"], True, "x", "2026-12-20T00:00:00Z"))
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.decide("b.json", [{"id": "2612.00001", "edit": True, "boards": [], "star": False}], submitted=now)
        merge(self.store, no_lookup)
        self.assertEqual((self.store.papers(), set(self.store.skips())), ({}, {"2612.00001"}))
        self.decide("c.json", [{"id": "2612.00001", "requeue": True}], submitted=now)
        merge(self.store, no_lookup)
        self.assertNotIn("boards", self.store.queue()[0])

    def test_skip_and_put_back(self):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        old = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
        first, second = paper("2612.00001", queued="q", cites=[1]), paper("2612.00002")
        self.store.save_queue([first, second])
        skip = lambda i: [{"id": i, "boards": [], "star": False}]
        self.decide("a.json", skip("2612.00001"), submitted=now)
        self.decide("b.json", skip("2612.00002"), submitted=old)
        merge(self.store, no_lookup)
        kept = self.store.read_json("skipped.json", None)["papers"]
        self.assertEqual([p["id"] for p in kept], ["2612.00001"])       # the old one has expired
        for name in ("c.json", "d.json"):                               # the second time is harmless
            self.decide(name, [{"id": "2612.00001", "requeue": True}], submitted=now)
            merge(self.store, no_lookup)
        self.assertEqual([{**p, "queued": "q"} for p in self.store.queue()], [first])
        self.assertNotEqual(self.store.queue()[0]["queued"], "q")
        self.assertEqual(set(self.store.skips()), {"2612.00002"})
        self.assertEqual(self.store.read_json("skipped.json", None)["papers"], [])
        # Skip and put back before the job has run once
        self.decide("e.json", skip("2612.00001"), submitted=now)
        self.decide("f.json", [{"id": "2612.00001", "requeue": True}], submitted=now)
        merge(self.store, no_lookup)
        self.assertEqual([{**p, "queued": "q"} for p in self.store.queue()], [first])
        self.assertNotEqual(self.store.queue()[0]["queued"], "q")


class Citations(Base):
    def test_direct_and_resolved_matches_mark_the_queue(self):
        self.store.save_queue([paper("2612.00001"), paper("2612.00002"), paper("2612.00003")])

        def ask(q, fl, **kw):
            if q == "docs(library/LIB)":
                return [{"bibcode": "MINE", "title": ["Mine"], "author": ["Ji, A.", "X, Y", "Z, W"], "year": "2016"}]
            if q.startswith("references("):
                return [{"bibcode": "MINE"}] if "ALIAS" in q else []
            return [{"bibcode": "C1", "identifier": ["arXiv:2612.00001"], "reference": ["MINE", "O"]},
                    {"bibcode": "ALIAS", "identifier": ["arXiv:2612.00002"]},
                    {"bibcode": "C3", "identifier": ["arXiv:2612.00003"], "reference": ["O"]},
                    {"bibcode": "C4", "identifier": []}]
        self.assertEqual(citations.update(self.store, 60, ask), (2, 2, 1))
        marks = {p["id"]: [c["label"] for c in p.get("cites", [])] for p in self.store.queue()}
        self.assertEqual(marks, {"2612.00001": ["Ji et al. 2016"], "2612.00002": ["Ji et al. 2016"], "2612.00003": []})
        self.assertEqual(citations.update(self.store, 60, ask)[0], 0)

    BIG, OWN = "2026ApJS..285....9S", "2016Natur.531..610J"

    def cited(self, i, *bibcodes, **kw):
        return {i: {"id": i, "title": "t", "by": "b", "found": "2026-12-01T00:00:00Z",
                    "cites": [{"bibcode": b, "label": b, "title": b} for b in bibcodes], **kw}}

    def rows(self, ids):
        self.asked = ids
        return [(i, "T", "A", "abs", "astro-ph.GA", "astro-ph.GA") for i in ids if i != "2612.00009"]

    def test_monthly_check_queues_each_missed_paper_once(self):
        self.store.write_json("citations.json", {
            **self.cited("2612.00001", self.OWN), **self.cited("2612.00002", self.OWN, self.BIG),
            **self.cited("2612.00003", self.BIG), **self.cited("2612.00004", self.OWN),
            **self.cited("2612.00005", self.OWN), **self.cited("2612.00006", self.OWN, checked="x"),
            **self.cited("2612.00009", self.OWN)})
        self.store.write_json("citation_ignore.json", [self.BIG])
        self.store.save_skips({"2612.00001": {"id": "2612.00001", "at": "2026-12-02T00:00:00Z"}})
        self.store.save_papers({"2612.00004": paper("2612.00004", boards=["IMF"], star=False, added="x")})
        self.store.save_queue([paper("2612.00005")])
        self.assertEqual(citations.check_missed(self.store, self.rows), 2)
        self.assertEqual(self.asked, ["2612.00001", "2612.00002", "2612.00009"])
        queue = {p["id"]: p for p in self.store.queue()}
        self.assertEqual(set(queue), {"2612.00001", "2612.00002", "2612.00005"})
        self.assertEqual(queue["2612.00001"]["skipped_before"], "2026-12-02T00:00:00Z")
        self.assertEqual([c["bibcode"] for c in queue["2612.00002"]["cites"]], [self.OWN])
        self.assertEqual(self.store.skips(), {})
        self.decide("a.json", [{"id": i, "boards": [], "star": False} for i in queue])
        merge(self.store, no_lookup)
        self.assertEqual(citations.check_missed(self.store, self.rows), 1)     # was waiting without a mark
        self.assertEqual(self.asked, ["2612.00005", "2612.00009"])

    def test_skipping_a_marked_paper_is_final(self):
        self.store.write_json("citations.json", self.cited("2612.00001", self.OWN))
        self.store.save_queue([paper("2612.00001")])
        citations.mark_queue(self.store)
        self.decide("a.json", [{"id": "2612.00001", "boards": [], "star": False}])
        merge(self.store, no_lookup)
        self.assertEqual(citations.check_missed(self.store, no_lookup_if_any), 0)

    def test_ignore_and_unignore(self):
        self.store.write_json("citations.json", self.cited("2612.00001", self.BIG))
        self.store.save_queue([paper("2612.00001")])
        citations.mark_queue(self.store)
        for n, (key, marked) in enumerate((("ignore", False), ("unignore", True))):
            (self.dir / "decisions").mkdir(exist_ok=True)
            (self.dir / "decisions" / f"{n}.json").write_text(json.dumps({"decisions": [], key: [self.BIG]}))
            self.assertEqual(merge(self.store, no_lookup)[1], [])
            self.assertEqual("cites" in self.store.queue()[0], marked)
        (self.dir / "decisions" / "z.json").write_text(json.dumps({"decisions": [], "ignore": ["../x"]}))
        self.assertEqual(len(merge(self.store, no_lookup)[1]), 1)

    def test_new_copy_does_not_count_old_papers_as_missed(self):
        def ask(q, fl, **kw):
            if q.startswith("docs("):
                return [{"bibcode": self.OWN}]
            return [{"bibcode": "C1", "identifier": ["arXiv:2612.00001"], "reference": [self.OWN]}]
        citations.update(self.store, 60, ask)
        self.assertEqual(citations.check_missed(self.store, no_lookup_if_any), 0)


class Friends(Base):
    ago = staticmethod(lambda days: (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ"))

    def sites(self, **files):
        def get(url):
            doc = files[url.split("//")[1].split(".")[0]]
            if isinstance(doc, Exception):
                raise doc
            return doc
        return get

    def setUp(self):
        super().setUp()
        self.configure(friends=[{"name": "Al", "site": "https://al.x/"}, {"name": "Bo", "site": "https://bo.x"}])

    def test_collect_unstar_and_outage(self):
        self.store.save_queue([paper("2612.00001")])
        star = lambda i, d: {"id": i, "starred": self.ago(d)}
        rows = lambda ids: [(i, r"Fern\'andez", "A", "abs", "astro-ph.GA", "astro-ph.GA") for i in ids if i != "2612.00404"]
        n, bad = friends.update(self.store, self.sites(al=[star("2612.00001", 1), star("2612.00002", 2), star("2612.00404", 1)],
                                                       bo=[star("2612.00001", 3)]), rows)
        self.assertEqual((n, len(bad)), (2, 1))
        known = self.store.read_json("friends.json", None)
        self.assertEqual(set(known["2612.00001"]["by"]), {"Al", "Bo"})
        self.assertEqual(known["2612.00002"]["title"], "Fernández")
        self.assertEqual([p["id"] for p in self.store.queue()], ["2612.00001"])         # queue untouched
        n, bad = friends.update(self.store, self.sites(al=[], bo=OSError("down")), no_lookup)
        self.assertEqual(self.store.read_json("friends.json", None)["2612.00001"]["by"].keys(), {"Bo"})
        self.assertEqual((n, len(bad)), (1, 1))
        self.configure(friends=[])
        self.assertEqual(friends.update(self.store, self.sites(), no_lookup)[0], 0)

    def test_old_star_is_kept_and_bad_files_are_refused(self):
        self.store.write_json("friends.json", {"2601.00001": {**{k: "x" for k in friends.FIELDS}, "id": "2601.00001",
                                                              "by": {"Al": self.ago(60)}}})
        for junk in ({}, [{"id": "<script>", "starred": self.ago(1)}], [{"id": "2612.00001", "starred": "soon"}],
                     [{"id": "2612.00001", "starred": self.ago(1)}] * 201):
            n, bad = friends.update(self.store, self.sites(al=[], bo=junk), no_lookup)
            self.assertEqual((n, len(bad)), (1, 1))

    def test_shown_in_journal_club_with_names(self):
        old = {**paper("2501.00001"), "boards": ["IMF"], "star": False, "added": self.ago(300)}
        self.store.save_papers({"2501.00001": old})
        entry = lambda i, who: {**{k: "x" for k in friends.FIELDS}, "id": i, "by": who}
        self.store.write_json("friends.json", {
            "2501.00001": entry("2501.00001", {"Al": self.ago(1)}), "2612.00002": entry("2612.00002", {"Bo": self.ago(2)}),
            "2612.00003": entry("2612.00003", {"Bo": self.ago(2)}), "2610.00004": entry("2610.00004", {"Bo": self.ago(60)})})
        self.configure(hidden=["2612.00003"])
        out = self.dir.parent / "site"
        read = lambda name: json.loads((out / "data" / name).read_text())
        build_site.build(self.store, out)
        self.assertEqual([(p["id"], p["by"]) for p in read("recent.json")], [("2501.00001", ["Al"]), ("2612.00002", ["Bo"])])
        self.assertEqual({p["id"] for p in read("friends.json")}, {"2612.00002", "2610.00004"})
        self.assertEqual((len(read("all.json")), read("stars.json")), (1, []))
        # I star the old paper from the Saved view: it joins this month and is shared with others
        self.decide("a.json", [{"id": "2501.00001", "edit": True, "boards": ["IMF"], "star": True}], submitted=self.ago(0))
        merge(self.store, no_lookup)
        build_site.build(self.store, out)
        self.assertEqual([s["id"] for s in read("stars.json")], ["2501.00001"])
        self.assertIn("A &lt;b&gt;", (out / "index.html").read_text())
        self.assertNotIn("{{", (out / "index.html").read_text())


class Site(Base):
    def test_nothing_private_is_published(self):
        stamp = lambda days: (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        base = {"boards": ["IMF"], "star": False, "SECRET": "SECRET"}
        self.store.save_papers({"2612.00001": paper("2612.00001", added=stamp(2), **base),
                                "2501.00001": paper("2501.00001", added=stamp(300), **base)})
        self.store.save_skips({"2612.77777": {"id": "2612.77777", "at": "x"}})
        self.store.save_queue([paper("2612.88888", relevance=0.5)])
        self.store.write_json("skipped.json", {"papers": [paper("2612.66666", skipped="x")]})
        self.store.write_json("citations.json", {"2612.99999": {"id": "2612.99999"}})
        out = self.dir.parent / "site"
        self.assertEqual(build_site.build(self.store, out), 2)
        text = "".join(p.read_text(encoding="utf-8") for p in (out / "data").rglob("*.json"))
        for private in ("SECRET", "2612.77777", "2612.88888", "2612.66666", "2612.99999", "relevance"):
            self.assertNotIn(private, text)
        self.assertEqual([p["id"] for p in json.loads((out / "data/recent.json").read_text())], ["2612.00001"])
        self.assertEqual(len(json.loads((out / "data/all.json").read_text())), 2)

    def test_refuses_to_overwrite_a_foreign_folder(self):
        out = self.dir.parent / "other"
        out.mkdir()
        (out / "keep.txt").write_text("x")
        with self.assertRaises(SystemExit):
            build_site.build(self.store, out)
        self.assertTrue((out / "keep.txt").exists())


if __name__ == "__main__":
    unittest.main()
