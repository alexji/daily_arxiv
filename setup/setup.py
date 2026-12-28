#!/usr/bin/env python3
"""Set up your own daily_arxiv: a public website and a private data repo in your GitHub account.

    python setup/setup.py --name "Alice Smith" --boards "Exoplanets; Stellar Activity; Methods" --dry-run

Shows the plan and asks before changing anything. Safe to run again: finished steps are skipped.
Needs git, ssh-keygen and the GitHub command line tool (https://cli.github.com), signed in.
See CLAUDE.md in this folder for the full guide.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPSTREAM = "alexji/daily_arxiv"
SITE_NOTE = "Website made by daily_arxiv"
WAIT = float(os.environ.get("DAILY_ARXIV_SETUP_WAIT", 5))      # seconds between checks


def run(*cmd, text=None, ok=False, cwd=None):
    """Run a command and return its output. With ok=True, return None on failure instead of stopping."""
    r = subprocess.run(cmd, input=text, capture_output=True, text=True, cwd=cwd)
    if r.returncode == 0:
        return r.stdout.strip()
    if ok:
        return None
    sys.exit(f"\nThis step failed: {' '.join(cmd[:4])} ...\n{r.stderr.strip()}\n"
             "Fix the problem and run the same command again; finished steps are skipped.")


def gh(*args, **kw):
    return run("gh", *args, **kw)


def git(*args, cwd=None, **kw):
    # Borrow gh's sign-in for this command only, without changing your git settings
    return run("git", "-c", "credential.helper=", "-c", "credential.helper=!gh auth git-credential",
               *args, cwd=cwd, **kw)


def info(repo, field):
    return gh("api", f"repos/{repo}", "--jq", field, ok=True)


def wait_for(what, check, tries=24):
    for _ in range(tries):
        found = check()
        if found:
            return found
        time.sleep(WAIT)
    sys.exit(f"\nGave up waiting for {what}. Run the same command again in a few minutes.")


def ads_key():
    for name in ("ADS_API_TOKEN", "ADS_DEV_KEY"):
        if os.environ.get(name, "").strip():
            return os.environ[name].strip()
    for name in ("dev_key", "token"):
        path = Path.home() / ".ads" / name
        if path.exists():
            return path.read_text().strip()
    return None


def parse_args():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", required=True, help="your name, shown on the website")
    ap.add_argument("--boards", help='your categories, separated by ";" (default: the same as Alex\'s)')
    ap.add_argument("--ads-library", default="", metavar="ID",
                    help="ADS library of your papers, to see who cites them (the last part of its web address)")
    ap.add_argument("--owner", help="GitHub account or organization (default: yours)")
    ap.add_argument("--site-repo", default="daily_arxiv", help="name of the public repo")
    ap.add_argument("--data-repo", help="name of the private repo (default: SITE_REPO_data)")
    ap.add_argument("--shared-code", action="store_true",
                    help="use Alex's code directly instead of your own copy; you get updates by "
                         "themselves but cannot change the pages. Always so in an organization")
    ap.add_argument("--no-starter", action="store_true", help="do not sort by Alex's classifier")
    ap.add_argument("--days", type=int, default=5, help="start with papers from this many past days")
    ap.add_argument("--dry-run", action="store_true", help="show the plan and stop")
    ap.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = ap.parse_args()
    default = json.loads((HERE / "boards.json").read_text(encoding="utf-8"))
    boards = [b.strip() for b in args.boards.split(";")] if args.boards else default
    args.boards = list(dict.fromkeys(b for b in boards if b))
    if not args.boards:
        ap.error("--boards is empty")
    if not 1 <= args.days <= 60:
        ap.error("--days must be between 1 and 60")
    return args


def make_site_repo(site, args):
    if args.shared_code:
        if info(site, ".full_name"):
            if info(site, ".description") != SITE_NOTE:
                sys.exit(f"{site} already exists and is something else. Choose another --site-repo.")
            return print(f"  {site} exists")
        gh("repo", "create", site, "--public", "--add-readme", "--description", SITE_NOTE)
    else:
        if info(site, ".full_name"):
            if info(site, ".parent.full_name // \"\"") != UPSTREAM:
                sys.exit(f"{site} already exists and is not a copy of {UPSTREAM}. Choose another --site-repo.")
            return print(f"  {site} exists")
        gh("repo", "fork", UPSTREAM, "--clone=false", "--default-branch-only", "--fork-name", args.site_repo)
    wait_for(site, lambda: gh("api", f"repos/{site}/branches/main", "--jq", ".name", ok=True))
    print(f"  {site} created")


def fill_data_repo(data, settings, args, user):
    if not info(data, ".full_name"):
        gh("repo", "create", data, "--private", "--description", "Private data for daily_arxiv")
        wait_for(data, lambda: info(data, ".full_name"))
    if info(data, ".private") != "true":
        sys.exit(f"{data} exists but is public. It would show what you skip. Choose another --data-repo.")
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "data"
        git("clone", "-q", f"https://github.com/{data}.git", str(repo))
        if not any(p.name != ".git" for p in repo.iterdir()):
            git("checkout", "-q", "-B", "main", cwd=repo)
        if (repo / "settings.json").exists():
            print("  settings.json is already there; leaving it as it is")
        else:
            (repo / "settings.json").write_text(json.dumps(settings, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        shutil.copytree(HERE.parent / "data_repo", repo, dirs_exist_ok=True)
        model = repo / "model" / "model.json.gz"
        if not args.no_starter and not model.exists():
            model.parent.mkdir(exist_ok=True)
            shutil.copy(HERE / "starter_model.json.gz", model)
        (repo / ".gitignore").write_text(".DS_Store\n")
        git("add", "-A", cwd=repo)
        if git("diff", "--cached", "--quiet", cwd=repo, ok=True) is None:
            number = gh("api", "user", "--jq", ".id")
            git("-c", f"user.name={user}", "-c", f"user.email={number}+{user}@users.noreply.github.com",
                "commit", "-q", "-m", "Set up daily_arxiv", cwd=repo)
            git("push", "-q", "origin", "HEAD:main", cwd=repo)
    print(f"  {data} is ready (private)")


def make_keys(site, data, args):
    have = (gh("secret", "list", "-R", data, "--json", "name", "--jq", ".[].name") or "").split()
    if "PUBLIC_DEPLOY_KEY" not in have:
        with tempfile.TemporaryDirectory() as tmp:         # the key exists on this computer only for a moment
            key = Path(tmp) / "key"
            run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "daily_arxiv publish", "-f", str(key))
            gh("repo", "deploy-key", "add", f"{key}.pub", "-R", site, "--allow-write", "-t", "Publish daily_arxiv")
            gh("secret", "set", "PUBLIC_DEPLOY_KEY", "-R", data, text=key.read_text())
    print("  publishing key is ready")
    if args.ads_library and "ADS_API_TOKEN" not in have:
        key = ads_key()
        if key:
            gh("secret", "set", "ADS_API_TOKEN", "-R", data, text=key)
            print("  ADS key stored as an encrypted secret")
        else:
            print(f"  No ADS key found on this computer. Get one at https://ui.adsabs.harvard.edu/user/settings/token\n"
                  f"  then run this and paste it:  gh secret set ADS_API_TOKEN -R {data}")


def first_run(data, args):
    last = lambda: gh("run", "list", "-R", data, "-w", "update.yml", "-L", "1", "--json", "databaseId",
                      "--jq", ".[0].databaseId // \"\"", ok=True)
    before = last()
    end = date.today()
    start = end - timedelta(days=args.days)
    # GitHub needs a moment to notice a new workflow file
    wait_for("GitHub to accept the job", lambda: gh(
        "workflow", "run", "update.yml", "-R", data, "-f", f"from={start}", "-f", f"to={end}", ok=True) is not None)
    number = wait_for("the job to start", lambda: (last() or before) != before and last())
    print(f"  running: https://github.com/{data}/actions/runs/{number}")
    if gh("run", "watch", number, "-R", data, "--exit-status", "--interval", "10", ok=True) is None:
        print("  The job reported a problem; open the link above to see it. If arXiv was busy (error 429),\n"
              "  it fixes itself: the job runs again every night.")
    else:
        print("  finished")


def publish(site):
    if not gh("api", f"repos/{site}/branches/gh-pages", "--jq", ".name", ok=True):
        sys.exit(f"The website has not been published yet. Check the job above, then run this command again.")
    # Both may already be done, which GitHub reports as an error
    gh("api", "-X", "POST", f"repos/{site}/pages", "-f", "source[branch]=gh-pages", "-f", "source[path]=/", ok=True)
    address = wait_for("the website", lambda: gh("api", f"repos/{site}/pages", "--jq", ".html_url", ok=True))
    gh("api", "-X", "PUT", f"repos/{site}/pages", "-F", "https_enforced=true", ok=True)
    return address.replace("http://", "https://").rstrip("/") + "/"


def main():
    args = parse_args()
    for tool in ("git", "gh", "ssh-keygen"):
        if not shutil.which(tool):
            sys.exit(f"{tool} is not installed. GitHub's tool gh is at https://cli.github.com")
    user = gh("api", "user", "--jq", ".login", ok=True)
    if not user:
        sys.exit("Not signed in to GitHub. Run:  gh auth login -s repo,workflow")
    if "workflow" not in (gh("auth", "status", ok=True) or ""):
        sys.exit("gh needs permission to add the nightly job. Run:  gh auth refresh -s repo,workflow")
    owner = args.owner or user
    kind = gh("api", f"users/{owner}", "--jq", ".type", ok=True)
    if not kind:
        sys.exit(f"There is no GitHub account called {owner}")
    if kind == "Organization":
        args.shared_code = True         # an organization can hold only one fork of a repo
    elif owner != user:
        sys.exit(f"You are signed in as {user}; repos can only be made there or in an organization")
    if owner == UPSTREAM.split("/")[0] and not args.shared_code:
        sys.exit("You cannot fork your own repo. Use --shared-code with another --site-repo.")
    site = f"{owner}/{args.site_repo}"
    data = f"{owner}/{args.data_repo or args.site_repo + '_data'}"
    settings = {
        "name": args.name, "home": "./", "code_repo": UPSTREAM if args.shared_code else site,
        "public_repo": site, "data_repo": data, "ads_library": args.ads_library, "giscus": None,
        "boards": args.boards, "friends": [], "hidden": [],
    }
    print(f"""
