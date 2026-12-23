from __future__ import annotations

from repo_healthcheck.ai_tools import detect


def test_reads_co_author_trailers_and_authors() -> None:
    commits = [
        {"commit": {"message": "x\n\nCo-Authored-By: Claude <noreply@anthropic.com>"}},
        {"commit": {"message": "y"}, "author": {"login": "google-labs-jules[bot]"}},
    ]
    assert detect(commits) == ["Claude", "Jules"]


def test_talking_about_a_tool_is_not_using_it() -> None:
    assert detect([{"commit": {"message": "Add notes comparing Gemini and Claude"}}]) == []
