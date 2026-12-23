from __future__ import annotations

from datetime import date

from repo_healthcheck import health
from repo_healthcheck.github_api import RepoInfo


def _repo(**overrides: object) -> RepoInfo:
    defaults: dict[str, object] = dict(
        owner="octocat",
        name="widget",
        full_name="octocat/widget",
        description="a widget",
        visibility="public",
        is_fork=False,
        archived=False,
        license="MIT",
        has_readme=True,
        has_claude_md=True,
        has_src_layout=True,
        has_tests_dir=True,
        has_gitignore=True,
        has_ci_config=True,
        has_pyproject=True,
        branch_protected=True,
        contributors=3,
        topics=["cli"],
        stars=1,
        forks=0,
        open_issues=0,
        default_branch="main",
        created="2020-01-01",
        updated="2024-01-01",
        pushed="2024-01-01",
        url="https://github.com/octocat/widget",
    )
    defaults.update(overrides)
    return RepoInfo(**defaults)  # type: ignore[arg-type]


def test_healthy_repo_has_no_issues() -> None:
    result = health.check(_repo(), today=date(2024, 2, 1))
    assert result.is_healthy
    assert result.issues == []


def test_flags_missing_readme() -> None:
    result = health.check(_repo(has_readme=False), today=date(2024, 2, 1))
    assert "no README" in result.issues


def test_flags_missing_claude_md() -> None:
    repo = _repo(has_claude_md=False, ai_tools=["Claude"])
    assert "no CLAUDE.md (Claude worked on it)" in health.check(repo, today=date(2024, 2, 1)).issues


def test_instructions_files_only_matter_where_an_assistant_worked() -> None:
    nobody = _repo(has_claude_md=False, has_agents_md=False, ai_tools=[])
    assert health.check(nobody, today=date(2024, 2, 1)).is_healthy
    gemini = _repo(has_claude_md=False, has_agents_md=False, ai_tools=["Gemini"])
    assert health.check(gemini, today=date(2024, 2, 1)).issues == ["no AGENTS.md (Gemini worked on it)"]


def test_flags_missing_license() -> None:
    result = health.check(_repo(license=""), today=date(2024, 2, 1))
    assert "no license" in result.issues


def test_working_alone_is_not_a_problem() -> None:
    assert health.check(_repo(contributors=1), today=date(2024, 2, 1)).is_healthy


def test_flags_leftover_branches_failing_jobs_and_empty() -> None:
    repo = _repo(branches=0, stray_branches=["old"], jobs="off", job_problems=["nightly"])
    issues = health.check(repo, today=date(2024, 2, 1)).issues
    assert "empty (no files)" in issues
    assert "extra branches with no pull request: old" in issues
    assert "automated jobs switched off or failing: nightly" in issues


def test_unchecked_activity_is_not_flagged() -> None:
    assert health.check(_repo(branches=None, jobs=""), today=date(2024, 2, 1)).is_healthy


def test_forks_are_not_flagged_for_missing_ci_config() -> None:
    result = health.check(_repo(has_ci_config=False, is_fork=True), today=date(2024, 2, 1))
    assert "no CI config" not in result.issues



def test_flags_missing_description_and_topics() -> None:
    result = health.check(_repo(description="", topics=[]), today=date(2024, 2, 1))
    assert "no description" in result.issues
    assert "no topics" in result.issues


def test_flags_missing_gitignore_tests_and_ci() -> None:
    result = health.check(
        _repo(has_gitignore=False, has_tests_dir=False, has_ci_config=False, language="Python"),
        today=date(2024, 2, 1),
    )
    assert "no .gitignore" in result.issues
    assert "no tests directory" in result.issues
    assert "no CI config" in result.issues


def test_flags_missing_pyproject_only_for_python() -> None:
    result = health.check(_repo(language="Python", has_pyproject=False), today=date(2024, 2, 1))
    assert "no pyproject.toml" in result.issues


def test_missing_pyproject_not_flagged_for_non_python() -> None:
    result = health.check(_repo(language="JavaScript", has_pyproject=False), today=date(2024, 2, 1))
    assert "no pyproject.toml" not in result.issues


def test_flags_unprotected_branch() -> None:
    result = health.check(_repo(branch_protected=False), today=date(2024, 2, 1))
    assert "main branch not protected" in result.issues


def test_unknown_branch_protection_not_flagged() -> None:
    result = health.check(_repo(branch_protected=None), today=date(2024, 2, 1))
    assert "main branch not protected" not in result.issues


def test_src_layout_never_flagged_as_issue() -> None:
    result = health.check(_repo(has_src_layout=False), today=date(2024, 2, 1))
    assert not any("src" in issue for issue in result.issues)


def test_flags_stale_repo() -> None:
    result = health.check(_repo(pushed="2023-01-01"), stale_days=180, today=date(2024, 2, 1))
    assert any(issue.startswith("stale") for issue in result.issues)


def test_recent_push_not_stale() -> None:
    result = health.check(_repo(pushed="2024-01-15"), stale_days=180, today=date(2024, 2, 1))
    assert not any(issue.startswith("stale") for issue in result.issues)


def test_archived_repo_has_no_issues_regardless() -> None:
    result = health.check(
        _repo(archived=True, has_readme=False, license="", description="", topics=[]),
        today=date(2024, 2, 1),
    )
    assert result.is_healthy


def test_check_all_sorts_worst_first() -> None:
    healthy = _repo(full_name="a/healthy")
    unhealthy = _repo(full_name="b/unhealthy", has_readme=False, license="")
    results = health.check_all([healthy, unhealthy], today=date(2024, 2, 1))
    assert results[0].repo.full_name == "b/unhealthy"
    assert results[1].repo.full_name == "a/healthy"


def test_each_open_pull_request_is_one_thing_to_fix() -> None:
    result = health.check(_repo(pull_titles=["#1 a", "#2 b"]), today=date(2024, 2, 1))
    assert result.issue_count == 2


def test_flags_public_repo_with_no_social_preview() -> None:
    assert "no social preview image" in health.check(_repo(social_preview=False), today=date(2024, 2, 1)).issues


def test_social_preview_ignored_when_unknown_private_or_fork() -> None:
    for repo in (_repo(social_preview=None), _repo(social_preview=False, visibility="private"),
                 _repo(social_preview=False, is_fork=True), _repo(social_preview=True)):
        assert "no social preview image" not in health.check(repo, today=date(2024, 2, 1)).issues


def test_private_repos_are_not_flagged_for_license_or_topics() -> None:
    issues = health.check(_repo(visibility="private", license="", topics=[]), today=date(2024, 2, 1)).issues
    assert "no license" not in issues and "no topics" not in issues
    public = health.check(_repo(visibility="public", license="", topics=[]), today=date(2024, 2, 1)).issues
    assert "no license" in public and "no topics" in public


def test_no_tests_flag_for_pages_only_repos() -> None:
    for language in ("HTML", "CSS", ""):
        result = health.check(_repo(has_tests_dir=False, language=language), today=date(2024, 2, 1))
        assert "no tests directory" not in result.issues


def test_marked_finished_in_settings_counts_as_finished() -> None:
    assert health.finished(_repo(marked_finished="done for now"))
    assert not health.finished(_repo())
