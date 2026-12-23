from __future__ import annotations

from pathlib import Path

import pytest

from repo_healthcheck import github_api
from repo_healthcheck.cache import RepoCache


def test_parse_link_header() -> None:
    value = '<https://x/p?page=2>; rel="next", <https://x/p?page=9>; rel="last"'
    assert github_api._parse_link_header(value) == {
        "next": "https://x/p?page=2",
        "last": "https://x/p?page=9",
    }


def test_parse_link_header_empty() -> None:
    assert github_api._parse_link_header(None) == {}


def test_last_page_from_link() -> None:
    value = '<https://x?page=1&per_page=1>; rel="last"'
    assert github_api._last_page_from_link(value) == 1
    assert github_api._last_page_from_link(None) is None


def test_date_truncates_iso_timestamp() -> None:
    assert github_api._date("2024-06-07T08:09:10Z") == "2024-06-07"
    assert github_api._date("") == ""
    assert github_api._date(None) == ""


@pytest.fixture(autouse=True)
def _no_activity_requests(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    if "issue_titles" not in request.node.name:
        monkeypatch.setattr(github_api, "_issue_titles", lambda *a: [])
    if "activity" not in request.node.name:
        monkeypatch.setattr(github_api, "_activity", lambda *a: github_api.Activity())


def test_resolve_token_prefers_env_var(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "env-token")
    assert github_api.resolve_token() == "env-token"


def test_resolve_token_falls_back_to_gh_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: "/usr/bin/gh")

    class _Result:
        stdout = "gh-cli-token\n"

    monkeypatch.setattr("subprocess.run", lambda *a, **k: _Result())
    assert github_api.resolve_token() == "gh-cli-token"


def test_resolve_token_none_when_no_token_and_no_gh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.setattr("shutil.which", lambda _: None)
    assert github_api.resolve_token() is None


def test_root_listing_splits_files_and_dirs(monkeypatch: pytest.MonkeyPatch) -> None:
    entries = [
        {"name": "README.md", "type": "file"},
        {"name": "CLAUDE.md", "type": "file"},
        {"name": ".gitignore", "type": "file"},
        {"name": "pyproject.toml", "type": "file"},
        {"name": "src", "type": "dir"},
        {"name": "tests", "type": "dir"},
        {"name": ".github", "type": "dir"},
    ]
    monkeypatch.setattr(github_api, "_get_json", lambda url, headers: (entries, {}))
    files, dirs = github_api._root_listing("octocat/widget", headers={})
    assert files == {"readme.md", "claude.md", ".gitignore", "pyproject.toml"}
    assert dirs == {"src", "tests", ".github"}


def test_root_listing_empty_on_api_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(url: str, headers: dict[str, str]) -> None:
        raise github_api.ApiError("404")

    monkeypatch.setattr(github_api, "_get_json", _raise)
    files, dirs = github_api._root_listing("octocat/widget", headers={})
    assert files == set()
    assert dirs == set()


def test_branch_protection_false_on_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_api, "_request", lambda url, headers: (404, {}, b""))
    assert github_api._branch_protection("octocat/widget", "main", headers={}) is False


def test_branch_protection_unknown_on_403(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_api, "_request", lambda url, headers: (403, {}, b""))
    assert github_api._branch_protection("octocat/widget", "main", headers={}) is None


def test_branch_protection_true_when_force_push_and_deletion_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    body = b'{"allow_force_pushes": {"enabled": false}, "allow_deletions": {"enabled": false}}'
    monkeypatch.setattr(github_api, "_request", lambda url, headers: (200, {}, body))
    assert github_api._branch_protection("octocat/widget", "main", headers={}) is True


def test_branch_protection_false_when_force_push_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    body = b'{"allow_force_pushes": {"enabled": true}, "allow_deletions": {"enabled": false}}'
    monkeypatch.setattr(github_api, "_request", lambda url, headers: (200, {}, body))
    assert github_api._branch_protection("octocat/widget", "main", headers={}) is False


def test_branch_protection_none_without_branch_name() -> None:
    assert github_api._branch_protection("octocat/widget", "", headers={}) is None


