"""Tests for done: the "ready to lock" checklist."""

from __future__ import annotations

from datetime import date

from repo_healthcheck import done
from repo_healthcheck.github_api import RepoInfo
from repo_healthcheck.health import check
from repo_healthcheck.score import Score, score_repo

TODAY = date(2026, 12, 21)


def _repo(**overrides: object) -> RepoInfo:
    defaults: dict[str, object] = dict(
        owner="o", name="w", full_name="o/w", description="d", visibility="public", is_fork=False, archived=False,
        license="MIT", has_readme=True, has_claude_md=True, has_src_layout=False, has_tests_dir=True,
        has_gitignore=True, has_ci_config=True, has_pyproject=True, branch_protected=True, contributors=1,
        topics=["x"], language="Python", pushed="2026-12-01", jobs="passing", branches=1, ai_tools=["Claude"],
        has_changelog=True, has_handoff=True, readme_reviewed="2026-12-10",
    )
    defaults.update(overrides)
    return RepoInfo(**defaults)  # type: ignore[arg-type]


def _score(repo: RepoInfo) -> Score:
    return score_repo(check(repo, today=TODAY), today=TODAY)


def _result(repo: RepoInfo, key: str) -> bool | None:
    return next(i.result for i in done.checklist(repo, _score(repo)) if i.key == key)


def test_a_repo_meeting_everything_is_ready() -> None:
    repo = _repo()
    assert done.is_ready(done.checklist(repo, _score(repo)), already_finished=False)


def test_finished_repos_are_not_offered_again() -> None:
    repo = _repo()
    assert not done.is_ready(done.checklist(repo, _score(repo)), already_finished=True)


def test_readme_check_expires_with_the_next_push() -> None:
    assert _result(_repo(readme_reviewed="2026-12-10", pushed="2026-12-01"), "readme") is True
    assert _result(_repo(readme_reviewed="2026-12-10", pushed="2026-12-15"), "readme") is False
    assert _result(_repo(readme_reviewed=""), "readme") is False


def test_open_pull_requests_or_issues_block_locking() -> None:
    assert _result(_repo(pull_titles=["#3 add x"]), "backlog") is False
    assert _result(_repo(), "backlog") is True


def test_pypi_and_release_apply_only_to_public_non_app_packages() -> None:
    pkg = dict(package_name="demo", package_version="1.0.0", pypi_status="published", latest_release="v1.0.0")
    assert _result(_repo(**pkg), "pypi") is True and _result(_repo(**pkg), "release") is True
    assert _result(_repo(**{**pkg, "latest_release": "v0.9.0"}), "release") is False
    assert _result(_repo(**{**pkg, "pypi_status": "unlisted"}), "pypi") is False
    assert _result(_repo(**pkg, kind="app"), "pypi") is None
    assert _result(_repo(**pkg, visibility="private"), "pypi") is None
    assert _result(_repo(), "pypi") is None


def test_social_and_topics_do_not_apply_to_private_repos() -> None:
    assert _result(_repo(visibility="private", topics=[], social_preview=False), "social") is None
    assert _result(_repo(visibility="private", topics=[]), "topics") is None
    assert _result(_repo(social_preview=False), "social") is False


def test_only_the_required_items_are_listed() -> None:
    repo = _repo()
    items = done.checklist(repo, _score(repo), ("fixes", "handoff"))
    assert [i.key for i in items] == ["fixes", "handoff"]
