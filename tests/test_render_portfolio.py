"""Tests for the portfolio dashboard data (``render_portfolio.py``) and its page script.

The page itself is JavaScript and is not run here (no browser). What is tested is the contract:
the data the page receives, that no rule is hardcoded in the script, and that the script and
Python agree on the list of checks.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from repo_healthcheck import render_portfolio, score
from repo_healthcheck.github_api import RepoInfo
from repo_healthcheck.health import check

TODAY = date(2026, 12, 20)
JS = (render_portfolio.ASSETS_DIR / "dashboard.js").read_text(encoding="utf-8")


def _repo(**overrides: object) -> RepoInfo:
    defaults: dict[str, object] = dict(
        owner="octocat", name="widget", full_name="octocat/widget", description="d", visibility="public",
        is_fork=False, archived=False, license="MIT", has_readme=True, has_claude_md=True,
        has_src_layout=False, has_tests_dir=True, has_gitignore=True, has_ci_config=True, has_pyproject=True,
        branch_protected=True, contributors=1, topics=["x"], language="Python", pushed="2026-12-01",
        url="https://github.com/octocat/widget", jobs="passing", branches=1, ai_tools=["Claude"],
    )
    defaults.update(overrides)
    return RepoInfo(**defaults)  # type: ignore[arg-type]


def _render(*repos: RepoInfo) -> str:
    return render_portfolio.render([check(r, today=TODAY) for r in repos], today=TODAY)


def _data(page: str) -> dict[str, Any]:
    match = re.search(r'<script id="repo-data" type="application/json">(.*?)</script>', page, re.DOTALL)
    assert match, "page has no data block"
    return json.loads(match.group(1).replace("<\\/", "</"))  # type: ignore[no-any-return]


def test_page_is_complete_with_no_unfilled_markers() -> None:
    page = _render(_repo())
    assert page.startswith("<!doctype html>")
    assert not re.search(r"\{\{[A-Z_]+\}\}", page)


def test_page_wide_settings_come_from_python() -> None:
    data = _data(_render(_repo()))
    assert data["generated"] == "2026-12-20"
    assert data["stale_days"] == 180
    assert data["primary_owner"] == "octocat"
    assert data["grade_cutoffs"][0] == [90, "A"]
    every = {**score.WEIGHTS, **score.OPTIONAL_WEIGHTS}
    assert data["check_weights"] == {score.CHECK_KEYS[k]: w for k, w in every.items()}
    assert sorted(data["optional_checks"]) == sorted(score.CHECK_KEYS[k] for k in score.OPTIONAL_WEIGHTS)


def test_stale_days_setting_reaches_the_page() -> None:
    page = render_portfolio.render([check(_repo(), today=TODAY)], stale_days=30, today=TODAY)
    assert _data(page)["stale_days"] == 30


def test_healthy_repo_record() -> None:
    rec = _data(_render(_repo()))["repos"][0]
    assert rec["gaps"] == [] and rec["fix_items"] == []
    assert all(c["result"] != "fail" for c in rec["scored_checks"])  # "na" is fine, e.g. social preview unknown
    assert len(rec["scored_checks"]) == len(score.WEIGHTS) + len(score.OPTIONAL_WEIGHTS)


def test_failing_check_is_marked_and_its_fix_item_is_linked_to_it() -> None:
    rec = _data(_render(_repo(license="")))["repos"][0]
    assert {c["key"]: c["result"] for c in rec["scored_checks"]}["license"] == "fail"
    item = rec["fix_items"][0]
    assert len(rec["fix_items"]) == 1
    assert {k: item[k] for k in ("kind", "detail", "key", "check", "pri")} == {
        "kind": "no license", "detail": "", "key": "license", "check": "license", "pri": "p1"}
    assert "LICENSE" in item["fix"]["task"] and not item["fix"]["url"]  # a task, not a GitHub page
    assert rec["gaps"] == ["license"]


def test_not_applicable_checks_are_listed() -> None:
    rec = _data(_render(_repo(branch_protected=None, is_fork=True, language="Go", ai_tools=[])))["repos"][0]
    assert {"protected", "ci", "pyproject", "claude_md", "agents_md"} <= set(rec["excluded"])
    assert {c["key"]: c["result"] for c in rec["scored_checks"]}["protected"] == "na"


def test_pull_requests_and_issues_are_backlog_and_unscored() -> None:
    rec = _data(_render(_repo(pull_titles=["#2 b"], issue_titles=["#1 a"], open_prs=1, open_issues=1)))["repos"][0]
    assert {i["kind"]: (i["pri"], i["check"]) for i in rec["fix_items"]} == {
        "pull request waiting": ("backlog", None),
        "open issue": ("backlog", None),
    }
    assert all(c["result"] != "fail" for c in rec["scored_checks"])


def test_finished_repo_is_flagged_with_a_reason() -> None:
    rec = _data(_render(_repo(locked=True, has_readme=False)))["repos"][0]
    assert rec["finished"] is True and "ruleset" in rec["locked_reason"]
    assert rec["fix_items"] == []


def test_every_health_sentence_has_a_rule() -> None:
    """Rewording a sentence in health.py must not silently demote it to the default."""
    worst = _repo(
        branches=0, stray_branches=["old"], pull_titles=["#1 p"], issue_titles=["#2 i"], jobs="failing",
        job_problems=["ci"], has_readme=False, has_claude_md=False, ai_tools=["Claude", "Codex"],
        has_agents_md=False, license="", description="", topics=[], has_gitignore=False,
        has_tests_dir=False, has_ci_config=False, has_pyproject=False, branch_protected=False,
        pushed="2020-01-01",
    )
    issues = check(worst, today=TODAY).issues
    assert len(issues) >= 15
    unmatched = [i for i in issues if render_portfolio._rule_for(i) is render_portfolio.UNKNOWN_RULE]
    assert unmatched == []


def test_switched_off_jobs_are_filed_as_a_job_problem() -> None:
    rec = _data(_render(_repo(jobs="off", job_problems=["nightly"])))["repos"][0]
    item = rec["fix_items"][0]
    assert (item["key"], item["check"], item["pri"]) == ("jobs", "jobs", "p0")


def test_script_closing_text_in_data_cannot_break_the_page() -> None:
    page = _render(_repo(issue_titles=["#1 </script><script>alert(1)</script>"]))
    assert page.count("</script>") == 2  # the data block and the page script only
    assert "alert(1)" in page


def test_empty_report_still_renders() -> None:
    assert _data(_render())["repos"] == []


# --- the page script must not carry rules or personal values of its own -----------------------


def test_script_hardcodes_no_account_or_weights() -> None:
    assert "ubeast" not in JS and "tidyedi" not in JS
    assert "WEIGHTS" not in re.sub(r"CHECK_WEIGHTS", "", JS)
    assert "classifyFix" not in JS and "kindToCheckKey" not in JS


def test_script_check_list_matches_python() -> None:
    """The script keeps its own column order; the keys must be exactly score.py's."""
    keys = re.findall(r"\{ key: '(\w+)', short: '\w+', label: '[^']+' \}", JS.split("const CHECK_MAP")[1].split("];")[0])
    assert sorted(keys) == sorted(score.CHECK_KEYS.values())
    labels = re.findall(r"label: '([^']+)' \}", JS.split("const CHECK_MAP")[1].split("];")[0])
    assert sorted(labels) == sorted(score.CHECK_KEYS)