def test_to_repo_info_maps_fields(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        github_api,
        "_root_listing",
        lambda full_name, headers: ({"readme.md", "claude.md", "pyproject.toml"}, {"src"}),
    )
    monkeypatch.setattr(github_api, "_contributor_count", lambda full_name, headers: 3)
    monkeypatch.setattr(github_api, "_image", lambda *a: "")
    monkeypatch.setattr(github_api, "_ai_tools", lambda *a: [])
    monkeypatch.setattr(github_api, "_activity", lambda *a: github_api.Activity(branches=2))
    monkeypatch.setattr(github_api, "_branch_protection", lambda full_name, branch, headers: True)
    monkeypatch.setattr(github_api, "_branch_rules", lambda full_name, branch, headers: set())
    monkeypatch.setattr(github_api, "_latest_release", lambda full_name, headers: "")
    monkeypatch.setattr(github_api, "_pyproject", lambda full_name, headers: ("", "", ""))

    raw = {
        "name": "widget",
        "full_name": "octocat/widget",
        "owner": {"login": "octocat"},
        "description": "a widget",
        "private": False,
        "fork": False,
        "archived": False,
        "language": "Python",
        "stargazers_count": 12,
        "forks_count": 3,
        "open_issues_count": 1,
        "topics": ["cli"],
        "license": {"spdx_id": "MIT"},
        "default_branch": "main",
        "created_at": "2020-01-02T03:04:05Z",
        "updated_at": "2024-06-07T08:09:10Z",
        "pushed_at": "2024-06-06T00:00:00Z",
        "html_url": "https://github.com/octocat/widget",
    }
    rec = github_api._to_repo_info(raw, headers={})
    assert rec.owner == "octocat"
    assert rec.full_name == "octocat/widget"
    assert rec.license == "MIT"
    assert rec.language == "Python"
    assert rec.has_readme is True
    assert rec.has_claude_md is True
    assert rec.has_src_layout is True
    assert rec.has_tests_dir is False
    assert rec.has_pyproject is True
    assert rec.branch_protected is True
    assert rec.contributors == 3
    assert rec.stars == 12
    assert rec.created == "2020-01-02"


def test_gnu_variant_from_text_identifies_gpl_family() -> None:
    assert github_api._gnu_variant_from_text("                    GNU GENERAL PUBLIC LICENSE\n") == "GPL"
    assert github_api._gnu_variant_from_text("GNU LESSER GENERAL PUBLIC LICENSE") == "LGPL"
    assert github_api._gnu_variant_from_text("GNU AFFERO GENERAL PUBLIC LICENSE") == "AGPL"
    assert github_api._gnu_variant_from_text("MIT License") == ""


def test_gnu_variant_from_text_ignores_agpl_mention_in_gplv3_body() -> None:
    # GPLv3's own section 13 references "the GNU Affero General Public
    # License" as a compatibility clause -- a whole-document search would
    # wrongly call this AGPL. Real repro: sample-owner/sample-utils.
    text = "GNU GENERAL PUBLIC LICENSE\nVersion 3" + ("x" * 500) + "13. Use with the GNU Affero General Public License."
    assert github_api._gnu_variant_from_text(text) == "GPL"


def test_detect_license_returns_spdx_id_without_extra_call(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*a: object, **k: object) -> str:
        raise AssertionError("should not fetch license content when spdx_id is present")

    monkeypatch.setattr(github_api, "_fetch_license_text", _boom)
    raw = {"license": {"spdx_id": "MIT"}}
    assert github_api._detect_license(raw, "octocat/widget", headers={}) == "MIT"


def test_detect_license_falls_back_to_gnu_text_on_noassertion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        github_api, "_fetch_license_text", lambda full_name, headers: "GNU GENERAL PUBLIC LICENSE\nVersion 3"
    )
    raw = {"license": {"spdx_id": "NOASSERTION", "name": "Other"}}
    assert github_api._detect_license(raw, "octocat/widget", headers={}) == "GPL"


def test_detect_license_keeps_noassertion_when_text_is_not_gnu(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_api, "_fetch_license_text", lambda full_name, headers: "Some custom license")
    raw = {"license": {"spdx_id": "NOASSERTION", "name": "Other"}}
    assert github_api._detect_license(raw, "octocat/widget", headers={}) == "NOASSERTION"


def test_detect_license_keeps_noassertion_when_no_license_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_api, "_fetch_license_text", lambda full_name, headers: "")
    raw = {"license": {"spdx_id": "NOASSERTION"}}
    assert github_api._detect_license(raw, "octocat/widget", headers={}) == "NOASSERTION"


def test_fetch_repos_requires_token_or_owner() -> None:
    with pytest.raises(github_api.ApiError):
        github_api.fetch_repos(token=None, owner=None)


