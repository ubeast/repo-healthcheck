"""Tests for the on-disk cache (``cache.py``): hits, misses and every way it can go stale."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from repo_healthcheck.cache import DEFAULT_MAX_AGE_SECONDS, RepoCache, default_cache_dir

PUSHED = "2024-06-06T00:00:00Z"
DATA = {"files": ["readme.md"]}


class _Clock:
    """A clock the test can move forward."""

    def __init__(self) -> None:
        self.now = 1_000_000.0

    def __call__(self) -> float:
        return self.now


def test_stored_entry_is_returned_for_same_push(tmp_path: Path) -> None:
    cache = RepoCache(tmp_path)
    cache.put("github", "o/r", PUSHED, DATA)
    assert cache.get("github", "o/r", PUSHED) == DATA
    assert (cache.hits, cache.misses) == (1, 0)


def test_miss_when_nothing_stored(tmp_path: Path) -> None:
    cache = RepoCache(tmp_path)
    assert cache.get("github", "o/r", PUSHED) is None
    assert cache.misses == 1


def test_new_push_is_a_miss(tmp_path: Path) -> None:
    cache = RepoCache(tmp_path)
    cache.put("github", "o/r", PUSHED, DATA)
    assert cache.get("github", "o/r", "2024-07-01T00:00:00Z") is None


def test_entry_expires_after_max_age(tmp_path: Path) -> None:
    clock = _Clock()
    cache = RepoCache(tmp_path, clock=clock)
    cache.put("github", "o/r", PUSHED, DATA)
    clock.now += DEFAULT_MAX_AGE_SECONDS - 1
    assert cache.get("github", "o/r", PUSHED) == DATA
    clock.now += 2
    assert cache.get("github", "o/r", PUSHED) is None


def test_disabled_cache_neither_reads_nor_writes(tmp_path: Path) -> None:
    cache = RepoCache(tmp_path, enabled=False)
    cache.put("github", "o/r", PUSHED, DATA)
    assert list(tmp_path.iterdir()) == []
    assert cache.get("github", "o/r", PUSHED) is None


def test_refresh_ignores_old_entries_but_still_saves(tmp_path: Path) -> None:
    RepoCache(tmp_path).put("github", "o/r", PUSHED, DATA)
    refreshing = RepoCache(tmp_path, refresh=True)
    assert refreshing.get("github", "o/r", PUSHED) is None
    refreshing.put("github", "o/r", PUSHED, {"files": ["new"]})
    assert RepoCache(tmp_path).get("github", "o/r", PUSHED) == {"files": ["new"]}


@pytest.mark.parametrize("text", ["not json", "[]", '{"version": 1}', "", '{"version": 99, "pushed": "x"}'])
def test_unreadable_entry_is_just_a_miss(tmp_path: Path, text: str) -> None:
    cache = RepoCache(tmp_path)
    cache.put("github", "o/r", PUSHED, DATA)
    (next(tmp_path.glob("*.json"))).write_text(text, encoding="utf-8")
    assert cache.get("github", "o/r", PUSHED) is None


def test_old_schema_version_is_ignored(tmp_path: Path) -> None:
    cache = RepoCache(tmp_path)
    cache.put("github", "o/r", PUSHED, DATA)
    path = next(tmp_path.glob("*.json"))
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["version"] = 0
    path.write_text(json.dumps(entry), encoding="utf-8")
    assert cache.get("github", "o/r", PUSHED) is None


def test_unwritable_directory_does_not_raise(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("in the way", encoding="utf-8")
    RepoCache(blocker / "sub").put("github", "o/r", PUSHED, DATA)  # must not raise


def test_files_are_private_and_names_are_safe(tmp_path: Path) -> None:
    cache = RepoCache(tmp_path)
    cache.put("github", "owner/we ird:name", PUSHED, DATA)
    [path] = list(tmp_path.iterdir())
    assert "/" not in path.name and " " not in path.name and ":" not in path.name
    assert path.stat().st_mode & 0o077 == 0  # owner-only


def test_no_temp_files_left_behind(tmp_path: Path) -> None:
    RepoCache(tmp_path).put("github", "o/r", PUSHED, DATA)
    assert [p.suffix for p in tmp_path.iterdir()] == [".json"]


def test_default_dir_honours_xdg(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert default_cache_dir() == tmp_path / "repo-healthcheck"