def test_every_gap_key_has_a_label_in_the_script() -> None:
    labels_block = JS.split("const GAP_LABELS = {")[1].split("};")[0]
    labelled = set(re.findall(r"^\s+(\w+):", labels_block, re.MULTILINE))
    gap_keys = {rule.gap for rule in render_portfolio.ISSUE_RULES}
    assert gap_keys <= labelled, gap_keys - labelled


@pytest.mark.parametrize("name", ["dashboard.css", "dashboard.js", "template.html"])
def test_assets_exist(name: str) -> None:
    assert (Path(render_portfolio.ASSETS_DIR) / name).stat().st_size > 0


def test_page_assets_are_not_git_ignored() -> None:
    """``.gitignore`` hides ``*.html`` (generated reports). A shipped page skeleton must be exempt,
    or a fresh clone and the built package have no template and ``--portfolio`` crashes.
    """
    import shutil
    import subprocess

    root = Path(__file__).resolve().parents[1]
    if shutil.which("git") is None or not (root / ".git").exists():
        pytest.skip("not a git checkout")
    result = subprocess.run(
        ["git", "check-ignore", "-q", str(render_portfolio.ASSETS_DIR / "template.html")], cwd=root, check=False
    )
    assert result.returncode == 1, "template.html is ignored by .gitignore (exit 0 means ignored)"


def test_repo_picture_reaches_the_page() -> None:
    uri = "data:image/gif;base64,R0lGODlhAQABAAAAACw="
    rec = _data(_render(_repo(image=uri)))["repos"][0]
    assert rec["image"] == uri
    assert _data(_render(_repo()))["repos"][0]["image"] == ""


