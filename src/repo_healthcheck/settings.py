"""The person's own settings file: written-down check exceptions, and what kind of thing each repo is.

Two things the tool cannot work out from GitHub alone, so the person says them once, in TOML:

* **Waivers**: "this repo is exempt from this check, because ...". Some failures are not defects.
  Rather than leave such a repo looking broken (or quietly hide the check) the exception and its
  reason are written down; the page shows the check as "waived" with that reason and leaves it
  out of the score and the fix list. A reason is required on purpose: an exception nobody can
  explain later is just a hidden problem.
* **Reviewed**: the date you checked a repo's README (only you can judge that).
* **Done**: which checklist items make a repo "ready to lock" (default: all of them, see ``done.py``).
* **Kinds**: whether a repo is an ``app`` (people download or open it; not a library) or a
  ``package`` (something to install with a package manager). A ``pyproject.toml`` alone cannot
  tell them apart, and an app is not expected to be on PyPI.

Format (see ``repo-healthcheck.example.toml``)::

    [[waive]]
    repo = "owner/name"
    check = "ci"            # a check key, see score.CHECK_KEYS
    reason = "Why this check does not apply."

    [[kind]]
    repo = "owner/name"
    kind = "app"            # "app" or "package"

    [[finished]]
    repo = "owner/name"
    reason = "done for now"   # shown on the page; marks it finished here only, nothing changes on GitHub

    [[reviewed]]
    repo = "owner/name"
    date = "2026-12-21"     # you checked the README; counts until the next push

    [done]
    require = ["fixes", "pypi"]   # optional: which items make a repo "ready to lock" (see done.py)

The file names repos, so it is git-ignored; only the example is committed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from repo_healthcheck.done import DEFAULT_ITEMS, ITEMS
from repo_healthcheck.score import CHECK_KEYS
from repo_healthcheck.toml_compat import tomllib

__all__ = ["DEFAULT_PATH", "KINDS", "Settings", "load_settings"]

# Looked for in the folder the command is run from; absent means "no settings".
DEFAULT_PATH = Path("repo-healthcheck.toml")

KINDS = ("app", "package")


@dataclass(frozen=True)
class Settings:
    """Both tables, keyed by lowercase ``owner/name``."""

    waived: dict[str, dict[str, str]] = field(default_factory=dict)  # repo -> {check key: reason}
    kinds: dict[str, str] = field(default_factory=dict)  # repo -> "app" | "package"
    finished: dict[str, str] = field(default_factory=dict)  # repo -> reason, finished in this dashboard only
    reviewed: dict[str, str] = field(default_factory=dict)  # repo -> date (YYYY-MM-DD) the README was checked
    done_items: tuple[str, ...] = DEFAULT_ITEMS  # which items make a repo "ready to lock"


def _text(entry: Any, key: str) -> str:
    return str(entry.get(key) or "").strip()


def load_settings(path: Path) -> Settings:
    """Read the file. Raises ``ValueError`` naming the problem if anything in it is wrong."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ValueError(f"{path}: not valid TOML ({exc})") from exc
    valid = set(CHECK_KEYS.values())
    waived: dict[str, dict[str, str]] = {}
    for n, entry in enumerate(data.get("waive") or [], start=1):
        repo, check, reason = _text(entry, "repo"), _text(entry, "check"), _text(entry, "reason")
        if "/" not in repo:
            raise ValueError(f"{path}: waive #{n} needs repo = \"owner/name\"")
        if check not in valid:
            raise ValueError(f"{path}: waive #{n} ({repo}) has unknown check {check!r}; use one of {sorted(valid)}")
        if not reason:
            raise ValueError(f"{path}: waive #{n} ({repo}, {check}) needs a reason")
        waived.setdefault(repo.lower(), {})[check] = reason
    kinds: dict[str, str] = {}
    for n, entry in enumerate(data.get("kind") or [], start=1):
        repo, kind = _text(entry, "repo"), _text(entry, "kind")
        if "/" not in repo:
            raise ValueError(f"{path}: kind #{n} needs repo = \"owner/name\"")
        if kind not in KINDS:
            raise ValueError(f"{path}: kind #{n} ({repo}) must be one of {list(KINDS)}, not {kind!r}")
        kinds[repo.lower()] = kind
    finished: dict[str, str] = {}
    for n, entry in enumerate(data.get("finished") or [], start=1):
        repo, reason = _text(entry, "repo"), _text(entry, "reason")
        if "/" not in repo or not reason:
            raise ValueError(f"{path}: finished #{n} needs repo = \"owner/name\" and a reason")
        finished[repo.lower()] = reason
    reviewed: dict[str, str] = {}
    for n, entry in enumerate(data.get("reviewed") or [], start=1):
        repo, when = _text(entry, "repo"), _text(entry, "date")
        if "/" not in repo or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", when):
            raise ValueError(f"{path}: reviewed #{n} needs repo = \"owner/name\" and date = \"YYYY-MM-DD\"")
        reviewed[repo.lower()] = when
    required = tuple((data.get("done") or {}).get("require") or DEFAULT_ITEMS)
    unknown = [k for k in required if k not in ITEMS]
    if unknown:
        raise ValueError(f"{path}: [done] require has unknown items {unknown}; use some of {list(ITEMS)}")
    return Settings(waived=waived, kinds=kinds, finished=finished, reviewed=reviewed, done_items=required)
