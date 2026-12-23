"""Tests for fix_links: the prompt and/or GitHub link offered for each kind of problem."""

from __future__ import annotations

from repo_healthcheck.fix_links import fix_for
from repo_healthcheck.github_api import RepoInfo


def _repo(**overrides: object) -> RepoInfo:
    defaults: dict[str, object] = dict(
        owner="octocat", name="widget", full_name="octocat/widget", description="A widget tool",
        visibility="public", is_fork=False, archived=False, license="MIT", has_readme=True,
        has_claude_md=True, has_src_layout=False, has_tests_dir=True, has_gitignore=True,
        has_ci_config=True, has_pyproject=True, branch_protected=True, contributors=1,
        language="Python", url="https://github.com/octocat/widget",
    )
    defaults.update(overrides)
    return RepoInfo(**defaults)  # type: ignore[arg-type]


def test_missing_file_problems_get_a_task_and_no_github_link() -> None:
    """The user asked that files are written for them, not that they are sent to GitHub."""
    for gap in ("readme", "gitignore", "claude_md", "agents_md", "tests", "ci", "pyproject", "license"):
        fix = fix_for(_repo(), gap)
        assert fix is not None and fix.task and not fix.url, gap


def test_task_is_repo_agnostic_and_target_names_the_repo() -> None:
    """The task is written once for many repos; only the target line is per repo."""
    fix = fix_for(_repo(), "readme")
    assert fix is not None
    assert "octocat/widget" not in fix.task and "README.md" in fix.task
    assert "octocat/widget" in fix.target and "Python" in fix.target
    assert fix.target.count("\n") == 0 and fix.name == "README.md"  # one line, plus a short label


def test_two_repos_share_the_same_task_text() -> None:
    a = fix_for(_repo(), "readme")
    b = fix_for(_repo(full_name="octocat/other", name="other"), "readme")
    assert a is not None and b is not None and a.task == b.task and a.target != b.target


def test_tests_task_forbids_placeholder_tests() -> None:
    fix = fix_for(_repo(), "tests")
    assert fix is not None and "placeholder" in fix.task


def test_settings_problems_keep_a_link() -> None:
    fix = fix_for(_repo(), "protected")
    assert fix is not None and fix.url.endswith("/settings/branches") and fix.task
    assert fix_for(_repo(), "jobs").url.endswith("/actions")  # type: ignore[union-attr]


def test_pull_request_and_issue_link_to_their_own_number() -> None:
    pr = fix_for(_repo(), "pulls", "#22 Fix a thing")
    issue = fix_for(_repo(), "issues", "#7 Broken")
    assert pr is not None and pr.url.endswith("/pull/22") and not pr.task
    assert issue is not None and issue.url.endswith("/issues/7")
    assert fix_for(_repo(), "issues", "no number").url.endswith("/issues")  # type: ignore[union-attr]


def test_no_runnable_command_with_made_up_values() -> None:
    """A placeholder topic list or 'TODO' description must never be offered as a runnable command."""
    for gap in ("description", "topics"):
        fix = fix_for(_repo(), gap)
        assert fix is not None and "command" not in fix.to_dict()
        assert "approve" in fix.task  # the AI proposes real values and waits for a yes


def test_gitlab_repos_and_unknown_gaps_get_nothing() -> None:
    assert fix_for(_repo(platform="gitlab"), "readme") is None
    assert fix_for(_repo(), "something_else") is None



def test_every_task_has_a_plain_words_explanation() -> None:
    """The Fix Planner shows what/why under each choice, so no task may lack them."""
    from repo_healthcheck.fix_links import _TASKS, EXPLAIN

    assert set(_TASKS) <= set(EXPLAIN)
    assert all(what and why for what, why in EXPLAIN.values())


def test_every_task_says_who_can_finish_it() -> None:
    """The planner labels each fix as AI-does-it, AI-drafts or you-do-it; none may be unlabelled."""
    from repo_healthcheck.fix_links import _TASKS, WHO, WHO_LABELS

    assert set(_TASKS) <= set(WHO) and set(WHO.values()) <= set(WHO_LABELS)
    fix = fix_for(_repo(), "protected")
    assert fix is not None and fix.who == "you" and fix.url  # a GitHub-side change comes with a link
