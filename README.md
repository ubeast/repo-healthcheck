# <img src="https://raw.githubusercontent.com/ubeast/repo-healthcheck/main/docs/images/logo-512.png" alt="" width="36" valign="bottom"> repo-healthcheck

[![CI](https://github.com/ubeast/repo-healthcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/ubeast/repo-healthcheck/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/repo-healthcheck.svg)](https://pypi.org/project/repo-healthcheck/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![uv](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/uv/main/assets/badge/v0.json)](https://github.com/astral-sh/uv)

**[Why use it](https://ubeast.github.io/repo-healthcheck/)** (a short click-through) &middot; **[Dashboard page](https://ubeast.github.io/repo-healthcheck/portfolio.html)** (an example of what you get)

One command checks every GitHub repo you can see (and, with `--gitlab`, your GitLab projects),
gives each a score out of 100, and tells you what to fix. It only reads: nothing on GitHub changes.

<img src="https://raw.githubusercontent.com/ubeast/repo-healthcheck/main/docs/images/zoom-cards.png" alt="Repos as cards, each with its picture, score, checks and who is using it" width="820">

## Quick start

You need [uv](https://docs.astral.sh/uv/) and the [GitHub CLI](https://cli.github.com), logged in once with `gh auth login`.

```bash
uvx repo-healthcheck --portfolio portfolio.html
```

Then open `portfolio.html`. That is your dashboard: one file on your computer. It includes your
private repos, so don't publish or share it as it is.

Also installs with `pip install repo-healthcheck` or `pipx install repo-healthcheck`.

## What you get

- **Cards or a list.** Cards show each project; the list puts one repo per row and one check per column.
- **A side panel for each repo.** Description, website button, license, branches, jobs, AI tools, who is
  using it, and a "Ready to lock?" checklist.
- **Fix Planner.** Tick the problems you want fixed and copy one prompt for your own AI assistant. Each fix
  says who can finish it: **AI does it**, **AI drafts, you apply**, or **You do it on GitHub** (those come
  with a link and are left out of the prompt).
- **Dashboard, Audience and Insights** tabs: the average score and most-missed checks, who is using what
  (stars, forks, cloners, visitors, downloads), and charts.
- Search, filters, CSV export and colour themes.

<img src="https://raw.githubusercontent.com/ubeast/repo-healthcheck/main/docs/images/zoom-matrix.png" alt="Repos as a list with a column for each check" width="820">

GitHub gives visitor, clone and download numbers only to people who can push to the repo.

## Other outputs

- `repo-healthcheck` on its own prints a table in the terminal, most issues first.
- `--html report.html`: a plain static table with every issue written out.
- `--dashboard report.html`: a simpler interactive page of cards.

In the terminal and these two, repo names drop the owner for whichever account most repos belong to.

## What it checks

| check | flagged when | why it matters |
| --- | --- | --- |
| README | repo has no `README*` at the root | without one, nobody (including future-you) knows what the repo does or how to run it |
| CLAUDE.md | repo has no `CLAUDE.md` at the root, **only where Claude worked** (AGENTS.md likewise for other AI tools) | Claude Code has no project context to work from, so it has to re-derive conventions every session |
| main branch protected | force pushes or branch deletion are allowed on the default branch (see below) | without it, a single bad `push --force` or accidental delete can destroy history with no recovery path |
| license | no license file, or one GitHub/GitLab can't classify and isn't a recognizable GNU license (see below) | with none, the legal default is "all rights reserved" -- others can't safely reuse or contribute even if that's not what you intended |
| empty | the repo has no files | usually a leftover |
| extra branches | a branch other than the default has no open pull request | finished or abandoned work piles up |
| automated jobs | the latest run failed, or GitHub switched a schedule off (GitHub only) | scheduled work stops silently |
| description | the repo description is empty | the description is what shows up in search and repo lists -- without it, the repo is unidentifiable at a glance |
| topics | no topics are set (**optional**: off until you switch it on in the page's Checks menu; public repos only) | topics are how repos get surfaced in GitHub search and org-wide browsing; with none, the repo is invisible there |
| .gitignore | repo has no `.gitignore` at the root | without one it's easy to accidentally commit things you don't want in history -- build artifacts, `.venv`, and worse, `.env` files or credentials |
| tests directory | repo has no `tests/` or `test/` at the root | no place for tests to live signals there likely aren't any, so regressions go uncaught |
| CI config | repo has no `.github/` at the root (GitLab: no `.gitlab-ci.yml`; forks are exempt) | without CI, tests (if any exist) only run when someone remembers to run them locally |
| pyproject.toml | **Python repos only** -- none at the root, or it is not valid TOML or lacks the standard `[project]` table with a name and version (Poetry's old layout counts as not usable) | without it there's no standard place for dependencies/tooling config, making the repo harder to set up or package |
| stale | no push in `--stale-days` days (default 180). Shown as a **review** marker and never scored: an old repo may simply be finished | long-untouched repos tend to have outdated dependencies and are the ones most likely to be forgotten entirely |

`src/` layout is detected (`--html` shows it as a column) but never counted
as an issue -- whether a repo should use one depends on its shape (a
deliberate single-file tool, like this project's own source `one-file-tools`,
correctly skips it), which isn't something to auto-enforce.

**"Protected" is a specific, minimal bar**, not "any protection rule
exists": branch protection is on, and both force-push and branch deletion
are disallowed for the default branch. It deliberately does not require PR
review counts or passing status checks -- reasonable for a team, not for
solo work, and this tool covers both. Also: GitHub's branch-protection API
is a **paid-plan feature for private repos** -- it 403s with "Upgrade to
GitHub Pro" regardless of your token's permissions, so most private repos on
a free plan will show `?` (unknown) here rather than a real answer. Public
repos always get a definitive answer. (GitLab has no equivalent paid-plan
gate, so `?` there means a genuine permission problem, not an expected
plan restriction.)

**License detection has one narrow fallback beyond trusting the host's own
classification.** GitHub sometimes reports a standard, unmodified GNU
license as `NOASSERTION` ("Other") -- its detector isn't perfect. Since GNU
licenses always state their own name in the title ("GNU GENERAL PUBLIC
LICENSE", etc.), the tool fetches the actual license file text in that case
and checks for that name, resolving it to `GPL` / `LGPL` / `AGPL` / `GFDL`
instead of leaving it unrecognized. This is deliberately narrow -- it isn't
a general license classifier, just a targeted fix for a real, observed gap
(GitHub's `/license` endpoint resolves the file case-insensitively; GitLab's
raw-file endpoint needs the exact-cased name, recovered from a root-tree
lookup done only in this fallback path). Any other unrecognized license
still shows as unrecognized, as before.

Archived repos are shown but never flagged.

## How the score works

Each repo gets a score from 0 to 100 and a grade (A 90+, B 80+, C 70+, D 60+, else F).

| check | points | | check | points |
| --- | --- | --- | --- | --- |
| README | 16 | | .gitignore | 7 |
| License | 16 | | Description | 6 |
| Tests | 12 | | Instructions file | 5 |
| CI configured | 11 | | No stray branches | 4 |
| Branch protected | 10 | | Has files | 3 |
| Jobs passing | 10 | | Recent push (review marker only) | 0 |

- **Topics** and **Social preview** are optional (3 points each), counted only when switched on in the
  page's Checks menu.
- A check that **can't be judged** is left out instead of counted against the repo: branch protection
  GitHub won't report, CI on a fork, tests in a pages-only repo, an instructions file where no assistant
  worked. License and Topics are not judged on private repos.
- Open issues and pull requests are not scored. They are work in progress, listed as things to do.
- Finished and archived repos get no score.
- The weights are an opinion, not a standard: change `WEIGHTS` in `src/repo_healthcheck/score.py`.

## Finished projects

A repo has nothing to do when a GitHub ruleset locks its default branch, when the "Next steps" section of
its `HANDOFF.md` starts with "None", "Nothing planned" or "Finished", or when you mark it finished in your
settings file. This hides everything for that repo, including new issues and failing jobs. A locked repo
skips the CI check, and its card still says "Finished, but missing: ..." if another core check fails.

## Your settings file

Copy `repo-healthcheck.example.toml` to `repo-healthcheck.toml` (git-ignored, because it names repos) or
pass `--settings PATH`. The example file explains each entry:

- **Waivers:** exempt a repo from a check, with a reason that is shown on the page.
- **Kinds:** say a repo is an `app` or a `package`; GitHub cannot tell. An app gets no PyPI badge.
- **Finished:** mark a repo finished in your dashboard only, with a reason.
- **Reviewed and done:** the date you last checked a README, and which items "Ready to lock?" requires.

For public Python repos the tool also asks PyPI whether the package name is published and links back to
the repo. No GitHub token is sent, and private repos are never looked up.

## Making a page to share

- `--public-only` leaves private repos out entirely; `--also-show owner/name` keeps a chosen one.
- `--invented-private` adds made-up private repos to show how they look.
- `--name-prefix TEXT` renames every repo and unlinks the real ones. Account names, descriptions and issue
  titles stay as they are.
- `--demo page.html` writes a page from invented repos only, with no network.
- `--images FOLDER` supplies your own card pictures, named `<repo name>.png`, `.jpg` or `.gif`.

## Speed and the cache

Every repo costs several GitHub requests (see the module docstring in
`github_api.py`). To keep repeat runs fast and stay inside GitHub's hourly
quota, answers that **can only change when someone pushes** are saved in
`~/.cache/repo-healthcheck/` (or `$XDG_CACHE_HOME/repo-healthcheck/`): the
files at the repo root, contributor count, license text, the card picture,
AI-assistant signatures and the `HANDOFF.md` verdict.

- An entry is reused only while the repo's last-push time is unchanged, and
  never for more than 24 hours.
- Things that change *without* a push are **never** cached: open pull requests,
  branches, job results, branch protection, rulesets and issues.
- `--refresh-cache` ignores saved answers for one run and saves fresh ones;
  `--no-cache` neither reads nor writes. Deleting the folder is always safe.
- The cache is outside your projects and readable only by you, because it
  holds private repo file names and pictures. GitLab results are not cached.

## Auth

Reads `GITHUB_TOKEN` if set, otherwise falls back to `gh auth token` (so if
you're already logged in via the `gh` CLI, no extra setup is needed). Token
scope: classic `repo` (to see private repos) or none (public only);
fine-grained needs read-only "Contents" + "Metadata".

By default it fetches everything the token can see -- your own repos plus
every org you're a member of -- in one call (GitHub's
`affiliation=owner,collaborator,organization_member` does this natively, no
per-org looping needed). Pass `--owner NAME` to instead check one specific
user's/org's public repos.

## GitLab

Pass `--gitlab` to also fetch your GitLab projects, alongside GitHub (not
instead of it) -- both appear in the same table, tagged `(gitlab)` /
`&middot; gitlab` in the renderers so they're not mistaken for GitHub repos.

```bash
$ export GITLAB_TOKEN=glpat-xxx
$ repo-healthcheck --gitlab
```

- `--gitlab-owner NAME` -- only that user's public GitLab projects, instead
  of everything the token can see (tokenless works here, same as `--owner`
  for GitHub, subject to GitLab's unauthenticated rate limit). GitLab
  *groups* aren't a supported target, only users.
- `--gitlab-url URL` -- for a self-managed GitLab instance instead of
  `gitlab.com`.
- `--gitlab-token-env NAME` -- if your token isn't in `GITLAB_TOKEN`.

Token scope: `read_api`. Unlike GitHub's `gh auth token` fallback, there's
no CLI-token fallback for GitLab -- set `GITLAB_TOKEN` directly.

One column is always blank for GitLab rows: `language`, since GitLab's
project-list endpoint doesn't include it (a per-project call would be
needed, not worth it for one column).

## From source

```bash
git clone https://github.com/ubeast/repo-healthcheck
cd repo-healthcheck
uv sync
uv run repo-healthcheck --help
```

## Tests

```bash
uv run pytest
uv run ruff check .
uv run mypy
```
