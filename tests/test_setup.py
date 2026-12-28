"""Runs setup/setup.py against a pretend GitHub: a fake `gh` command and local git repos."""
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FAKE_GH = textwrap.dedent('''\
    #!%s
    import json, os, subprocess, sys
    from pathlib import Path
    H = Path(os.environ["FAKE_HUB"]); a = sys.argv[1:]
    S = json.loads((H / "state").read_text()) if (H / "state").exists() else {"repos": {}, "secrets": {}, "runs": 0, "keys": []}
    text = "" if sys.stdin.isatty() or "set" not in a else sys.stdin.read()
    with open(H / "calls", "a") as f: f.write(json.dumps(a) + "\\n")
    def end(out="", code=0):
        (H / "state").write_text(json.dumps(S)); print(out); sys.exit(code)
    def opt(name): return a[a.index(name) + 1]
    def new(repo, **kw):
        S["repos"][repo] = {"full_name": repo, "private": False, "description": "", "parent": None, **kw}
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(H / (repo + ".git"))], check=True)
    if a[:2] == ["auth", "status"]: end("Token scopes: 'repo', 'workflow'")
    if a[:2] == ["repo", "create"]: new(a[2], private="--private" in a, description=opt("--description")); end()
    if a[:2] == ["repo", "fork"]: new("alice/" + opt("--fork-name"), parent={"full_name": a[2]}); end()
    if a[:2] == ["repo", "deploy-key"]: S["keys"].append(opt("-R")); end()
    if a[:2] == ["secret", "list"]: end("\\n".join(S["secrets"]))
    if a[:2] == ["secret", "set"]: S["secrets"][a[2]] = len(text); end()
    if a[:2] == ["workflow", "run"]: S["runs"] += 1; end()
    if a[:2] == ["run", "list"]: end(S["runs"] or "")
    if a[:2] == ["run", "watch"]: end()
    path = next(x for x in a[1:] if x.startswith(("user", "repos/")))
    if path == "user": end("7" if a[-1] == ".id" else "alice")
    if path.startswith("users/"): end({"alice": "User", "lab": "Organization"}.get(path[6:], ""), path[6:] not in ("alice", "lab"))
    p = path.split("/"); repo = S["repos"].get("/".join(p[1:3]))
    if not repo: end("", 1)
    if p[3:4] == ["branches"]: end(p[4])
    if p[3:4] == ["pages"]: end("http://alice.github.io/%%s/" %% p[2])
    value = {".full_name": repo["full_name"], ".private": str(repo["private"]).lower(), ".description": repo["description"]}
    end(value.get(a[-1], (repo["parent"] or {}).get("full_name", "")))
''')


class Setup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.hub = Path(tmp.name)
        (self.hub / "bin").mkdir()
        (self.hub / "bin" / "gh").write_text(FAKE_GH % sys.executable)
        (self.hub / "bin" / "gh").chmod(0o755)
        self.env = {**os.environ, "FAKE_HUB": str(self.hub), "PATH": f"{self.hub}/bin:{os.environ['PATH']}",
                    "HOME": str(self.hub), "DAILY_ARXIV_SETUP_WAIT": "0", "ADS_API_TOKEN": "SECRETKEY",
                    "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"url.{self.hub}/.insteadOf",
                    "GIT_CONFIG_VALUE_0": "https://github.com/"}

    def setup(self, *args, answer=""):
        r = subprocess.run([sys.executable, str(ROOT / "setup" / "setup.py"), "--name", "Alice", *args],
                           env=self.env, input=answer, capture_output=True, text=True)
        self.assertNotIn("SECRETKEY", r.stdout + r.stderr)
        self.assertNotIn("Traceback", r.stderr)
        return r

    def calls(self):
        return [json.loads(x) for x in (self.hub / "calls").read_text().splitlines()]

    def show(self, repo, path):
        return subprocess.run(["git", "--git-dir", str(self.hub / f"{repo}.git"), "show", f"main:{path}"],
                              capture_output=True, text=True, check=True, errors="replace").stdout

    def test_dry_run_and_no_change_nothing(self):
        self.assertIn("nothing was changed", self.setup("--dry-run").stdout)
        self.assertIn("Nothing was changed", self.setup(answer="n\n").stdout)
        self.assertFalse(any(c[0] in ("repo", "secret", "workflow") for c in self.calls()))

    def test_own_copy_and_repeat(self):
        args = ("--boards", "Planets; Stars, Hot; Planets", "--ads-library", "LIB", "--yes")
        r = self.setup(*args)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("https://alice.github.io/daily_arxiv/triage/", r.stdout)
        s = json.loads(self.show("alice/daily_arxiv_data", "settings.json"))
        self.assertEqual((s["code_repo"], s["public_repo"], s["data_repo"], s["boards"], s["ads_library"]),
                         ("alice/daily_arxiv", "alice/daily_arxiv", "alice/daily_arxiv_data", ["Planets", "Stars, Hot"], "LIB"))
        self.assertEqual(self.show("alice/daily_arxiv_data", ".github/workflows/update.yml"),
                         (ROOT / "data_repo/.github/workflows/update.yml").read_text())
        self.assertTrue(self.show("alice/daily_arxiv_data", "model/model.json.gz"))
        state = json.loads((self.hub / "state").read_text())
        self.assertTrue(state["repos"]["alice/daily_arxiv_data"]["private"])
        self.assertEqual(set(state["secrets"]), {"PUBLIC_DEPLOY_KEY", "ADS_API_TOKEN"})
        again = self.setup(*args)                       # nothing is made twice
        self.assertEqual(again.returncode, 0, again.stdout + again.stderr)
        made = [c[:2] for c in self.calls()]
        self.assertEqual([made.count(x) for x in (["repo", "create"], ["repo", "fork"], ["repo", "deploy-key"])], [1, 1, 1])

    def test_organization_uses_shared_code(self):
        r = self.setup("--owner", "lab", "--site-repo", "alice", "--no-starter", "--yes")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("can read the private repo", r.stdout)
        s = json.loads(self.show("lab/alice_data", "settings.json"))
        self.assertEqual((s["code_repo"], s["public_repo"]), ("alexji/daily_arxiv", "lab/alice"))
        self.assertFalse(any(c[:2] == ["repo", "fork"] for c in self.calls()))

    def test_will_not_take_over_an_unrelated_repo(self):
        subprocess.run([str(self.hub / "bin" / "gh"), "repo", "create", "alice/daily_arxiv", "--public", "--description", "mine"],
                       env=self.env, check=True, stdout=subprocess.DEVNULL)
        r = self.setup("--yes")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("already exists", r.stderr)


if __name__ == "__main__":
    unittest.main()
