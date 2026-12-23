"""Turn a repo's facts into a 0-100 score and an A-F grade.

``health.py`` answers "what is missing?" as a list of sentences. This module
answers "how healthy is it overall?" as one number, so repos can be ranked and
a scorecard can show progress.

How the score works: every check has a weight (``WEIGHTS``). A repo earns a
check's weight when it passes. A check that cannot be judged -- branch
protection on a private repo the plan can't read, CI on a fork, an
instructions file in a repo no assistant worked on -- is left out of both what
was earned and what was possible, so it never counts against the repo. The
score is earned / possible.

Not scored on purpose: open issues and pull requests. They are work in
progress, not setup quality, so a busy repo isn't marked down for being used.
They are still listed on the card as things to do.

Finished (locked, or HANDOFF says nothing is left) and archived repos get no
score, matching ``health.check``: nothing is expected of them.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date

from repo_healthcheck.github_api import RepoInfo
from repo_healthcheck.health import DEFAULT_STALE_DAYS, RepoHealth, finished, has_code, is_stale

__all__ = [
    "Check",
    "Score",
    "Summary",
    "WEIGHTS",
    "OPTIONAL_WEIGHTS",
    "CHECK_KEYS",
    "GRADE_CUTOFFS",
    "percent_of",
    "score_repo",
    "summarise",
]

# Points per check; they add up to 100 so a perfect repo scores exactly 100.
# Heavier = harder to recover from or more likely to hurt others: a repo with no
# license can't legally be reused, so it counts five times a missing topic.
# License and Topics are not judged on private repos (see _checks): nobody can reuse or search
# them, so a missing one is not a defect. A check that can't be judged leaves the total, not the score.
# These are a starting opinion, not a standard -- change them here.
WEIGHTS: dict[str, int] = {
    "README": 16,
    "License": 16,
    "Branch protected": 10,
    "Jobs passing": 10,
    "Tests": 12,
    "CI configured": 11,
    ".gitignore": 7,
    "Description": 6,
    "Instructions file": 5,
    "No stray branches": 4,
    "Has files": 3,
    # Review-only: a repo nobody has pushed to lately may be finished, not neglected, so this is
    # shown as "worth a look" but never changes the score.
    "Recent push": 0,
}

# Optional checks: off unless the person switches them on (the page has the toggles; the
# command line passes ``optional=``). They sit outside the 100 above: when on, their weight is
# added to both what a repo could earn and what it did earn, so the score stays a percentage.
OPTIONAL_WEIGHTS: dict[str, int] = {
    "Topics": 3,
    "Social preview": 3,
}

# Short stable id of each check, used by the pages (dashboard.js has the same list for its
# column order; a test keeps the two in step). Same keys as the weights above, by label.
CHECK_KEYS: dict[str, str] = {
    "README": "readme",
    "License": "license",
    "Branch protected": "protected",
    "Jobs passing": "jobs",
    "Tests": "tests",
    "CI configured": "ci",
    ".gitignore": "gitignore",
    "Description": "description",
    "Instructions file": "instructions",
    "Recent push": "fresh",
    "No stray branches": "branches",
    "Topics": "topics",
    "Social preview": "social",
    "Has files": "files",
}

# (minimum percent, grade), best first. The usual school scale.
GRADE_CUTOFFS: tuple[tuple[int, str], ...] = ((90, "A"), (80, "B"), (70, "C"), (60, "D"), (0, "F"))

# Card states. Only "scored" repos have a number.
SCORED, FINISHED, ARCHIVED = "scored", "finished", "archived"

# How many of the most-missed checks the summary lists.
TOP_GAPS = 5


@dataclass(frozen=True)
class Check:
    """One scored check: ``passed`` is ``None`` when it can't be judged for this repo."""

    label: str
    weight: int
    passed: bool | None


@dataclass(frozen=True)
class Score:
    """A repo's checks, number and grade. ``percent``/``grade`` are ``None``/``""`` unless scored."""

    health: RepoHealth
    state: str
    checks: tuple[Check, ...]
    percent: int | None
    grade: str


@dataclass(frozen=True)
class Summary:
    """The whole-report numbers: average, grade counts, and the most-missed checks."""

    scored: int
    average: int | None
    grade: str
    grades: dict[str, int]
    top_gaps: list[tuple[str, int]]


def percent_of(earned: int, possible: int) -> int:
    """``100 * earned / possible`` rounded half up (52.5 -> 53), in whole-number arithmetic.

    Not ``round()``: Python rounds halves to the nearest even number (52.5 -> 52), while the
    dashboard page's ``Math.round`` rounds them up, so the two would disagree by a point.
    """
    return (200 * earned + possible) // (2 * possible)


