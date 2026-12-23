# Handoff: repo-healthcheck

## Where things stand (2026-12-22)
Branch `portfolio-dashboard` (stacked on `report-template` and `cards-and-checks`; **nothing pushed**). Public GitHub,
the site at `ubeast.github.io/repo-healthcheck/` and PyPI (`0.1.0`) all still have the old design. 272 tests, ruff and
mypy pass. The repo stays on the `ubeast` account.

Two files in `docs/`, both committed. Call them by these names (user); neither is a "live demo":
- **"Why use it" page**, `docs/why-use-it.html`: a 13-slide interactive presentation with a System/Light/Dark switcher.
  It is hand-edited HTML (no generator). Pictures are `docs/images/zoom-*.png`; `zoom-nolicense.png` is from
  example data (no real public repo lacks a license) and the slide says so.
- **Dashboard page**, `docs/portfolio.html`: generated. The presentation links to it only on its last slide, in a new tab (its `?from=deck` Back button is no longer used). Rebuild:
  `uv run repo-healthcheck --portfolio docs/portfolio.html --images output/card-images --public-only --also-show <owner>/reelhouse --invented-private --settings output/docs/settings.toml --name-prefix x-`
  The `x-` is the user's choice, so a copied prompt never names a real repo. No banner and no "sample" labels.
  Account names, descriptions and issue titles in it are still real.

The user's own full dashboard:
`uv run repo-healthcheck --portfolio output/portfolio.html --images output/card-images && open output/portfolio.html`
`repo-healthcheck.toml` (git-ignored) marks `screening-room` and `keyforge-typing-tutor` as apps.

## Next steps
1. Done 2026-12-22: the user reviewed the "Why use it" page and likes it. Its commands need the release below (GitHub's copy has no `--portfolio` yet).
2. Decide which file becomes `docs/index.html`. GitHub Pages needs one, and the PyPI page links to that address.
3. Done 2026-12-22: `README.md` rewritten (user to read it). Its page links and pictures work only after the release. Keep `masthead.png`, `checklist.png` and `logo-512.png`: the PyPI 0.1.0 page loads them.
4. Release, only when the user says: version 0.2.0, changelog, tests, combine the unpushed commits into one clean
   commit (leave the old history off), push (`dev guard`, never `--no-verify`), pull request, merge, then a GitHub
   release, which uploads to PyPI automatically (`.github/workflows/publish.yml`). Check which folder Pages serves first.

## To tidy (ask before deleting)
- Branch `readme-preview` on GitHub (README and two pictures, pushed 2026-12-22 for the user to read), after the release.
- Unused pictures in `docs/images/`: `page-*.png`, `zoom-jobs.png`, `zoom-license.png`, `table.png`.
- `output/portfolio-public.html`, `output/demo-sample.html`, `output/portfolio-tested-copy.html`; each
  `output/card-images/` GIF once its repo is pushed.

## Known problems
- GitHub's uploaded social preview (repo Settings) is an old AI picture with garbled text. The user uploads
  `docs/images/social-preview.gif` (animated) there by hand. `portfolio.html` has no preview picture.

## Ideas, not decided
Score history over time (recommended first), parallel fetching (80 s down to about 20 s), empty-file checks (empty
README), Report tab, local-folder comparison, config file with several accounts/providers, one-click fixes that
write to GitHub (deliberately not built: needs the user's approval of the design).

## Open questions
| Who | Question |
|---|---|
| User | Fix prompts: label each line public/private, stop asking for tests on static or notes repos, about 5 repos per prompt? (deferred) |
| User | Which other repos are apps? |
| User | Core checks still cannot be switched off (only optional ones and waivers). Wanted? |
