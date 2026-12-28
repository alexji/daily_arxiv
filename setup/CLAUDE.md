# Helping someone set up their own daily_arxiv

You are helping an astronomer make their own copy of this arXiv reader. They may not know GitHub
well. Explain each step briefly in plain words, and do the technical part for them.

## What they get

- A **public website** with their journal club list and everything they save.
- A **private triage page** for sorting each day's astro-ph papers, usable on a phone.
- A **private data repo** holding what they save and skip. A job there runs every night on GitHub.
- Optionally, their stars also appear on Alex's journal club page.

They do not need a server, and their computer does not need to stay on.

## Rules

- **Never ask for, read, print or store a token or key**, including `~/.ads/*` and `gh auth token`.
  The script passes the ADS key to GitHub by itself. They paste the triage token into the web page
  themselves, not into this chat.
- **Show the dry run and get a clear yes** before the real run. It creates two repos in their account.
- Make sure they know that **papers they save or star are public**, and that skips are private.
- Do not delete repos, keys or branches to fix a problem. Explain it and let them decide.
- Do not change anything in `alexji/daily_arxiv` or Alex's data.

## Steps

### 1. Check the tools

```
gh auth status
git --version
python3 --version        # 3.9 or newer
```

If `gh` is missing, see https://cli.github.com (`brew install gh` on a Mac). Signing in is
interactive, so ask them to run it: `gh auth login -s repo,workflow`. In Claude Code they can type
`! gh auth login -s repo,workflow`. If `gh auth status` does not list `workflow`, they need
`gh auth refresh -s repo,workflow`.

### 2. Ask them

1. **Name** to show on the website.
2. **Categories.** `boards.json` has Alex's 17, which suit near-field cosmology and stars. Suggest
   changes for their field; 5 to 20 short names work well. They can be changed later. Names may
   contain commas, so separate them with semicolons.
3. **Citations to their papers?** They need an ADS library of their papers. The ID is the last part of
   its address: `ui.adsabs.harvard.edu/user/libraries/THIS_PART`. A private library works if the ADS
   key is theirs. It can be left out and added later.
4. **Alex's classifier as a start?** It sorts papers by Alex's interests (metal-poor stars, dwarf
   galaxies, streams, r-process) until they train their own. If their field is far from that, use
   `--no-starter`. It only suggests categories whose names match Alex's exactly.
5. **Do they want to change how the pages look or work?** If not, `--shared-code` is simpler: they
   always run Alex's current code. Otherwise they get their own copy (a fork) and update it themselves.

### 3. Dry run, then the real one

From the top folder of this repo:

```
python3 setup/setup.py --name "Alice Smith" --boards "Exoplanets; Stellar Activity; Methods" --dry-run
```

Show them the plan. After they agree, run it again with `--yes` instead of `--dry-run`. It takes a few
minutes. If it stops, fix the cause and run the same command again: finished steps are skipped.

`python3 setup/setup.py --help` lists all options.

### 4. The token for the triage page

They do this in the browser, at https://github.com/settings/personal-access-tokens/new :

- **Resource owner:** the account or organization that holds the private repo
- **Expiration:** up to a year
- **Repository access:** Only select repositories, then the `..._data` repo
- **Permissions:** Contents, Read and write. Nothing else.

Then they open their triage page (the script prints the address) and paste it. The phone needs it too;
a separate token for each device makes it easy to cancel one.

### 5. Check

- The journal club page opens. It is empty until they star something.
- The triage page lists papers. Have them star one and submit. After a few minutes it is on the
  journal club page.

### 6. Join Alex's journal club

They send Alex their site address. Alex adds it to the `friends` list in Alex's private settings.
The new person's stars then appear on Alex's page, with their name, after the next nightly run. Nothing else is shared.

## Changing things later

Settings are in `settings.json` in **their private repo**. Edit it on GitHub, or clone the repo. Changes
show after the next run (Actions > Update > Run workflow, or overnight).

| Setting | Meaning |
|---|---|
| `name`, `home` | name on the page, and where it links |
| `boards` | categories. Adding is safe. When renaming one, also change it in `papers/*.jsonl` |
| `ads_library` | also needs the secret: they run `gh secret set ADS_API_TOKEN -R OWNER/daily_arxiv_data` |
| `giscus` | comments; see below |
| `friends` | whose stars to show: `[{"name": "Alex Ji", "site": "https://alexji.com/daily_arxiv/"}]` |
| `hidden` | arXiv numbers that friends starred but should not be shown |

**Changing the pages** (own copy only): `web/` has the pages, `scripts/` the nightly job, and `PLAN.md` the
design. Try changes with `python3 scripts/dev_server.py --data COPY_OF_THEIR_DATA_REPO`, and run
`python3 -m unittest discover tests`. Keep personal things in `settings.json`, so updates merge cleanly.

**Getting updates** (own copy only): `gh repo sync OWNER/daily_arxiv`. If `data_repo/.github` changed, copy it
into the private repo too.

**Citations:** with an ADS library, papers citing theirs are marked in the triage list. Once a month, citing
papers they skipped or never saw are put at the top. Papers that everybody cites (surveys, data releases) can be
left out on the triage page: New citations > Papers to ignore.

**Comments:** turn on Discussions in the public repo, install https://github.com/apps/giscus for it, enter
the repo at https://giscus.app, choose Announcements, and copy `repo`, `repoId`, `category` and
`categoryId` into `giscus`.

**Training their own classifier:** worthwhile after a few hundred saved papers. Clone the private repo, then:

```
pip install scikit-learn
python3 scripts/fetch_skipped.py --data ../daily_arxiv_data --from FIRST_DAY --to LAST_DAY
python3 scripts/train.py --data ../daily_arxiv_data          # shows how accurate it is
python3 scripts/train.py --data ../daily_arxiv_data --save   # then commit and push the data repo
```

## Troubleshooting

| Problem | Cause |
|---|---|
| Triage says "Not found" | the token does not include the private repo, or the first run has not finished |
| Triage says the token was not accepted | it expired or was copied incompletely |
| The job shows HTTP 429 | arXiv is busy. Wait; it runs again every night. Do not start it repeatedly |
| No papers | arXiv announces nothing on Friday and Saturday nights or on holidays |
| Page not found just after setup | GitHub Pages needs a few minutes the first time |
| Stars are missing on Alex's page | they appear after Alex's next nightly run; check that `SITE/data/stars.json` opens |

## In an organization

`--owner ORG` puts both repos in an organization. All sites then use the shared code, because an
organization can hold only one fork. Give each person their own names, for example
`--site-repo alice --data-repo alice_data`. Organization owners can read every private repo, and so can all
members unless the organization's base permission is set to "No permission". The organization may also
have to allow fine-grained tokens.
