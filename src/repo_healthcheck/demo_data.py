"""Invented repos for the public demo page. No network, no real names.

The demo must show the tool handling private repos without ever touching real ones, so every
repo here is made up under one invented owner. Some are marked ``private`` on purpose, so the page
can show how private repos are treated (no license/topics judged, no PyPI lookup). Dates are
relative to ``today`` so the demo never looks stale on its own.

This also shows how to use the tool as a library: build ``RepoInfo`` records from any source
(here, a list written by hand; in a personal app, local folders or anything else), then pass them
to ``health.check_all`` and ``render_portfolio.render``.
"""

from __future__ import annotations

import re
from dataclasses import fields, replace
from datetime import date, timedelta

from repo_healthcheck.github_api import RepoInfo

__all__ = ["SAMPLE_OWNER", "sample_repos", "invented_private_repos", "prefix_names"]

# Not a real account. A test checks that nothing else appears as an owner in the demo.
SAMPLE_OWNER = "sample-org"


def _repo(name: str, today: date, days_ago: int, **overrides: object) -> RepoInfo:
    """A healthy public Python repo, changed by ``overrides``."""
    pushed = (today - timedelta(days=days_ago)).isoformat()
    fields: dict[str, object] = dict(
        owner=SAMPLE_OWNER, name=name, full_name=f"{SAMPLE_OWNER}/{name}", description=f"Sample repo: {name}",
        visibility="public", is_fork=False, archived=False, license="MIT", has_readme=True, has_claude_md=True,
        has_src_layout=True, has_tests_dir=True, has_gitignore=True, has_ci_config=True, has_pyproject=True,
        branch_protected=True, contributors=1, topics=["sample"], language="Python", pushed=pushed,
        url=f"https://example.invalid/{SAMPLE_OWNER}/{name}", jobs="passing", branches=1, ai_tools=["Claude"],
        stars=0, forks=0, has_changelog=True, has_handoff=True,
    )
    fields.update(overrides)
    return RepoInfo(**fields)  # type: ignore[arg-type]


def sample_repos(today: date) -> list[RepoInfo]:
    """A spread of healthy, neglected, private, published, app and finished repos."""
    r = _repo
    return [
        r("orbit-notes", today, 3, description="Command-line notes with search.", stars=42, forks=5,
          clones=310, clones_unique=64, views=120, views_unique=31, package_name="orbit-notes",
          package_version="1.4.0", pypi_status="published", pypi_version="1.4.0", latest_release="v1.4.0",
          readme_reviewed=today.isoformat()),  # the one repo that meets the whole definition of done
        r("tidal-charts", today, 9, description="Plot tide tables from public data.", stars=8,
          package_name="tidal-charts", package_version="0.3.0", pypi_status="published", pypi_version="0.2.0",
          latest_release="v0.2.0"),
        r("pixel-garden", today, 20, description="A browser game about growing pixels.", kind="app",
          site_url="https://example.invalid/pixel-garden/", has_site=True, stars=17, downloads=230,
          package_name="pixel-garden", package_version="2.0.0", pypi_status="unlisted", language="JavaScript",
          has_pyproject=False),
        r("quiet-ledger", today, 14, description="Personal budget tracker.", visibility="private",
          license="", topics=[], has_ci_config=False, branch_protected=None, branches=3,
          stray_branches=["spike-import", "old-ui"]),
        r("night-shift", today, 6, description="Scheduled data jobs.", visibility="private", license="",
          topics=[], jobs="failing", job_problems=["nightly-sync"]),
        r("lumen-docs", today, 40, description="Documentation site generator.", has_tests_dir=False,
          has_ci_config=False, has_gitignore=False, topics=[], stars=3, site_url="https://example.invalid/lumen/",
          has_site=True),
        r("old-experiment", today, 400, description="", license="", topics=[], has_readme=False,
          has_claude_md=False, has_tests_dir=False, has_ci_config=False, has_gitignore=False,
          branch_protected=False, ai_tools=[]),
        r("signal-kit", today, 55, description="Small signal-processing helpers.",
          package_name="signal-kit", package_version="0.1.0", pypi_status="unverified", pypi_version="9.0",
          latest_release=""),
        r("fork-of-a-tool", today, 120, description="A fork kept for reference.", is_fork=True,
          has_ci_config=False, topics=[], ai_tools=[], has_claude_md=False),
        r("finished-toy", today, 200, description="A finished toy project, locked on purpose.", locked=True,
          has_ci_config=False, stars=6),
        r("broken-pyproject", today, 11, description="Python tool with an unusable pyproject.",
          pyproject_problem="has no [project] table", has_tests_dir=False),
        r("secret-sauce", today, 2, description="Internal service.", visibility="private", license="", topics=[],
          has_claude_md=False, ai_tools=[], has_gitignore=False),
    ]


def invented_private_repos(today: date, owner: str) -> list[RepoInfo]:
    """The invented private repos, listed under ``owner`` so they sit among that account's real ones.

    Nothing on the page says they are invented (the user's choice), only that they are private.
    """
    return [
        replace(r, owner=owner, full_name=f"{owner}/{r.name}", url=f"https://example.invalid/{owner}/{r.name}")
        for r in sample_repos(today)
        if r.visibility == "private"
    ]


def prefix_names(repos: list[RepoInfo], prefix: str) -> list[RepoInfo]:
    """Rename every repo to ``prefix + name`` and point its links away from the real one.

    For a published page: a prompt copied from it must not name a repo that exists. ``owner/name`` is
    rewritten wherever it appears in text; a bare name only if it has a hyphen, because a name like
    "tools" is also an ordinary word.
    """
    swaps: dict[str, str] = {}
    for r in repos:
        swaps[r.full_name] = f"{r.owner}/{prefix}{r.name}"
        if "-" in r.name:
            swaps[r.name] = prefix + r.name
    # One pass, longest first, so a name inside a longer name is never rewritten twice.
    pattern = re.compile(
        r"(?<![\w-])(" + "|".join(re.escape(k) for k in sorted(swaps, key=len, reverse=True)) + r")(?![\w-])"
    )

    def clean(value: object) -> object:
        if isinstance(value, str) and not value.startswith("data:"):
            return pattern.sub(lambda m: swaps[m.group(1)], value)
        if isinstance(value, list):
            return [clean(v) for v in value]
        return value

    renamed = []
    for r in repos:
        changes = {f.name: clean(getattr(r, f.name)) for f in fields(r) if f.name not in ("owner", "name", "full_name")}
        name = prefix + r.name
        link = f"https://example.invalid/{r.owner}/{name}"
        changes.update(name=name, full_name=f"{r.owner}/{name}", url=link)
        for key in ("site_url", "pypi_url"):
            if getattr(r, key):
                changes[key] = link
        if r.package_name:
            changes["package_name"] = prefix + r.package_name
        renamed.append(replace(r, **changes))  # type: ignore[arg-type]
    return renamed
