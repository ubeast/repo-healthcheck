"""The public demo must be built from invented repos only: never the network, never a real name."""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from repo_healthcheck import cli, demo_data, health, render_portfolio

TODAY = date(2026, 12, 21)


def _sample_page() -> str:
    results = health.check_all(demo_data.sample_repos(TODAY), today=TODAY)
    return render_portfolio.render(render_portfolio.drop_waived(results), today=TODAY, banner='x')


def _data(page: str) -> dict[str, object]:
    match = re.search(r'<script id="repo-data" type="application/json">(.*?)</script>', page, re.DOTALL)
    assert match
    return json.loads(match.group(1).replace("<\\/", "</"))  # type: ignore[no-any-return]


def test_every_demo_repo_belongs_to_the_invented_owner() -> None:
    repos = demo_data.sample_repos(TODAY)
    assert {r.owner for r in repos} == {demo_data.SAMPLE_OWNER}
    assert all(r.full_name.startswith(demo_data.SAMPLE_OWNER + "/") for r in repos)
    data = _data(_sample_page())
    assert data["banner"]
    assert {r["owner"] for r in data["repos"]} == {demo_data.SAMPLE_OWNER}  # type: ignore[attr-defined]


def test_demo_shows_private_repos_and_a_spread_of_states() -> None:
    repos = demo_data.sample_repos(TODAY)
    assert sum(r.visibility == "private" for r in repos) >= 2  # the point: private repos are handled
    assert any(r.locked for r in repos) and any(r.kind == "app" for r in repos)
    assert any(r.pypi_status == "published" for r in repos) and any(r.pypi_status == "unverified" for r in repos)


def test_demo_command_never_touches_the_network(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise AssertionError("the demo must not use the network")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    monkeypatch.setenv("GITHUB_TOKEN", "")
    out = tmp_path / "demo.html"
    result = CliRunner().invoke(cli.app, ["--demo", str(out)])
    assert result.exit_code == 0, result.output
    page = out.read_text(encoding="utf-8")
    assert "sample-banner" in page and demo_data.SAMPLE_OWNER in page


def test_invented_private_repos_are_listed_under_the_given_owner() -> None:
    repos = demo_data.invented_private_repos(TODAY, "me")
    assert repos and all(r.visibility == "private" and r.full_name == f"me/{r.name}" for r in repos)
    assert not any("sample" in f"{r.owner} {r.description} {r.topics}".lower() for r in repos)


def test_prefix_names_leaves_no_real_name_or_link() -> None:
    real = demo_data.invented_private_repos(TODAY, "me")[:2]
    text = f"Works with {real[1].name}, see https://github.com/me/{real[1].name}"
    real[0] = replace(real[0], description=text, site_url="https://me.github.io/site/")
    first, second = demo_data.prefix_names(real, "x-")
    assert second.name == f"x-{real[1].name}" and second.full_name == f"me/{second.name}"
    assert first.description == f"Works with {second.name}, see https://github.com/me/{second.name}"
    assert first.site_url == first.url and "example.invalid" in first.url