def test_demo_link_comes_from_the_site_address() -> None:
    rec = _data(_render(_repo(site_url="https://octocat.github.io/widget/")))["repos"][0]
    assert rec["facts"]["Website"] == "https://octocat.github.io/widget/"
    assert _data(_render(_repo()))["repos"][0]["facts"]["Website"] == "no"


def test_page_defaults_and_wording() -> None:
    """Choices the user asked for: Dashboard tab name, cards first, no do-nothing tick boxes."""
    page = _render(_repo())
    assert ">Dashboard</button>" in page and ">Overview</button>" not in page
    assert "let repoLayout = 'cards'" in JS
    assert 'class="seg-btn active" id="mode-cards"' in page
    # Tick boxes never fixed anything on GitHub, so they must not come back unless they do.
    assert "queue-check" not in JS and "checkedItems" not in JS


def test_no_browser_only_finished_mark() -> None:
    """"Mark as finished" only saved a flag in the browser and fixed nothing, so it must not return."""
    assert "userFinished" not in JS and "drawer-finish-btn" not in JS


def test_fix_items_carry_an_ai_prompt_for_github_repos() -> None:
    items = _data(_render(_repo(has_readme=False, license="")))["repos"][0]["fix_items"]
    assert items, "fixture should have problems to fix"
    readme = next(i for i in items if i["key"] == "readme")
    assert "README.md" in readme["fix"]["task"] and not readme["fix"]["url"]
    for item in items:
        if item["fix"] and item["fix"]["url"]:
            assert item["fix"]["url"].startswith("https://github.com/")
    # the page only ever opens GitHub links, and offers prompts + the bulk buttons
    assert r"github\.com" in JS and "bulkPrompt" in JS and "Copy AI prompt" in JS


def test_repos_tab_comes_first_and_is_the_landing_view() -> None:
    page = _render(_repo())
    assert page.index('data-view="repos"') < page.index('data-view="overview"')
    assert 'id="view-repos" class="view active"' in page
    assert "let activeView = 'repos'" in JS


def test_fix_planner_replaces_per_row_buttons() -> None:
    """Pick kinds of problem, untick repos, copy one prompt: no per-row prompt buttons."""
    page = _render(_repo())
    assert "Fix planner" in page and 'id="sel-bar"' not in page
    assert "planKinds" in JS and "data-pick" in JS and "bulkPrompt" in JS
    assert 'class="fix-btn"' not in JS and "data-prompt" not in JS
    # Each task is defined once; each repo is listed once with just its task names.
    assert "### Task definitions" in JS and "### Repositories" in JS


def test_repo_with_no_language_gets_a_label() -> None:
    rec = _data(_render(_repo(language="")))["repos"][0]
    assert rec["language"] == "Unknown language"


def test_social_preview_gap_is_filed_and_only_for_public_originals() -> None:
    rec = _data(_render(_repo(social_preview=False)))["repos"][0]
    assert "social" in rec["gaps"] and "social" not in rec["excluded"]
    private = _data(_render(_repo(social_preview=False, visibility="private")))["repos"][0]
    assert "social" in private["excluded"]


def test_fix_planner_can_be_limited_to_private_or_public_repos() -> None:
    assert "'Private'" in JS and "'Public'" in JS and "plan.vis" in JS and "visBadge" in JS


def test_perfect_unfinished_repos_can_be_found() -> None:
    page = _render(_repo())
    assert "isReadyToFinish" in JS and 'value="ready"' in page


def test_audience_numbers_reach_the_page() -> None:
    rec = _data(_render(_repo(stars=2, forks=1, clones=156, clones_unique=55, views=46, views_unique=5, downloads=6)))["repos"][0]
    assert rec["audience"] == {"stars": 2, "forks": 1, "clones": 156, "clones_unique": 55,
                               "views": 46, "views_unique": 5, "downloads": 6}
    unknown = _data(_render(_repo()))["repos"][0]["audience"]
    assert unknown["clones"] is None and unknown["downloads"] is None  # unknown stays null, never 0


def test_audience_tab_ranks_repos_by_each_measure() -> None:
    page = _render(_repo())
    assert 'data-view="audience"' in page and 'id="view-audience"' in page
    for key in ("stars", "forks", "clones_unique", "views_unique", "downloads"):
        assert f"key: '{key}'" in JS, key


def test_page_shows_unique_counts_not_totals() -> None:
    """The user asked for unique counts only: totals include repeat visits and automated tools."""
    assert "clones_unique" in JS and "views_unique" in JS
    assert "pair(" not in JS and "clones_desc" not in JS and "views_desc" not in JS