Plan
  Public repo    {site}  ({'website only, using ' + UPSTREAM + "'s code" if args.shared_code else 'your own copy of ' + UPSTREAM})
  Private repo   {data}  (what you save and skip, settings, nightly job)
  Categories     {'; '.join(args.boards)}
  Citations      {'ADS library ' + args.ads_library if args.ads_library else 'off'}
  Sorting        {'by arXiv category' if args.no_starter else "Alex's classifier, until you train your own"}
  First papers   the last {args.days} days

Papers you save or star will be PUBLIC on the website. Papers you skip stay private.""")
    if kind == "Organization":
        print(f"Owners of {owner}, and possibly all its members, can read the private repo.")
    if args.dry_run:
        return print("\nThis was a dry run; nothing was changed.")
    if not args.yes and input("\nGo ahead? [y/N] ").strip().lower() not in ("y", "yes"):
        return print("Nothing was changed.")

    print("\n1. Public repo")
    make_site_repo(site, args)
    print("2. Private repo")
    fill_data_repo(data, settings, args, user)
    print("3. Keys")
    make_keys(site, data, args)
    print("4. First run (a few minutes)")
    first_run(data, args)
    print("5. Website")
    address = publish(site)
    print(f"""
Done. The pages can take a few minutes to appear.
  Journal club   {address}
  Your triage    {address}triage/

What is left for you:
  1. Make a token at https://github.com/settings/personal-access-tokens/new
     Resource owner: {owner}.  Repository access: only {data}.  Permissions: Contents, read and write.
  2. Open your triage page and paste it there. Do the same on your phone. Do not send it to anyone.
  3. To have your stars appear on Alex's journal club page, send Alex this address: {address}
""")


if __name__ == "__main__":
    main()
