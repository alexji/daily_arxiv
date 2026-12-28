# daily_arxiv

A personal astro-ph reader. Every night it collects new papers. I sort them from my phone, and the
ones I keep appear on a public [journal club page](https://alexji.com/daily_arxiv/).

- **This repo** has the code and website.
- **`daily_arxiv_data`** (private) has the papers, skipped papers and waiting queue, and runs the
  nightly job.

`PLAN.md` explains the design and `OPTIONS.md` the alternatives.

**Want your own?** See [`setup/`](setup/CLAUDE.md): a script makes the two repos in your GitHub account and
starts everything. Or open this folder in Claude Code and ask it to help you set up your own copy.

## Try it on this computer

Needs Python 3.9 or newer and nothing else.

```
python scripts/dev_server.py --data path/to/a/copy/of/the/data
```

Open http://127.0.0.1:8000/triage/ and sign in with `test`. Use a copy, because Submit changes it.

Tests: `python -m unittest discover tests`

## How mine was set up

For a new copy use `setup/setup.py`, which does most of this.

### 1. Fill the private repo

```
python scripts/import_feedly.py              # Feedly export -> data/papers.db
python scripts/fetch_arxiv.py                # metadata from arXiv (slow, can be resumed)
git clone https://github.com/alexji/daily_arxiv_data ../daily_arxiv_data
python scripts/seed_data.py --data ../daily_arxiv_data
cp -R data_repo/.github ../daily_arxiv_data/
```

Then commit and push `../daily_arxiv_data`.

### 2. Keys for the nightly job

The job needs two secrets in the private repo (Settings > Secrets and variables > Actions):

| Secret | What it is |
|---|---|
| `PUBLIC_DEPLOY_KEY` | private half of an SSH key whose public half is a deploy key, **with write access**, on `daily_arxiv` |
| `ADS_API_TOKEN` | your ADS key |

### 3. Turn on the website

Run the job once (private repo > Actions > Update > Run workflow). Then in `daily_arxiv` choose
Settings > Pages > Deploy from a branch > `gh-pages`, folder `/ (root)`.

### 4. Your phone

1. On GitHub: Settings > Developer settings > Fine-grained tokens > Generate new token.
2. Repository access: **Only select repositories**, then `daily_arxiv_data`.
3. Permissions: **Contents: Read and write**. Nothing else.
4. Open https://alexji.com/daily_arxiv/triage/ on the phone and paste the token.

When the token expires the page asks for a new one. If you lose the phone, delete the token on
GitHub.

### 5. Comments

Discussions are on and the [giscus app](https://github.com/apps/giscus) is installed for this repo; the
IDs are in `settings.json` in the private repo. Each paper's page has a comment box. Threads appear under Discussions >
Announcements, where you can delete comments or lock a thread.

### 6. Classifier

On the Mac, about once a year (needs scikit-learn):

```
python scripts/fetch_skipped.py --data ../daily_arxiv_data --from 2026-01-01 --to 2026-12-31   # "no" examples
python scripts/train.py --data ../daily_arxiv_data                  # print accuracy on recent papers
python scripts/train.py --data ../daily_arxiv_data --save           # train on everything and save
```

Then commit and push `../daily_arxiv_data`. (`--starter` makes the version shared with new users in
`setup/`, which leaves out author names.) The next nightly run scores everything in the queue.

## Everyday use

- **The job runs by itself** at about 2:30 and 6:30 am Eastern (an hour later in summer), and after
  every Submit. GitHub emails you if it fails.
- **Triage:** scroll (or press Next) past papers you do not want, or press "Mark as read"; they are skipped when you submit. Pick
  categories or a star for the ones you do. Submit whenever you like: papers you have not reached stay.
- **Changing your mind:** the "Saved" view on the triage page edits categories and stars, or removes a paper.
- **Several devices:** they share what you have submitted, about a minute later. Unsubmitted choices stay
  on the device where you made them.
- **Skipped by mistake?** Use "Recently skipped" within two weeks.
- **Citations:** papers citing mine are marked once ADS has their reference lists, often weeks late. So once a
  month, the nightly job puts citing papers I skipped or never saw at the top of the queue, each only once.
  To run it now, tick the citation box under Actions > Update > Run workflow.
- **Ignoring citations:** New citations > Papers to ignore, for papers that everybody cites.
- **Missed days** add up in the queue until you submit.
- **Back-dating:** private repo > Actions > Update > Run workflow, and fill in both dates. These are
  submission dates, so start a few days before the gap.
- **Settings:** `settings.json` in the private repo has the name, categories, ADS library, comments and
  friends. Adding a category is safe; renaming one also means editing the saved papers.
- **Friends' stars:** add `{"name": "Alice", "site": "https://alice.github.io/daily_arxiv/"}` to `friends`
  there. Their starred papers appear on the journal club page after the next run, never in my queue. To
  hide a paper, add its number to `hidden`.
- **Undoing a mistake:** every change is a commit in the private repo.
