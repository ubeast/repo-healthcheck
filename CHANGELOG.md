# Changelog

## 2026-12-22 (old dashboard removed)
- Removed `--dashboard`, the earlier card page. Why: `--portfolio` replaced it and the user does not use it. The forks-only filter existed only there. Closes #20.
## 0.2.0 (2026-12-22)
- Released. The "Why use it" page is now the web page's front page (`docs/index.html`; `why-use-it.html` forwards to it), and the project description mentions scores and fixes.
## 2026-12-22 (link preview)
- New animated `docs/images/social-preview.gif` (cards, list, audience; `.png` is the still version), and the "Why use it" page gives its full address. Why: the old picture showed the old design, and many sites do not load a relative address.
## 2026-12-22 (README)
- README rewritten around `--portfolio`: quick start, what the dashboard page shows, current score weights, new pictures, links to the "Why use it" and dashboard pages. Why: it showed the old table design and old weights.
## 2026-12-22 (presentation, third review)
- Grids of cards (git words, who does a fix, trust, what/why/how) stay open once clicked; only the stacked lists beside a picture still show one at a time. Why: opened cards should stay like opened presents, while long stacks overflowed the screen.
- Removed "Copy prompt" (it is only a presentation) and the extra in-slide buttons, so Next is the one way forward.
- The commands have their own slide; installing, opening the result and the links are on a final slide.
## 2026-12-22 (presentation, second review)
- Opening one card closes the others, and a reload starts at the first slide. Why: the user found many open cards and a remembered slide confusing.
- No links lead away before the last slide (header dashboard link and the trust-card links removed). Why: readers should not leave early.
- The ending is two slides: what the program is, why and how to use it; then the four commands, each explained, with what to install first. Why: "Copy commands" alone did not say what a reader would get.
## 2026-12-22 (presentation, after review)
- "Why use it" page: 11 slides instead of 6. New: git words in plain English, cards and list views, social preview and Live demo button, the side panel, and who does each fix. Why: the user found it too short and not motivating, and it skipped those features.
- Cards with explanations show only their heading until clicked. The last slide says what "Copy commands" does. Every link opens in a new tab. Why: opening in the same tab left readers unsure how to get back.
## 2026-12-22 (dashboard layout)
- Below 1280 px the dashboard's tabs sit on their own row. Why: the Insights tab was pushed out of sight.
- In the Fix Planner, the "Review branches" link sits under the repo's details, and the action bar sticks below the header. Why: a long branch name was squeezed to one word per line with the repo name hidden.
- One test no longer calls the real GitHub API (`_latest_release` and `_pyproject` were not mocked).
## 2026-12-22 (public pages)
- New `docs/portfolio.html` (replaces the old `demo.html`) and `docs/why-use-it.html`, an interactive presentation that replaces the old `index.html`. Why: the public material showed the old table design.
- `--name-prefix` renames every repo and unlinks the real ones on a published page; `--invented-private` (was `--sample-private`) lists invented private repos under the main account, with no banner. Why: a prompt copied from the public page must not name a real repo, and the user wanted no "sample" labels.
- Grade pills cycle: show only, hide, off. A Back button appears when the page is opened from the presentation.
## 2026-12-21 (public demo build)
- `--public-only` leaves private repos out before they are looked up or named; `--also-show owner/name` keeps chosen ones; `--sample-private` adds invented private repos; the page banner is set per build. Why: the public page shows real public repos plus invented private ones, never the user's private repos.
## 2026-12-21 (finished in settings only)
- `[[finished]]` in the settings file marks a repo finished in the dashboard only, with a required reason shown on the page. Nothing changes on GitHub. Why: lets a person show a repo as finished in their own dashboard without locking it on GitHub.
## 2026-12-21 (ready to lock, tests, labels)
- "Ready to lock?" replaces "Ready to finish? (scores 100)". `done.py` holds the user's own definition of a finished project: all checks pass, no open pull requests or issues, on PyPI (Python packages), release matches the package version, social preview, topics, CHANGELOG and HANDOFF present, and README checked by the user since the last push. Items that cannot apply (private repo, app) never block. The settings file records README review dates and can choose which items count. Why: the user described what "done" means to them; a score of 100 alone did not capture it. Not checked: an animated social image (cannot be verified).
- The Tests check does not apply to repos GitHub labels HTML, CSS or no language. Why: nothing to test.
- Repo lines in the copied fix prompt no longer say "private". Why: no task in the prompt depends on it.
## 2026-12-21 (demo with invented repos, waivers in the terminal)
- `--demo PATH` writes the portfolio page from invented repos (`demo_data.py`, owner `sample-org`, several of them private) with a "Sample data" banner, with no network and no real repos. Tests fail if any other owner appears or if the network is touched. Why: the public demo must show private repos working without ever including real ones. `demo_data.py` also shows how to use the tool as a library with any source of `RepoInfo`.
- Waivers now apply to the terminal table too (`render_portfolio.drop_waived`, used once before every output). Why: the terminal and the page gave different issue counts.
## 2026-12-21 (PyPI, optional checks, settings file, planner by who)
- PyPI badge per public Python repo: reads `pyproject.toml`, asks PyPI (live, uncached, no token sent) and checks the PyPI project links back to the repo. New `package_info.py`, `toml_compat.py` (tomllib on 3.11+, `tomli` on 3.10). A same-name project that is not yours is a Fix Planner item ("possible rename"). Private repos are not looked up. Why: the user wanted to know which repos are published and whether a name clash means a rename.
- `pyproject.toml` must now be usable (valid TOML, standard `[project]` table with name and version), not just present. Cache schema 3.
- Stale is a review marker, unscored (weight 0). Weights rebalanced to 100 without it and without Topics. Why: an old repo may simply be finished.
- Optional checks: Topics and Social preview (weights outside the 100) count only when switched on in the page's Checks menu (browser-local); switched-off ones leave the filters and Fix Planner. `score_repo(optional=...)`.
- CI is not judged on locked repos (nothing can be pushed). Finished repos that still fail another core check show "Finished, but missing: ...". Why: a finished repo with a failing check looked contradictory.
- Settings file `repo-healthcheck.toml` (`settings.py`, git-ignored, example committed): waivers (check exemptions with a required reason, shown in the drawer, left out of score and fix list) and repo kinds (`app` / `package`; an app gets no PyPI badge or name warning). Why: some failures are decisions, and an app is not expected on PyPI. Not yet applied to the terminal table's issue count.
- Fix Planner: each problem is labelled "AI does it", "AI drafts, you apply" or "You do it on GitHub" (`WHO` in `fix_links.py`); the copied prompt holds only the first two, and "you" items get a GitHub link. Repo visibility and who-does-it are independent multi-select toggles. Plain-words "what it is / why it matters" under every problem; headings in sentence case. Why: not every fix can be done by a prompt.
- Live demo also counts the repo's Website setting (not only GitHub Pages); "Any features" filter (Has live demo, On PyPI, Not on PyPI); Type label; row view shows a check plus Locked or Finished; card "Done" word replaced by a tick; names wrap; Highest-first sort starts with finished repos; cloner and visitor counts say 14d.
- Removed the most-opened files list and its request. Why: the user did not want it.

