# daily_arxiv: backend options

Written 2026-12-27 from START.md, the Feedly export, and small live tests of arXiv and ADS.

## Short answer

Yes, this can live at alexji.com, and running once a night is enough. GitHub Pages only serves
static files, so three jobs have to happen elsewhere:

1. **Nightly job**: download, classify, look up citations. GitHub Actions or your Mac can do this.
2. **Saving your clicks**: something has to accept the Submit from your phone.
3. **Password**: `.htaccess` does not work on GitHub Pages, and private Pages sites need
   GitHub Enterprise Cloud.

The options below differ mainly in how they handle 2 and 3.

| | A. GitHub only | B. Cloudflare | C. Your Mac | D. Small server |
|---|---|---|---|---|
| Nightly job | GitHub Actions | GitHub Actions | launchd | cron |
| Database | text files in a private repo | D1 (hosted SQLite) | SQLite file | SQLite file |
| Saving clicks | page calls the GitHub API | small Worker API | FastAPI | FastAPI |
| Login | GitHub token, pasted once per device | email code or Google login | Tailscale app on phone | password (like `.htaccess`) |
| New accounts | none | Cloudflare | Tailscale | hosting provider |
| Cost | free | free tier | free | roughly $5/month |
| Works if the Mac is off | yes | yes | **no** | yes |
| Upkeep | low; renew the token | low | medium | highest (updates, backups) |
| Ratings without a GitHub login | no | yes | no | yes |

**Recommendation: start with A.** It has the fewest parts, and every change is a git commit you
can undo. Move to B if token handling annoys you or you want anonymous star ratings. The Python
code (download, classify, citations) is the same in all four, so switching later mostly means
replacing the save step.

## The options

### A. GitHub only (recommended)

- `daily_arxiv` (public repo): code and website. With Pages turned on it should appear at
  `alexji.com/daily_arxiv/`, because project sites inherit your custom domain. Your existing
  Jekyll repo needs only a link.
- `daily_arxiv_data` (private repo): the database, today's queue, and your skips.
- Actions runs nightly and commits the new queue.
- The triage page is plain HTML and JavaScript. It reads the queue and submits your choices
  through the GitHub API, using a fine-grained token limited to the data repo.
- Each submit writes a small decisions file. An Action merges it and rebuilds the public page.

Why two repos: in one public repo, anyone could see which papers you skipped.

Watch out for:
- The token sits in your phone's browser storage. If it leaked, someone could edit the data repo
  and nothing else. It expires and needs renewing.
- Store the data as text (JSON Lines), not a committed `.db` file, which would bloat git history.
  SQLite gets rebuilt from the text when needed.
- Scheduled Actions can start late. In a public repo they are disabled after 60 days without
  activity, so run the schedule from the private repo.

### B. Cloudflare Worker + D1 + Access

- Actions still runs the Python, then pushes results to a D1 database.
- A small Worker (JavaScript/TypeScript, e.g. with Hono) serves the triage page and API.
- Cloudflare Access puts a login in front of it. This works on a free `*.workers.dev` address,
  so alexji.com's DNS can stay at GoDaddy.
- The public site stays on GitHub Pages, built from a nightly export.

Free limits: 100,000 requests/day, 5 GB storage, 100,000 row writes/day, 50 Access users. You
would use a tiny fraction. Classification stays in Actions because free Workers get only 10 ms
of CPU per request.

Watch out for: a second language and a second service to understand when something breaks.

### C. Your Mac + Tailscale

- FastAPI (or Flask) and SQLite on the Mac, scheduled with launchd.
- Tailscale gives your phone a private connection, so nothing is exposed to the internet.
- The Mac pushes the public pages to GitHub.

This is the simplest code, but it fails when the Mac sleeps, travels, or has the external drive
unplugged. The live SQLite file should also sit outside Dropbox, which can create conflicted
copies.

### D. Small server

- FastAPI + SQLite behind Caddy, which handles HTTPS and a password, on any small VPS.
- Most flexible, and closest to `.htaccess`. You own security updates and backups.
- If the university gives you Apache web space, real `.htaccess` may be possible there. I have
  not checked.

## Parts shared by every option

### Libraries

| Job | Suggestion | Notes |
|---|---|---|
| RSS and arXiv API | Python standard library, or `feedparser` | the working fetcher uses only the standard library |
| Database | `sqlite3` | MySQL is unnecessary at this size; XML would be slow |
| Classifier | `scikit-learn` | runs in seconds on a laptop, no GPU |
| Better text features (optional) | `sentence-transformers` with SPECTER2 | trained on scientific papers |
| ADS | `ads`, as in `ads_fun`, or `requests` | |
| Triage page | plain JavaScript or Alpine.js | no build step |
| Math in titles/abstracts | KaTeX | |
| Public site | Jekyll, or one static page plus JSON | |
| Comments | giscus | |

### Your data

| | Papers |
|---|---|
| On at least one of the 17 topic boards | 7,746 |
| ...of those, on two or more boards | 2,466 |
| Saved For Later | 14,544 |
| In your read history (arXiv only) | 169,453 |

