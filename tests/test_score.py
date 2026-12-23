"""Tests for scoring (``score.py``): weights, what counts as not-applicable, grades, summary."""

from __future__ import annotations

from datetime import date

import pytest

from repo_healthcheck import score
from repo_healthcheck.github_api import RepoInfo
from repo_healthcheck.health import check

TODAY = date(2026, 12, 20)


def _repo(**overrides: object) -> RepoInfo:
    """A repo that passes every check."""
    defaults: dict[str, object] = dict(
        owner="o", name="r", full_name="o/r", description="d", visibility="public", is_fork=False,
        archived=False, license="MIT", has_readme=True, has_claude_md=True, has_src_layout=False,
        has_tests_dir=True, has_gitignore=True, has_ci_config=True, has_pyproject=True,
        branch_protected=True, contributors=1, topics=["x"], language="Python", pushed="2026-12-01",
        url="https://github.com/o/r", jobs="passing", branches=1, ai_tools=["Claude"],
    )
    defaults.update(overrides)
    return RepoInfo(**defaults)  # type: ignore[arg-type]


def _score(**overrides: object) -> score.Score:
    return score.score_repo(check(_repo(**overrides), today=TODAY), today=TODAY)


def _by_label(s: score.Score) -> dict[str, bool | None]:
    return {c.label: c.passed for c in s.checks}


def test_weights_add_up_to_one_hundred() -> None:
    assert sum(score.WEIGHTS.values()) == 100


def test_optional_checks_count_only_when_switched_on() -> None:
    repo = check(_repo(topics=[]), today=TODAY)
    off = score.score_repo(repo, today=TODAY)
    on = score.score_repo(repo, today=TODAY, optional=frozenset({"Topics"}))
    assert off.percent == 100  # a missing topic is not judged unless asked for
    assert on.percent is not None and on.percent < 100


def test_recent_push_is_review_only() -> None:
    """A stale repo is flagged but loses no points: it may simply be finished."""
    assert score.WEIGHTS["Recent push"] == 0
    assert _score(pushed="2020-01-01").percent == 100


def test_perfect_repo_scores_100_grade_a() -> None:
    s = _score()
    assert (s.percent, s.grade, s.state) == (100, "A", "scored")


def test_missing_license_costs_its_weight() -> None:
    s = _score(license="")
    assert s.percent == 100 - score.WEIGHTS["License"]
    assert _by_label(s)["License"] is False


def test_unknown_protection_is_left_out_not_counted_against() -> None:
    s = _score(branch_protected=None)
    assert _by_label(s)["Branch protected"] is None
    assert s.percent == 100  # 90 of 90 possible


def test_unprotected_is_counted_against() -> None:
    assert _score(branch_protected=False).percent == 100 - score.WEIGHTS["Branch protected"]


def test_fork_is_not_marked_down_for_no_ci() -> None:
    s = _score(is_fork=True, has_ci_config=False)
    assert _by_label(s)["CI configured"] is None
    assert s.percent == 100


@pytest.mark.parametrize(
    ("jobs", "expected"), [("passing", True), ("failing", False), ("off", False), ("none", None), ("", None)]
)
def test_jobs_result(jobs: str, expected: bool | None) -> None:
    assert _by_label(_score(jobs=jobs))["Jobs passing"] is expected


def test_instructions_file_only_applies_where_an_assistant_worked() -> None:
    assert _by_label(_score(has_claude_md=False, ai_tools=[]))["Instructions file"] is None
    assert _by_label(_score(has_claude_md=False, ai_tools=["Claude"]))["Instructions file"] is False
    assert _by_label(_score(has_agents_md=False, ai_tools=["Codex"]))["Instructions file"] is False
    both_missing_one = _score(ai_tools=["Claude", "Codex"], has_claude_md=True, has_agents_md=False)
    assert _by_label(both_missing_one)["Instructions file"] is False
    ok = _score(ai_tools=["Claude", "Codex"], has_claude_md=True, has_agents_md=True)
    assert _by_label(ok)["Instructions file"] is True


def test_stale_repo_loses_recent_push() -> None:
    s = _score(pushed="2025-01-01")
    assert _by_label(s)["Recent push"] is False


def test_stray_branches_and_empty_repo() -> None:
    assert _by_label(_score(stray_branches=["old"]))["No stray branches"] is False
    empty = _score(branches=0)
    assert _by_label(empty)["Has files"] is False
    assert _by_label(_score(branches=None))["Has files"] is None