## 2026-12-20 (referrers, finish prompt)
- Detail panel shows most-opened files/pages (last 14 days, visitors). A referring-sites list was added and removed the same day: it only ever said github.com and could not say where cloners come from. Why: the user wanted to know where visitors come from; GitHub never says who. Two more live requests per repo.
- Repos scoring 100 that are not finished get a "Copy finish prompt" link, and the "Ready to finish?" filter has a button to copy one prompt for all of them. The prompt asks the user's AI to confirm each repo is finished, then lock the default branch with a ruleset or set HANDOFF.md "Next steps" to "Nothing planned" (the two signals the tool already reads as finished), showing each command for the user to run. Why: the page cannot write to GitHub.

## 2026-12-20 (audience tab, unique counts)
- New Audience tab ranks every repo by stars, forks, unique cloners, unique visitors or downloads, with totals across the top. Cards, the detail panel and the sort menu show unique counts only. Why: the user found total clones/views meaningless (they include repeat visits and automated tools). The totals are still fetched and kept in the page data.

## 2026-12-20 (audience numbers)
- Each repo now shows stars, forks, clones and views (last 14 days, total and unique) and release-file downloads, on the card and in the detail panel, with sort options. Why: the user wanted to know whether anyone follows, clones or downloads their repos. Clones/views/downloads are live (never cached) and `None` when GitHub won't say (needs push access); that costs three more requests per repo (a cold run is about 3 minutes). GitHub keeps only 14 days of traffic and never says who.