- Topic boards start in March 2021. The largest is Galaxies (1,107), the smallest White Dwarfs (80).
- **The read history matters most.** Papers you saw and did not save are the "skip" examples a
  classifier needs. START.md did not mention it.
- The boards contain five non-arXiv links (blog posts), which are not imported.
- The export also has your profile and years of non-arXiv reading (sports, comics, blogs).
  **Keep the `feedly-*` folder out of any public repo.**

### Classifier: no LLM needed each day

Treat it as two questions: is this relevant at all, and which boards does it belong on? A paper
can be on several boards, so each board gets its own yes/no model.

1. **TF-IDF + logistic regression** (start here). Free, trains in seconds, and you can see which
   words drove a choice.
2. **SPECTER2 embeddings + logistic regression.** Probably better on small boards. Still free,
   but a larger download for the nightly job.
3. **LLM for borderline papers only.** Add this only if 1 and 2 disappoint.

I tested option 1 using **titles only**: trained on July 2024 to June 2026, tested on 9,095
papers from July 2026 onward.

| If you read only the top... | Share of your saved papers you would see |
|---|---|
| 5% of the feed | 41% |
| 10% | 62% |
| 20% | 81% |
| 30% | 88% |

So it is already good for **sorting** the feed, but not for hiding papers. Picking the exact
board is harder. Average precision (1.0 is perfect) is 0.69 for Streams and Halo and 0.68 for
First Stars, but 0.15 for Galaxies and 0.16 for Datasets, Methods, Instruments. Expect to correct
those by hand.

<!-- ABSTRACT_RESULT -->

### Daily feed

- RSS updates at midnight Eastern. It is empty on weekends (today's, a Sunday, had no items), so
  the job must treat an empty feed as normal.
- New papers are **added** to the queue, and only Submit clears them, so missed days accumulate.
- Papers are matched on arXiv number, so a repeat never appears twice.

### Back-dating

Use the arXiv API with `submittedDate:[start TO end]` and feed the results into the same queue.
arXiv's bulk service (OAI-PMH) does not suit this because it selects by modification date.
It is the right tool for a different job: collecting abstracts for the skipped papers.

arXiv allows one request every 3 seconds on one connection. The 10-paper cap in START.md is only
the default; setting `max_results` lifts it.

### Which of my papers does it cite?

One ADS query per night covers it, using your existing library (176 papers). A test found 24
citing papers entered in the last 14 days. Your daily quota is 5,000 queries.

- **ADS lags arXiv.** Most badges will not be ready the morning a paper appears. The job should
  re-check recent papers nightly and show a "newly found citations" list.
- For some papers ADS reports a citation but not which of your papers it is. `ads_citations.py`
  already has a fallback for this, which we should reuse.
- Same-day badges would mean reading each new paper's reference list from arXiv. Possible later.

### Public site, comments and ratings

- **Generate it from the database** after each submit. Hand-compiling would fall behind.
- Use one page with board filters and a "recent" view, loading a JSON file. Creating 7,700
  separate Jekyll pages would make builds slow.
- **giscus** gives comments and emoji reactions through GitHub Discussions. It needs a public repo,
  and visitors need a GitHub login.
- Star ratings, or anything without a login, need a backend (B or D) and spam protection.

## What already works

```
python scripts/import_feedly.py    # Feedly export -> data/papers.db
python scripts/fetch_arxiv.py      # title, authors, abstract, categories from arXiv
```

Both are safe to stop and re-run. `fetch_arxiv.py --all-boards` also fetches Saved For Later.
`scripts/db.py` describes the tables.

## Decisions for you

1. **A, B, C or D?** I suggest A.
2. **Are private skips worth a second repo?** I suggest yes.
3. **Is GitHub login acceptable for commenters?** If not, choose B.
4. **What are "Saved For Later" and "Unsaved"?** I kept them in the database but did not treat
   them as topics. Nearly all topic papers are also in Saved For Later. The 6,800 or so that are
   not mostly predate your boards, and could be used as "relevant, no board" examples.
5. **START.md section 4 stops mid-sentence**: "a view of articles from the last ...". Last week?
   Last month?

## Suggested order

1. Classifier with abstracts, including abstracts for skipped papers.
2. Nightly download, queue, and back-dating.
3. Triage page (list and cards) with Submit.
4. Citation badges.
5. Public page, then comments.

## Sources

[GitHub Pages visibility](https://docs.github.com/en/enterprise-cloud@latest/pages/getting-started-with-github-pages/changing-the-visibility-of-your-github-pages-site) ·
[Actions schedule](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) ·
[Workers limits](https://developers.cloudflare.com/workers/platform/limits/) ·
[D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/) ·
[Zero Trust plans](https://www.cloudflare.com/plans/zero-trust-services/) ·
[workers.dev and Access](https://developers.cloudflare.com/workers/configuration/routing/workers-dev/) ·
[arXiv API terms](https://info.arxiv.org/help/api/tou.html) ·
[arXiv OAI-PMH](https://info.arxiv.org/help/oa/index.html) ·
[arXiv RSS](https://info.arxiv.org/help/rss.html) ·
[giscus](https://giscus.app/)
