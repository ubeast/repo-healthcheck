from __future__ import annotations

from repo_healthcheck import health, render_dashboard
from repo_healthcheck.github_api import RepoInfo
from repo_healthcheck.health import RepoHealth


def _repo(**overrides: object) -> RepoInfo:
    defaults: dict[str, object] = dict(
        owner="octocat",
        name="widget",
        full_name="octocat/widget",
        description="a widget",
        visibility="public",
        is_fork=False,
        archived=False,
        license="",
        has_readme=False,
        has_claude_md=False,
        has_src_layout=False,
        has_tests_dir=False,
        has_gitignore=False,
        has_ci_config=False,
        has_pyproject=False,
        branch_protected=None,
        contributors=1,
        topics=[],
        language="",
        stars=0,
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


def test_render_includes_repo_name_and_doctype() -> None:
    r = _repo()
    result = RepoHealth(repo=r, issues=["no README", "no license"])
    out = render_dashboard.render([result])
    # single-owner report: shown by short name, full name kept in its title attribute
    assert ">widget<" in out
    assert 'title="octocat/widget"' in out
    assert "<!doctype html>" in out


def test_render_shows_full_name_only_for_non_primary_owner() -> None:
    primary = RepoHealth(repo=_repo(owner="acme", full_name="acme/one", name="one"), issues=[])
    other = RepoHealth(repo=_repo(owner="acme", full_name="acme/two", name="two"), issues=[])
    outsider = RepoHealth(repo=_repo(owner="beta", full_name="beta/three", name="three"), issues=[])
    out = render_dashboard.render([primary, other, outsider])
    assert ">beta/three<" in out
    assert ">one<" in out
    assert ">two<" in out
    assert ">acme/one<" not in out
    assert ">acme/two<" not in out


def test_render_escapes_html_in_fields() -> None:
    r = _repo(description="<script>alert(1)</script>")
    result = RepoHealth(repo=r, issues=[])
    out = render_dashboard.render([result])
    assert "<script>alert(1)</script>" not in out


def test_render_shows_tristate_badges_distinctly() -> None:
    protected_true = RepoHealth(repo=_repo(full_name="a/protected", branch_protected=True), issues=[])
    protected_false = RepoHealth(repo=_repo(full_name="b/unprotected", branch_protected=False), issues=[])
    protected_unknown = RepoHealth(repo=_repo(full_name="c/unknown", branch_protected=None), issues=[])
    out = render_dashboard.render([protected_true, protected_false, protected_unknown])
    assert 'class="badge-pill good">protected' in out
    assert 'class="badge-pill bad">not protected' in out
    assert 'class="badge-pill na">unknown' in out


def test_render_scope_reflects_actual_owners() -> None:
    a = RepoHealth(repo=_repo(full_name="acme/one", owner="acme"), issues=[])
    b = RepoHealth(repo=_repo(full_name="beta/two", owner="beta"), issues=[])
    out = render_dashboard.render([a, b])
    assert "acme" in out and "beta" in out


def test_render_handles_empty_results_without_crashing() -> None:
    out = render_dashboard.render([])
    assert "<!doctype html>" in out
    assert ">0<" in out  # repo count


def test_render_includes_fork_and_visibility_buttons() -> None:
    forked = RepoHealth(repo=_repo(full_name="acme/fork", is_fork=True), issues=[])
    original = RepoHealth(repo=_repo(full_name="acme/original", visibility="private"), issues=[])
    out = render_dashboard.render([forked, original])
    assert 'data-fork="true"' in out
    assert 'data-fork="false"' in out
    assert 'data-toggle="fork"' in out
    assert 'data-visibility="private"' in out
    assert ">Private</span>" in out


def test_render_card_shows_branches_jobs_and_website() -> None:
    repo = _repo(branches=3, open_prs=1, open_issues=4, jobs="failing", job_problems=["nightly"],
                 has_site=True, site_url="https://octocat.github.io/widget/")
    out = render_dashboard.render([RepoHealth(repo=repo, issues=[])])
    assert "<dt>Branches</dt><dd>3</dd>" in out
    assert "failing: nightly" in out
    assert "<dt>Open issues</dt><dd>3</dd>" in out
    assert 'href="https://octocat.github.io/widget/"' in out


def test_render_includes_sort_data_attributes() -> None:
    out = render_dashboard.render([RepoHealth(repo=_repo(forks=3, branches=2), issues=[])])
    assert 'data-sort-forks="3"' in out
    assert 'data-sort-branches="2"' in out
    assert 'data-sort-key="gaps"' in out


def test_render_rewards_clean_repos_and_counts_what_is_left() -> None:
    clean = RepoHealth(repo=_repo(full_name="a/clean"), issues=[])
    messy = RepoHealth(repo=_repo(full_name="a/messy"), issues=["no license", "no topics"])
    out = render_dashboard.render([clean, messy])
    assert "Congratulations! Nothing left to fix." in out
    assert "<b>2</b> to fix" in out
    assert "<b>1</b> of 2 repos all clear" in out
    assert 'data-fix="0"' in out and 'data-fix="2"' in out
    assert 'aria-label="3 of 3 stars"' in out and 'aria-label="2 of 3 stars"' in out
    assert "no license" in out.split('data-search="')[2].split('"')[0]


def test_render_cheers_when_everything_is_clean() -> None:
    out = render_dashboard.render([RepoHealth(repo=_repo(), issues=[])])
    assert "Every repo is all clear." in out


def test_links_open_in_a_new_tab_and_long_lists_fold() -> None:
    issues = [f"open issue: #{n}" for n in range(8)]
    out = render_dashboard.render([RepoHealth(repo=_repo(), issues=issues)])
    assert '<base target="_blank">' in out
    assert "<summary>Show 3 more</summary>" in out


def test_every_card_can_be_marked_finished() -> None:
    out = render_dashboard.render([RepoHealth(repo=_repo(), issues=["no CI config"])])
    assert "Mark as finished" in out
    assert "var n = on ? 0 :" in out

def test_page_can_be_saved_as_utf8_and_cleared() -> None:
    out = render_dashboard.render([RepoHealth(repo=_repo(), issues=[])])
    out.encode("utf-8")
    assert "Clear all filters" in out
    assert "\u2715 Not: " in out


def test_finished_repo_has_nothing_to_do() -> None:
    assert health.check(_repo(handoff_done=True, issue_titles=["#1 x"])).issues == []
    result = health.check(_repo(locked=True, branch_protected=True))
    assert result.issues == []
    out = render_dashboard.render([result])
    assert "Finished: locked on GitHub" in out
    assert 'class="finish"' not in out
    assert 'data-gaps=""' in out


def test_finished_repos_can_be_filtered() -> None:
    out = render_dashboard.render([])
    assert 'data-toggle="finished" data-value="true"' in out
    assert "hay += ' finished'" in out
