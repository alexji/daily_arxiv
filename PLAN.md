# daily_arxiv: plan

Decided 2026-12-27. Background and alternatives are in OPTIONS.md.

## Decisions

| Question | Decision |
|---|---|
| Backend | GitHub only (option A) |
| Skipped papers | kept private, in a second repo |
| Comments | GitHub login through giscus |
| Saved For Later / Unsaved | not used as boards or labels |
| Public "recent" view | journal club list for the last month: starred papers, with a switch to show all |
| Journal club visibility | fully public |

## Who can see what

**GitHub Pages has no viewer list. The public site is visible to anyone with the link**, and
GitHub login only controls who can *comment*. What you can control:

| Thing | Who sees it | How you set it |
|---|---|---|
| Public site and journal club | everyone | cannot be restricted on your plan |
| Comments | everyone can read; any GitHub user can post | you can delete comments, lock threads and block users |
| Skips, queue, predictions | you, plus anyone you invite | `daily_arxiv_data` > Settings > Collaborators |
| Submitting choices | whoever holds your token | the token on your phone |

The triage page's address is public too, but it shows nothing without the token.

If the journal club should be **members only**, that one page has to be hosted elsewhere. The
simplest way is Cloudflare Access with a list of allowed emails (free up to 50 people). The rest of
this plan would not change, so it can be added later. Until then, assume anything you put on a
board is public, including which board and when.

## How it fits together

```
 daily_arxiv_data (PRIVATE)                    daily_arxiv (PUBLIC)
   papers, boards, skips, queue                  Python code, web pages
   Actions: nightly + on submit   -- publish -->  gh-pages branch
        ^                                               |
        | submit (token)                                v
   your phone  <-- triage page --  alexji.com/daily_arxiv/triage/
   everyone    <-- public pages -- alexji.com/daily_arxiv/
```

Your existing `alexji.github.io` repo only needs a link in its menu. The new pages will copy its
header and styling. They are plain HTML rather than Jekyll, because the content is one JSON file.

### Private repo contents

```
papers/2026.jsonl        one line per boarded paper: number, title, authors, abstract,
                         arXiv categories, boards, date added, journal-club flag
skips/2026.jsonl         arXiv number and date only
skipped.json             full entries of the last two weeks of skips, so they can be put back
settings.json            name, categories, repos, ADS library, comments, friends
friends.json             papers starred by friends
queue.json               papers waiting for you, with predicted boards and citations
decisions/<time>.json    one file per Submit, merged and then removed
library.json             your papers, from the ADS library
citation_ignore.json     your papers whose citations do not count
citations.json           arXiv number -> which of your papers it cites
model/                   trained classifier
state.json               when the feed last had papers
.github/workflows/       update.yml: nightly, on submit, and back-dating
```

These are text files, so git can show and undo each change. `data/papers.db` stays on your Mac for
training.

### Credentials

| Credential | Kept in | Can do |
|---|---|---|
| Phone token (fine-grained) | phone browser | read/write contents of `daily_arxiv_data` only |
| Deploy key | secret in the private repo | push to `daily_arxiv` |
| ADS key | secret in the private repo | query ADS |

The phone token is stored for the whole `alexji.com` address, so any script on your site could
read it. Two rules follow: the triage page loads no outside scripts, and giscus on the public page
is embedded as an iframe instead of through its script. Set the token to expire yearly.

## Build steps

Each step is usable alone and has a check before moving on.

### 0. Data (in progress)

- [x] Import the 17 boards and read history
- [ ] Download metadata for all 7,746 boarded papers (running)
- [ ] Download abstracts for about 20,000 skipped papers, 2024 onward, as "no" examples

arXiv's rate limit makes the last item an overnight job.

Saved For Later is not a label, but papers saved there and never boarded (186 since 2021) are left
out of the "no" examples, because you did not really skip them.

**Check:** no missing titles or abstracts; board counts match Feedly.

### 1. Classifier (live: sorts and suggests, does not pre-select)

- `train.py`: TF-IDF on title, abstract, authors and arXiv categories, with one logistic regression
  for "will I save this" and one per board. Trained on 7,746 saved and 18,384 skipped papers.
