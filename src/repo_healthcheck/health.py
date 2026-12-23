"""Turn a raw ``RepoInfo`` into a health check: what's missing, at a glance."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from repo_healthcheck.github_api import RepoInfo

__all__ = ["RepoHealth", "check", "check_all", "finished", "is_stale", "has_code", "DEFAULT_STALE_DAYS"]

# A repo with no pushes in this many days is flagged "stale". No universal
# right answer here -- 180 days is a starting guess (roughly two quarters of
# inactivity); override with --stale-days if it doesn't match your cadence.
DEFAULT_STALE_DAYS = 180

# GitHub's language label for a repo with nothing to run: pages only, or no recognised code at all.
# Tests make no sense there, so the Tests check does not apply. It is GitHub's guess, so a repo it
# gets wrong can still be given a written exception (see settings.py).
NO_CODE_LANGUAGES = frozenset({"", "HTML", "CSS"})


@dataclass(frozen=True)
class RepoHealth:
    """A repo plus the list of issues found in it (empty list = healthy)."""

    repo: RepoInfo
    issues: list[str]

    @property
    def issue_count(self) -> int:
        return len(self.issues)

    @property
    def is_healthy(self) -> bool:
        return not self.issues


def has_code(repo: RepoInfo) -> bool:
    """False for repos GitHub labels as only pages (HTML/CSS) or with no recognised language."""
    return repo.language not in NO_CODE_LANGUAGES


def is_stale(pushed: str, stale_days: int, today: date) -> bool:
    if not pushed:
        return False
    try:
        pushed_date = datetime.strptime(pushed, "%Y-%m-%d").date()
    except ValueError:
        return False
    return (today - pushed_date).days > stale_days


def finished(repo: RepoInfo) -> bool:
    """Locked on GitHub, its handoff says nothing is left, or the person marked it finished in their settings."""
    return repo.locked or repo.handoff_done or bool(repo.marked_finished)


def check(repo: RepoInfo, *, stale_days: int = DEFAULT_STALE_DAYS, today: date | None = None) -> RepoHealth:
    """Evaluate one repo against the standard health checks.

    Archived and forked repos are informational only -- their emptiness in
    other fields (README, license, CI config) isn't flagged,
    since an archived repo won't be improved and a fork inherits the
    upstream's docs and workflows.
    """
    issues: list[str] = []
    if repo.archived:
        return RepoHealth(repo=repo, issues=issues)

    if repo.branches == 0:
        issues.append("empty (no files)")
    if repo.stray_branches:
        issues.append(f"extra branches with no pull request: {', '.join(repo.stray_branches)}")
    # Each open pull request is one thing still to merge or close.
    issues.extend(f"pull request waiting: {title}" for title in repo.pull_titles)
    issues.extend(f"open issue: {title}" for title in repo.issue_titles)
    if repo.jobs == "off":
        issues.append(f"automated jobs switched off or failing: {', '.join(repo.job_problems)}")
    elif repo.jobs == "failing":
        issues.append(f"automated jobs failing: {', '.join(repo.job_problems)}")
    if not repo.has_readme:
        issues.append("no README")
    # An instructions file matters only where an assistant has actually worked:
    # Claude reads CLAUDE.md; the others read AGENTS.md (or GEMINI.md).
    if "Claude" in repo.ai_tools and not repo.has_claude_md:
        issues.append("no CLAUDE.md (Claude worked on it)")
    others = [tool for tool in repo.ai_tools if tool != "Claude"]
    if others and not repo.has_agents_md:
        issues.append(f"no AGENTS.md ({', '.join(others)} worked on it)")
    # Not on private repos: nobody else can reuse or search them (same rule as score.py).
    private = repo.visibility == "private"
    if not repo.license and not private:
        issues.append("no license")
    if not repo.description:
        issues.append("no description")
    if not repo.topics and not private:
        issues.append("no topics")
    # Only public, non-fork repos: nobody sees a private repo's preview, and a fork's is not yours to set.
    if repo.social_preview is False and repo.visibility == "public" and not repo.is_fork:
        issues.append("no social preview image")
    if not repo.has_gitignore:
        issues.append("no .gitignore")
    if not repo.has_tests_dir and has_code(repo):
        issues.append("no tests directory")
    # Forks are exempt: you
    # didn't choose to set up CI for someone else's code, so its absence on
    # a fork isn't a signal about you.
    if not repo.has_ci_config and not repo.is_fork and not repo.locked:
        issues.append("no CI config")
    if repo.language == "Python" and not repo.has_pyproject:
        issues.append("no pyproject.toml")
    elif repo.pyproject_problem:
        issues.append(f"pyproject.toml {repo.pyproject_problem}")
    # The package name is already a different project on PyPI: publishing under it would fail or
    # confuse people, so the name in pyproject.toml may need to change.
    if repo.pypi_status == "unverified" and repo.kind != "app":
        issues.append(f"PyPI name already used by another project: {repo.package_name}")
    if repo.branch_protected is False:
        issues.append("main branch not protected")
    if is_stale(repo.pushed, stale_days, today or date.today()):
        issues.append(f"stale (no push in {stale_days}+ days)")

    # has_src_layout is deliberately NOT flagged here: it's a real, useful
    # signal (surfaced in the renderers), but "should this repo use a src/
    # layout" depends on project shape in a way the others don't -- a
    # single-file tool repo (see one-file-tools' own CLAUDE.md) correctly
    # skips it on purpose. Treat it as something to eyeball, not enforce.

    # A finished project has nothing to do, whatever the checks would suggest.
    if finished(repo):
        issues = []

    return RepoHealth(repo=repo, issues=issues)


def check_all(
    repos: list[RepoInfo], *, stale_days: int = DEFAULT_STALE_DAYS, today: date | None = None
) -> list[RepoHealth]:
    """Check every repo, sorted worst-first (most issues first) so nothing
    with problems gets buried below healthy repos.
    """
    day = today or date.today()
    results = [check(r, stale_days=stale_days, today=day) for r in repos]
    return sorted(results, key=lambda h: (-h.issue_count, h.repo.full_name.lower()))