def grade_for(percent: int) -> str:
    for cutoff, letter in GRADE_CUTOFFS:
        if percent >= cutoff:
            return letter
    return GRADE_CUTOFFS[-1][1]  # unreachable for percent >= 0; keeps the type checker honest


def _jobs_result(repo: RepoInfo) -> bool | None:
    if repo.jobs in ("failing", "off"):
        return False
    # "none" (no workflows) is the CI check's business; "" means not checked.
    return True if repo.jobs == "passing" else None


def _instructions_result(repo: RepoInfo) -> bool | None:
    """CLAUDE.md where Claude worked, AGENTS.md where another assistant did; else not applicable."""
    claude = "Claude" in repo.ai_tools
    others = any(tool != "Claude" for tool in repo.ai_tools)
    if not claude and not others:
        return None
    return (not claude or repo.has_claude_md) and (not others or repo.has_agents_md)


def _social_result(repo: RepoInfo) -> bool | None:
    """Public non-fork repos only, and only when GitHub would tell us (needs a token)."""
    if repo.visibility != "public" or repo.is_fork:
        return None
    return repo.social_preview


def _checks(repo: RepoInfo, stale_days: int, today: date) -> tuple[Check, ...]:
    results: dict[str, bool | None] = {
        "README": repo.has_readme,
        "License": None if repo.visibility == "private" else bool(repo.license),
        "Branch protected": repo.branch_protected,
        "Jobs passing": _jobs_result(repo),
        "Tests": repo.has_tests_dir if has_code(repo) else None,  # nothing to test in a pages-only repo
        # Not judged on forks (not your code) or locked repos (nothing can be pushed, so CI would never run).
        "CI configured": None if repo.is_fork or repo.locked else repo.has_ci_config,
        ".gitignore": repo.has_gitignore,
        "Description": bool(repo.description),
        "Instructions file": _instructions_result(repo),
        "Recent push": not is_stale(repo.pushed, stale_days, today),
        "No stray branches": None if repo.branches is None else not repo.stray_branches,
        "Topics": None if repo.visibility == "private" else bool(repo.topics),
        "Social preview": _social_result(repo),
        "Has files": None if repo.branches is None else repo.branches > 0,
    }
    # A written-down exception (waivers.py) takes the check out of the score like "can't be judged".
    results = {label: None if CHECK_KEYS[label] in repo.waived else result for label, result in results.items()}
    weights = {**WEIGHTS, **OPTIONAL_WEIGHTS}
    return tuple(Check(label, weights[label], results[label]) for label in weights)


def score_repo(
    health: RepoHealth,
    *,
    stale_days: int = DEFAULT_STALE_DAYS,
    today: date | None = None,
    optional: frozenset[str] = frozenset(),
) -> Score:
    """Score one already-health-checked repo.

    ``optional`` names the optional checks (labels from ``OPTIONAL_WEIGHTS``) switched on. A check
    counts only if it is core (weight above zero) or switched on.
    """
    repo = health.repo
    checks = _checks(repo, stale_days, today or date.today())
    if repo.archived:
        return Score(health, ARCHIVED, checks, None, "")
    if finished(repo):
        return Score(health, FINISHED, checks, None, "")
    counted = [c for c in checks if c.label not in OPTIONAL_WEIGHTS or c.label in optional]
    possible = sum(c.weight for c in counted if c.passed is not None)
    earned = sum(c.weight for c in counted if c.passed)
    if not possible:  # nothing could be judged: don't invent a score
        return Score(health, SCORED, checks, None, "")
    percent = percent_of(earned, possible)
    return Score(health, SCORED, checks, percent, grade_for(percent))


def summarise(scores: list[Score]) -> Summary:
    """Average over scored repos, a count per grade, and the checks most repos fail."""
    numbered = [s for s in scores if s.percent is not None]
    grades = {letter: 0 for _, letter in GRADE_CUTOFFS}
    for s in numbered:
        grades[s.grade] += 1
    total = sum(s.percent for s in numbered if s.percent is not None)
    average = percent_of(total, 100 * len(numbered)) if numbered else None
    missed = Counter(
        c.label for s in numbered for c in s.checks if c.passed is False and c.weight and c.label not in OPTIONAL_WEIGHTS
    )
    return Summary(
        scored=len(numbered),
        average=average,
        grade=grade_for(average) if average is not None else "",
        grades=grades,
        top_gaps=missed.most_common(TOP_GAPS),
    )
