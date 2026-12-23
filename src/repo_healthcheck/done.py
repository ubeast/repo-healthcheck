"""The "ready to lock" checklist: the person's own definition of a finished project.

A repo is ready to lock when every item they require passes (or does not apply to it). Items the
tool can check by itself turn green on their own; the README one is the person's call, so they
record "I checked the README on this date" in their settings file, and it only counts while no
push has happened since. The list of required items is configurable (``[done] require`` in the
settings file); ``DEFAULT_ITEMS`` is the starting list.

``result`` is ``True`` (pass), ``False`` (fail) or ``None`` (does not apply to this repo: a private
repo has no social preview to judge, an app is not on PyPI). ``None`` never blocks a repo.
"""

from __future__ import annotations

from dataclasses import dataclass

from repo_healthcheck.github_api import RepoInfo
from repo_healthcheck.score import Score

__all__ = ["ITEMS", "DEFAULT_ITEMS", "DoneItem", "checklist", "is_ready"]

# key -> the label the page shows.
ITEMS: dict[str, str] = {
    "fixes": "All checks pass (score 100)",
    "backlog": "No open pull requests or issues",
    "pypi": "Published on PyPI (Python packages)",
    "release": "Latest release matches the package version",
    "social": "Social preview image set",
    "topics": "Topics set",
    "changelog": "CHANGELOG present",
    "handoff": "HANDOFF present",
    "readme": "README checked by you since the last push",
}

DEFAULT_ITEMS: tuple[str, ...] = tuple(ITEMS)


@dataclass(frozen=True)
class DoneItem:
    key: str
    label: str
    result: bool | None
    note: str = ""  # a short reason, shown beside the item


def _published(repo: RepoInfo) -> bool:
    """True when PyPI was asked about this repo: a public Python package that is not marked an app."""
    return bool(repo.package_name) and repo.visibility != "private" and repo.kind != "app" and repo.pypi_status != ""


def _item(key: str, repo: RepoInfo, score: Score) -> tuple[bool | None, str]:
    if key == "fixes":
        return (None, "") if score.percent is None else (score.percent == 100, f"score {score.percent}")
    if key == "backlog":
        n = len(repo.pull_titles) + len(repo.issue_titles)
        return (n == 0, f"{n} open" if n else "")
    if key == "pypi":
        if not _published(repo) or repo.pypi_status == "unknown":
            return None, ""
        why = {"unlisted": "not on PyPI", "unverified": "name belongs to another project"}
        return repo.pypi_status == "published", why.get(repo.pypi_status, "")
    if key == "release":
        if not _published(repo) or not repo.package_version:
            return None, ""
        if not repo.latest_release:
            return False, "no GitHub release"
        same = repo.latest_release.lstrip("vV") == repo.package_version
        return same, f"release {repo.latest_release}, package {repo.package_version}"
    if key == "social":
        if repo.visibility != "public" or repo.is_fork or repo.social_preview is None:
            return None, ""
        return repo.social_preview, ""
    if key == "topics":
        return (None, "") if repo.visibility == "private" else (bool(repo.topics), "")
    if key == "changelog":
        return repo.has_changelog, ""
    if key == "handoff":
        return repo.has_handoff, ""
    if key == "readme":
        if not repo.readme_reviewed:
            return False, "not checked yet"
        return repo.readme_reviewed >= repo.pushed, f"checked {repo.readme_reviewed}, last push {repo.pushed}"
    raise KeyError(key)


def checklist(repo: RepoInfo, score: Score, required: tuple[str, ...] = DEFAULT_ITEMS) -> list[DoneItem]:
    """Every required item with its result for this repo."""
    return [DoneItem(k, ITEMS[k], *_item(k, repo, score)) for k in required if k in ITEMS]


def is_ready(items: list[DoneItem], *, already_finished: bool) -> bool:
    """All items pass or do not apply, at least one really passes, and the repo is not finished yet."""
    if already_finished or not items:
        return False
    return all(i.result is not False for i in items) and any(i.result for i in items)