def test_language_rows_pass_rate_headers_and_audience_score_are_interactive() -> None:
    """Language bars open the Repos tab filtered by that language; table headers sort; Audience rows show the score."""
    assert "data-lang-jump" in JS and 'id="filter-lang"' in _render(_repo())
    assert "data-pass-sort" in JS and "passSort" in JS
    assert "aud-ring" in JS



def test_repos_ready_to_finish_get_a_finish_prompt() -> None:
    """A repo scoring 100 offers a prompt that asks the user's AI to mark it finished; the page writes nothing."""
    assert "function finishPrompt" in JS and "data-finish" in JS and "finish-all" in JS
    assert "Never run a gh command that changes a repo yourself" in JS


def test_pypi_badge_words_and_tones() -> None:
    def badge(**kw: object) -> dict[str, str]:
        return _data(_render(_repo(package_name="demo", package_version="0.2.0", **kw)))["repos"][0]["package"]

    assert badge(pypi_status="published", pypi_version="0.2.0")["tone"] == "ok"
    ahead = badge(pypi_status="published", pypi_version="0.1.0")
    assert ahead["tone"] == "warn" and "repo is ahead" in ahead["label"]
    assert badge(pypi_status="unlisted")["label"] == "Not on PyPI"
    assert badge(pypi_status="unverified")["tone"] == "warn"
    assert badge(pypi_status="unknown") == {} and badge() == {}  # nothing to say, so nothing drawn


def test_pypi_name_conflict_is_a_fix_item() -> None:
    rec = _data(_render(_repo(package_name="demo", package_version="1", pypi_status="unverified")))["repos"][0]
    item = next(i for i in rec["fix_items"] if i["key"] == "pypi_name")
    assert "another project" in item["kind"] and item["fix"]["task"]


def test_finished_repo_lists_core_checks_it_still_fails() -> None:
    rec = _data(_render(_repo(locked=True, has_readme=False)))["repos"][0]
    assert rec["finished"] and rec["finished_open"] == ["readme"]


def test_waived_check_is_not_a_problem_a_fix_or_a_score_loss() -> None:
    rec = _data(_render(_repo(has_ci_config=False, waived={"ci": "finished static site"})))["repos"][0]
    assert not any(i["key"] == "ci" for i in rec["fix_items"])
    assert "ci" in rec["excluded"] and rec["waived"] == {"ci": "finished static site"}
    assert next(c for c in rec["scored_checks"] if c["key"] == "ci")["result"] == "na"


def test_app_kind_hides_pypi_badge_and_conflict_and_is_labelled() -> None:
    rec = _data(_render(_repo(kind="app", package_name="demo", package_version="1", pypi_status="unverified")))["repos"][0]
    assert rec["package"] == {} and rec["type_label"] == "App"
    assert not any(i["key"] == "pypi_name" for i in rec["fix_items"])


def test_type_label_is_only_said_when_known() -> None:
    def label(**kw: object) -> str:
        return _data(_render(_repo(**kw)))["repos"][0]["type_label"]

    assert label() == "" and label(kind="package") == "Package"
    assert label(package_name="demo", pypi_status="published") == "PyPI package"


def test_finished_repo_says_whether_it_is_locked_or_finished() -> None:
    assert _data(_render(_repo(locked=True)))["repos"][0]["state_label"] == "Locked"
    assert _data(_render(_repo(handoff_done=True)))["repos"][0]["state_label"] == "Finished"


def test_dropping_waived_issues_updates_the_list_the_terminal_uses() -> None:
    plain = check(_repo(has_ci_config=False), today=TODAY)
    waived = check(_repo(has_ci_config=False, waived={"ci": "done"}), today=TODAY)
    assert any("no CI" in i for i in plain.issues)
    assert not any("no CI" in i for i in render_portfolio.drop_waived([waived])[0].issues)


def test_ready_to_lock_reaches_the_page_and_demo_has_one() -> None:
    rec = _data(_render(_repo(has_changelog=True, has_handoff=True, readme_reviewed="2026-12-10")))["repos"][0]
    assert rec["ready_to_lock"] is True and all(i["result"] != "fail" for i in rec["done"])
    assert _data(_render(_repo()))["repos"][0]["ready_to_lock"] is False  # no changelog/handoff/review yet


def test_release_reaches_the_page_for_apps_too() -> None:
    rec = _data(_render(_repo(kind="app", latest_release="v1.2")))["repos"][0]
    assert rec["release"] == "v1.2" and rec["package"] == {}
