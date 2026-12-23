# Handoff: repo-healthcheck

## Where things stand (2026-12-22)
**0.2.0 is released** (pull request #23; GitHub, the web page and PyPI checked). 272 tests, ruff and mypy pass.
The repo stays on the `ubeast` account. Those three options are no longer in the README on GitHub. `portfolio-dashboard` is the old, unsquashed history: do not push it.

The web page, both in `docs/`. Call them by these names (user); neither is a "live demo":
- **"Why use it" page**, `docs/index.html` (`why-use-it.html` forwards to it): a 13-slide hand-edited
  presentation. `zoom-nolicense.png` is from example data and the slide says so.
- **Dashboard page**, `docs/portfolio.html`: generated. Rebuild:
  `uv run repo-healthcheck --portfolio docs/portfolio.html --images output/card-images --public-only --also-show <owner>/reelhouse --invented-private --settings output/docs/settings.toml --name-prefix x-`
  The `x-` is the user's choice, so a copied prompt never names a real repo. No banner and no "sample" labels.
  Account names, descriptions and issue titles in it are still real.

The user's own full dashboard:
`uv run repo-healthcheck --portfolio output/portfolio.html --images output/card-images && open output/portfolio.html`
`repo-healthcheck.toml` (git-ignored) marks `screening-room` and `keyforge-typing-tutor` as apps.

## Next steps
1. PyPI keeps the 0.2.0 README, which still lists `--invented-private`, `--name-prefix` and `--demo`.
   **Make no release until the user says.**
2. The user uploads `docs/images/social-preview.gif` in GitHub under Settings, General, Social preview (the
   current upload is an old AI picture with garbled text).

## To tidy (ask before deleting)
- Branches: `readme-preview` and `release-0.2.0` on GitHub; old local branches.
- Unused pictures in `docs/images/`: `page-*.png`, `zoom-jobs.png`, `zoom-license.png`, `table.png`.
- `output/portfolio-public.html`, `output/demo-sample.html`, `output/portfolio-tested-copy.html`; each
  `output/card-images/` GIF once its repo is pushed.

## Known problems
- `portfolio.html` has no link preview picture.

## Ideas, not decided
To discuss for the next version (user): GitLab support. The main feature is the Fix Planner, not the
score; leave GitLab out of the description. The link preview uses the same line as the GitHub description.
Score history over time (recommended first), parallel fetching (80 s down to about 20 s), empty-file checks (empty
README), Report tab, local-folder comparison, config file with several accounts/providers, one-click fixes that
write to GitHub (deliberately not built: needs the user's approval of the design).

## Open questions
| Who | Question |
|---|---|
| User | Fix prompts: label each line public/private, stop asking for tests on static or notes repos, about 5 repos per prompt? (deferred) |
| User | Which other repos are apps? |
| User | Core checks still cannot be switched off (only optional ones and waivers). Wanted? |