def test_open_issues_and_pull_requests_are_not_scored() -> None:
    busy = _score(open_issues=20, open_prs=5, issue_titles=["#1 a"], pull_titles=["#2 b"])
    assert busy.percent == 100


def test_finished_and_archived_get_no_number() -> None:
    finished = _score(locked=True, has_readme=False)
    archived = _score(archived=True, has_readme=False)
    assert (finished.state, finished.percent, finished.grade) == ("finished", None, "")
    assert (archived.state, archived.percent, archived.grade) == ("archived", None, "")


@pytest.mark.parametrize(
    ("percent", "grade"),
    [(100, "A"), (90, "A"), (89, "B"), (80, "B"), (79, "C"), (70, "C"), (69, "D"), (60, "D"), (59, "F"), (0, "F")],
)
def test_grade_boundaries(percent: int, grade: str) -> None:
    assert score.grade_for(percent) == grade


def test_repo_failing_everything_judgeable_scores_zero() -> None:
    repo = _repo(
        has_readme=False, license="", branch_protected=False, jobs="failing", has_tests_dir=False,
        has_ci_config=False, has_gitignore=False, description="", has_claude_md=False, pushed="2020-01-01",
        stray_branches=["x"], topics=[], branches=0,
    )
    s = score.score_repo(check(repo, today=TODAY), today=TODAY)
    assert (s.percent, s.grade) == (0, "F")


def test_summary_average_grades_and_top_gaps() -> None:
    scores = [
        _score(),
        _score(license=""),
        _score(license="", has_readme=False),
        _score(locked=True),
    ]
    summary = score.summarise(scores)
    assert summary.scored == 3
    lic, rdm = score.WEIGHTS["License"], score.WEIGHTS["README"]
    assert summary.average == round((100 + (100 - lic) + (100 - lic - rdm)) / 3)
    assert summary.grades["A"] == 1 and sum(summary.grades.values()) == 3
    assert summary.top_gaps[0] == ("License", 2)


def test_summary_of_nothing() -> None:
    summary = score.summarise([])
    assert (summary.scored, summary.average, summary.grade, summary.top_gaps) == (0, None, "", [])


@pytest.mark.parametrize(
    ("earned", "possible", "expected"),
    [(21, 40, 53), (1, 8, 13), (1, 3, 33), (2, 3, 67), (0, 5, 0), (7, 7, 100)],
)
def test_percent_rounds_halves_up_like_the_page(earned: int, possible: int, expected: int) -> None:
    """Python's round() would give 52 for 52.5; the dashboard's Math.round gives 53, and they must agree."""
    assert score.percent_of(earned, possible) == expected


def test_check_keys_cover_every_weighted_check() -> None:
    assert set(score.CHECK_KEYS) == set(score.WEIGHTS) | set(score.OPTIONAL_WEIGHTS)
    assert len(set(score.CHECK_KEYS.values())) == len(score.CHECK_KEYS)


def test_license_and_topics_are_not_judged_on_private_repos() -> None:
    """Nobody can reuse or search a private repo, so these two are left out of the score."""
    s = _score(visibility="private", license="", topics=[])
    by_label = {c.label: c.passed for c in s.checks}
    assert by_label["License"] is None and by_label["Topics"] is None
    assert s.percent == 100  # nothing else is missing, so leaving them out must not cost anything


def test_license_still_counts_on_public_repos() -> None:
    s = _score(visibility="public", license="")
    assert {c.label: c.passed for c in s.checks}["License"] is False and s.percent is not None and s.percent < 100


def test_ci_is_not_judged_on_a_locked_repo() -> None:
    """Nothing can be pushed to a locked repo, so CI would never run: it is neither a pass nor a fail."""
    assert _by_label(_score(locked=True, has_ci_config=False))["CI configured"] is None
    assert _by_label(_score(has_ci_config=False))["CI configured"] is False  # an unlocked repo still is


def test_tests_are_not_judged_on_pages_only_or_languageless_repos() -> None:
    for language in ("HTML", "CSS", ""):
        assert _by_label(_score(language=language, has_tests_dir=False))["Tests"] is None
    assert _by_label(_score(language="Python", has_tests_dir=False))["Tests"] is False
