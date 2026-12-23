"""Tests for package_info: reading pyproject.toml and checking PyPI (never the real PyPI)."""

from __future__ import annotations

import json

from repo_healthcheck.package_info import is_newer, lookup_pypi, parse_pyproject


def test_usable_pyproject() -> None:
    parsed = parse_pyproject('[project]\nname = "demo"\nversion = "0.2.0"\n')
    assert (parsed.name, parsed.version, parsed.problem) == ("demo", "0.2.0", "")


def test_dynamic_version_is_accepted() -> None:
    assert parse_pyproject('[project]\nname = "demo"\ndynamic = ["version"]\n').problem == ""


def test_problems_are_named_in_plain_words() -> None:
    assert "not valid TOML" in parse_pyproject("[project\nname =").problem
    assert "no [project] table" in parse_pyproject("[tool.ruff]\nline-length = 100\n").problem
    assert "Poetry" in parse_pyproject('[tool.poetry]\nname = "x"\n').problem
    assert "no version" in parse_pyproject('[project]\nname = "demo"\n').problem
    assert "no name" in parse_pyproject('[project]\nversion = "1"\n').problem


def _pypi(info: dict[str, object], status: int = 200):  # type: ignore[no-untyped-def]
    return lambda url: (status, json.dumps({"info": info}).encode())


def test_published_when_pypi_links_back_to_the_repo() -> None:
    fetch = _pypi({"version": "0.1.0", "project_urls": {"Source": "https://github.com/Me/demo"}})
    got = lookup_pypi("demo", "me/demo", fetch)
    assert (got.status, got.version) == ("published", "0.1.0")


def test_same_name_but_not_linked_to_this_repo_is_unverified() -> None:
    fetch = _pypi({"version": "9.9", "project_urls": {"Source": "https://github.com/someone/else"}})
    assert lookup_pypi("demo", "me/demo", fetch).status == "unverified"


def test_unlisted_unknown_and_garbage() -> None:
    assert lookup_pypi("demo", "me/demo", lambda url: (404, b"")).status == "unlisted"
    assert lookup_pypi("demo", "me/demo", lambda url: (0, b"")).status == "unknown"
    assert lookup_pypi("demo", "me/demo", lambda url: (200, b"not json")).status == "unknown"


def test_version_comparison() -> None:
    assert is_newer("0.2.0", "0.1.9") and not is_newer("0.1.0", "0.1.0") and not is_newer("", "0.1.0")
    assert is_newer("1.10.0", "1.9.0")  # numbers, not text