- `predict.py`: scores the queue in the nightly job, using only the standard library.
- Trained through August 2026 and tested on September to November: the top 20% of the feed holds
  84% of the saved papers, the top 30% holds 92%.
- Boards are harder. Suggestions are right 35% of the time and find 63% of the boards; the stricter
  pre-select cutoff is right 67% of the time and finds 24%. So boards are only suggested unless
  `PRESELECT` in `predict.py` is turned on.

### 2. Nightly job and back-dating (live)

- `ingest.py`: reads the feed; includes new papers and cross-lists, ignores replacements.
- `ingest.py --from 2026-12-01 --to 2026-12-10`: same path, using the arXiv API. It can also be
  started from GitHub in a browser.
- Both add to `queue.json` and skip anything already queued, boarded or skipped.
- Runs about 2 am Eastern, with a second try about 6 am. The second run adds nothing if the first
  worked. An empty feed is normal on weekends and holidays.
- If no papers arrive for six days (longer than the Christmas break), the job fails on purpose so that GitHub emails you.

**Check:** run twice, no duplicates; back-date a week and compare with your Feedly history.

### 3. Triage page (live)

- List view and card view (swipe or buttons) over the same queue.
- Each paper shows title, authors, abstract, one category button that opens a checklist,
  **Mark as read** (list view), **Later**, and a **Journal club** star.
- **Skipping needs no tap.** Going past a paper (scrolling it off the top, or Next in cards) or
  **Mark as read** reviews it. Reviewed papers without a category or star are skipped; **Later** keeps one in the queue.
- A "Reviewed up to here" line shows the place, and "Start from here" moves it back.
- Sorted with predicted boards first, then by relevance.
- Choices are saved on the phone as you go, so closing the page loses nothing.
- **Submit works at any point** and covers only what you reviewed. "Finish" also skips the rest.
- Going past a paper with a pre-selected board saves it there. Ones you have not reached are never
  saved automatically.
- **Saved** view: search saved papers, change categories or stars, or remove one.
- **Recently skipped** lists two weeks of skips, each with a "Put back" button.
- Submitted papers leave the queue. Papers that arrived in the meantime stay.

**Check:** submit from your phone, see it in the private repo; submit twice, nothing is duplicated;
with no signal, choices survive.

### 4. Citations to your papers (built)

- Nightly ADS query for new papers citing your library, reusing `ads_fun/ads_citations.py`.
- Badge on the paper: "cites Ji et al. 2016, ...".
- ADS lags arXiv, so recent papers are re-checked, and late finds appear in a "New citations" list.

- Monthly check, on the first nightly run of a month: citing papers that are not saved go to the top of the
  queue, once each. If you skip a paper that was marked as citing you, it does not come back.
- Citations to papers in `citation_ignore.json` (chosen on the triage page) do not count.

**Check:** compare a month with `ads_citations.py recent`.

### 5. Public pages (built, with giscus comments)

- **Journal club**: papers you added in the last month. Shows starred papers; a switch shows all.
- **Everything**: all boarded papers, with search.
- Both filter by board and have a link per paper. Rebuilt after every Submit.
- Comments and reactions through giscus; thumbs-up works as a simple rating.

**Check:** nothing from skips, queue or predictions appears in the published files.

### 6. README (written)

Setup from scratch, renewing the token, back-dating, and yearly retraining.

### 7. Other people's sites and stars (built)

- Everyone has their own public site, private data repo and nightly job. `setup/` creates them.
- Everything personal is in `settings.json` in the private repo, so the code is the same for everyone.
- Each site publishes `data/stars.json` (arXiv numbers and dates). `friends.py` reads the sites listed in
  my settings and adds their papers to the journal club page with "Starred by ...".
- Only numbers and dates are used; titles come from arXiv. My queue is never touched.
- No tokens are shared. Removing someone means deleting one line.

### Later, if wanted

Members-only journal club; sort by reactions; same-day citation badges from arXiv reference lists.

## What I need from you

When step 3 is ready, you create the phone token. I will give exact steps.