## 2026-12-20 (fix planner, private repos)
- Fix Planner replaces the Fix Queue: tick problems, untick repos, filter Both/Private/Public, copy one prompt for an AI assistant. `fix_links.py` holds the task wording and GitHub links. Why: the tool is read-only and the dashboard has no GitHub login, so it hands the work to the user's own AI; per-row buttons were too many clicks.
- Prompts define each task once and list each repo once (one repo at a time), with rules: show changes first, never run `gh` that changes a repo, skip tasks that don't fit. Why: the first version repeated one paragraph per repo and numbered it.
- Removed placeholder `gh` commands (made-up topics, "TODO" description). Why: pasted as-is they would write nonsense to a repo.
- Social-preview check (public non-fork repos; needs a token; cache schema 2). Why: the user wanted repos without one identified.
- License and Topics are not judged on private repos. Why: nobody can reuse or search them.
- Repos tab first; scorecard-style cards with picture, demo button, all checks; "Ready to finish?" chip for repos scoring 100 that aren't finished; finished repos show a green tick ring. Removed "Mark as finished" and tick boxes (they changed nothing on GitHub). Unknown language is labelled.

## 2026-12-20 (portfolio dashboard)
- `--portfolio PATH` writes the portfolio dashboard: overview, repos (matrix or cards), fix queue and insights, with a 0-100 score and A-F grade per repo. Why: the user wanted a score card, and preferred another AI's dashboard design to the rows and cards I built first.
- `score.py`: 13 weighted checks adding up to 100. A check that can't be judged (private-repo protection, CI on a fork, instructions file where no assistant worked) is left out, not counted against the repo. Open issues and pull requests are shown but not scored. Finished and archived repos get no score. Why: a score should measure setup quality, and should not punish repos for being unknowable, forked or in use.
- The dashboard's script no longer carries its own weights, grade cutoffs, stale limit, account name or issue-wording guesses; Python supplies them. Why: two copies of the scoring rules had already disagreed by a point on one repo.
- Ticking a fix item in the page no longer changes the score. Why: nothing was fixed on GitHub, so the number would mislead.
- Scores round halves up (53, not 52, for 52.5). Why: Python's `round()` and the page's `Math.round` disagreed.
- Removed the table (`--report`) and scorecard (`--scorecard`) pages and the copied `page-templates` look they used. Why: superseded by the portfolio dashboard.
- `health.is_stale` is now public. Why: the scorer needs the same staleness rule.

## 2026-12-20
- "Finished" and "Not finished" filter buttons, and the search box finds "finished". Why: completed repos could not be picked out.
- A social preview uploaded in GitHub settings is used when a repo has no picture file. Why: several repos had one and showed no picture.
- Card pictures may be up to 3 MB (was 2). Why: an animated picture of 2.7 MB was silently left off.
- Search box moved above the filter buttons, labelled and outlined in gold. Why: it was hard to find.
- One test no longer calls the real GitHub API. Why: it failed offline.

## 2026-12-19
- Finished projects (locked, handoff says nothing left, or marked) show nothing to do, open issues included. Why: the user wants finished to mean zero.
- Reads GitHub rulesets: a locked repo shows as protected and is not given setup suggestions. Why: a finished, locked project was reported as unprotected.
- "Mark as finished" button: waives setup suggestions, keeps live work. Why: a completed repo should not be nagged.
- Links open in a new tab; long to-do lists fold. Why: following a link lost the dashboard.
- Each open issue counts as a thing to fix. Why: a repo with open issues is not all clear.
- Each open pull request counts as a thing to fix. Why: a repo with waiting pull requests is not finished.
- Card pictures. Missing CLAUDE.md / AGENTS.md is flagged only where that assistant signed a commit. Why: the files are pointless otherwise.
- Every filter button cycles only, hidden, off.
- Keyword filter (with -word to hide), number-to-fix filter, stars, progress bar and congratulations. Why: the user wants to find and finish repos.
- Cards instead of a table; checks for empty repos, leftover branches and broken jobs; contributors no longer a problem. Why: cleaning up the user's repos.