def test_activity_tells_work_in_progress_from_leftovers(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = {
        "branches": [{"name": n} for n in ("main", "in-review", "old", "gh-pages")],
        "pulls": [{"number": 7, "title": "Add x", "head": {"ref": "in-review", "repo": {"full_name": "a/b"}}}],
    }
    monkeypatch.setattr(
        github_api, "_paginate", lambda url, headers: pages["pulls" if "/pulls" in url else "branches"]
    )
    assert github_api._branches_and_prs("a/b", "main", {}) == (4, ["old"], ["#7 Add x"])


@pytest.mark.parametrize(
    ("state", "conclusion", "expected"),
    [
        ("active", "success", ("passing", [])),
        ("active", "failure", ("failing", ["nightly"])),
        ("disabled_inactivity", "success", ("off", ["nightly"])),
        ("disabled_manually", "failure", ("passing", [])),
    ],
)
def test_activity_reads_job_state(
    monkeypatch: pytest.MonkeyPatch, state: str, conclusion: str, expected: tuple[str, list[str]]
) -> None:
    def fake(url: str, headers: dict[str, str]) -> tuple[object, dict[str, str]]:
        if "/runs" in url:
            return {"workflow_runs": [{"workflow_id": 1, "conclusion": conclusion}]}, {}
        return {"workflows": [{"id": 1, "name": "nightly", "state": state}]}, {}

    monkeypatch.setattr(github_api, "_get_json", fake)
    assert github_api._jobs("a/b", "main", {}) == expected


def test_issue_titles_leave_out_pull_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    found = [{"number": 2, "title": "Bug"}, {"number": 3, "title": "PR", "pull_request": {}}]
    monkeypatch.setattr(github_api, "_paginate", lambda url, headers: found)
    assert github_api._issue_titles("a/b", {}) == ["#2 Bug"]


def test_uploaded_preview_failure_leaves_no_picture(monkeypatch: pytest.MonkeyPatch) -> None:
    def offline(*args: object, **kwargs: object) -> None:
        raise OSError("offline")

    monkeypatch.setattr("urllib.request.urlopen", offline)
    assert github_api._uploaded_preview("a/b", {}) == ""


# --- push-derived data and the cache ---------------------------------------------------


def _raw(pushed: str = "2024-06-06T00:00:00Z") -> dict[str, object]:
    return {
        "name": "widget",
        "full_name": "octocat/widget",
        "owner": {"login": "octocat"},
        "license": {"spdx_id": "MIT"},
        "default_branch": "main",
        "pushed_at": pushed,
    }


def _count_fetches(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace every push-derived request with a stub that records it was made."""
    calls: list[str] = []

    def listing(full_name: str, headers: dict[str, str]) -> tuple[set[str], set[str]]:
        calls.append("listing")
        return {"readme.md", "handoff.md"}, {"tests"}

    monkeypatch.setattr(github_api, "_root_listing", listing)
    monkeypatch.setattr(github_api, "_contributor_count", lambda *a: calls.append("contrib") or 2)
    monkeypatch.setattr(github_api, "_image", lambda *a: calls.append("image") or "data:x")
    monkeypatch.setattr(github_api, "_ai_tools", lambda *a: calls.append("ai") or ["Claude"])
    monkeypatch.setattr(github_api, "_handoff_done", lambda *a: calls.append("handoff") or True)
    return calls


def test_push_data_round_trips_through_dict() -> None:
    data = github_api.PushData(
        files=frozenset({"readme.md"}), dirs=frozenset({"src"}), license="MIT", handoff_done=True,
        contributors=None, image="data:x", ai_tools=("Claude",),
    )
    assert github_api.PushData.from_dict(data.to_dict()) == data


def test_push_data_from_dict_rejects_malformed_entry() -> None:
    with pytest.raises(KeyError):
        github_api.PushData.from_dict({"files": []})


def test_second_run_skips_push_derived_requests(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _count_fetches(monkeypatch)
    repo_cache = RepoCache(tmp_path)

    first = github_api._push_data(_raw(), "octocat/widget", {}, repo_cache)
    assert sorted(calls) == ["ai", "contrib", "handoff", "image", "listing"]
    calls.clear()
    second = github_api._push_data(_raw(), "octocat/widget", {}, repo_cache)

    assert calls == []  # nothing asked of GitHub
    assert second == first
    assert repo_cache.hits == 1


def test_new_push_invalidates_the_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _count_fetches(monkeypatch)
    repo_cache = RepoCache(tmp_path)
    github_api._push_data(_raw("2024-06-06T00:00:00Z"), "octocat/widget", {}, repo_cache)
    calls.clear()

    github_api._push_data(_raw("2024-07-01T00:00:00Z"), "octocat/widget", {}, repo_cache)
    assert "listing" in calls


def test_corrupt_cached_entry_is_refetched(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    calls = _count_fetches(monkeypatch)
    repo_cache = RepoCache(tmp_path)
    repo_cache.put("github", "octocat/widget", "2024-06-06T00:00:00Z", {"files": "wrong shape"})

    github_api._push_data(_raw(), "octocat/widget", {}, repo_cache)
    assert "listing" in calls


def test_no_cache_always_fetches(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _count_fetches(monkeypatch)
    github_api._push_data(_raw(), "octocat/widget", {}, None)
    github_api._push_data(_raw(), "octocat/widget", {}, None)
    assert calls.count("listing") == 2


def test_uploaded_preview_only_tried_with_a_token(monkeypatch: pytest.MonkeyPatch) -> None:
    _count_fetches(monkeypatch)
    monkeypatch.setattr(github_api, "_image", lambda *a: "")
    monkeypatch.setattr(github_api, "_uploaded_preview", lambda *a: "data:preview")
    monkeypatch.setattr(github_api, "_has_custom_preview", lambda full_name, headers: True)
    assert github_api._fetch_push_data(_raw(), "octocat/widget", {}).image == ""
    assert github_api._fetch_push_data(_raw(), "octocat/widget", {"Authorization": "Bearer t"}).image == "data:preview"


def test_social_preview_is_unknown_without_a_token() -> None:
    assert github_api._has_custom_preview("octocat/widget", {}) is None


def test_no_second_request_when_nothing_is_uploaded(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub says no custom preview -> don't also try to download one."""
    _count_fetches(monkeypatch)
    monkeypatch.setattr(github_api, "_image", lambda *a: "")
    monkeypatch.setattr(github_api, "_has_custom_preview", lambda full_name, headers: False)
    monkeypatch.setattr(github_api, "_uploaded_preview", lambda *a: pytest.fail("should not be called"))
    data = github_api._fetch_push_data(_raw(), "octocat/widget", {"Authorization": "Bearer t"})
    assert data.social_preview is False and data.image == ""


def test_push_data_keeps_social_preview_through_the_cache_format() -> None:
    for value in (True, False, None):
        data = github_api.PushData(social_preview=value)
        assert github_api.PushData.from_dict(data.to_dict()).social_preview is value


def test_traffic_reads_total_and_unique(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github_api, "_get_json", lambda url, headers, **k: ({"count": 156, "uniques": 55}, {}))
    assert github_api._traffic("a/b", "clones", {}) == (156, 55)


def test_traffic_is_none_when_github_refuses(monkeypatch: pytest.MonkeyPatch) -> None:
    """No push access -> 403: that means 'can't tell', never zero."""

    def refuse(url: str, headers: dict[str, str], **k: object) -> object:
        raise github_api.ApiError("403")

    monkeypatch.setattr(github_api, "_get_json", refuse)
    assert github_api._traffic("a/b", "views", {}) is None
    assert github_api._release_downloads("a/b", {}) is None


def test_release_downloads_add_up_every_attached_file(monkeypatch: pytest.MonkeyPatch) -> None:
    releases = [{"assets": [{"download_count": 4}, {"download_count": 2}]}, {"assets": []}]
    monkeypatch.setattr(github_api, "_get_json", lambda url, headers, **k: (releases, {}))
    assert github_api._release_downloads("a/b", {}) == 6
    monkeypatch.setattr(github_api, "_get_json", lambda url, headers, **k: ([], {}))
    assert github_api._release_downloads("a/b", {}) == 0



def test_homepage_setting_counts_as_a_live_demo_only_if_it_is_a_web_address() -> None:
    assert github_api._homepage({"homepage": " https://demo.example.com "}) == "https://demo.example.com"
    assert github_api._homepage({"homepage": "javascript:alert(1)"}) == ""
    assert github_api._homepage({"homepage": None}) == ""


def test_public_only_never_looks_up_or_names_private_repos(monkeypatch: pytest.MonkeyPatch) -> None:
    raws = [
        {"full_name": "me/open", "visibility": "public"},
        {"full_name": "me/secret", "visibility": "private"},
        {"full_name": "me/old-style-secret", "private": True},
    ]
    seen: list[str] = []
    monkeypatch.setattr(github_api, "_paginate", lambda url, headers: raws)
    def fake_info(raw: dict[str, object], headers: object, cache: object) -> str:
        seen.append(str(raw["full_name"]))
        return str(raw["full_name"])

    monkeypatch.setattr(github_api, "_to_repo_info", fake_info)
    said: list[str] = []
    out = github_api.fetch_repos(token="t", public_only=True, progress=said.append)
    assert seen == ["me/open"] and out == ["me/open"]
    assert not any("secret" in line for line in said)
    # A private repo the person names on purpose is kept ; the others stay out.
    seen.clear()
    github_api.fetch_repos(token="t", public_only=True, also_show=frozenset({"me/secret"}))
    assert seen == ["me/open", "me/secret"]
