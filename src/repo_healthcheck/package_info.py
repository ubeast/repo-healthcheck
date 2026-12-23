"""What a Python repo says about itself as a package, and whether PyPI agrees.

Two separate questions, both answered without writing anything:

1. Is the repo's ``pyproject.toml`` usable? It must parse as TOML and have the standard
   ``[project]`` table with a name and a version (or declare the version ``dynamic``). Tools such
   as uv, pip and build all read this one standard table, so there is no uv-specific format.
   Poetry's older ``[tool.poetry]`` layout is reported as not usable because it is not the standard.
2. Is that package published on PyPI, which version, and is the PyPI project really *this* repo
   (and not someone else's package that happens to share the name)?

The network call is injected (``fetch``) so tests never touch PyPI, and it never receives a
GitHub token: PyPI is a different service.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass

from repo_healthcheck.toml_compat import tomllib

__all__ = ["ProjectFile", "PypiInfo", "parse_pyproject", "lookup_pypi", "is_newer", "PYPI_JSON_URL"]

PYPI_JSON_URL = "https://pypi.org/pypi/{name}/json"

# (HTTP status, body) for a URL. Injected so tests can fake PyPI.
Fetch = Callable[[str], tuple[int, bytes]]


@dataclass(frozen=True)
class ProjectFile:
    """What a ``pyproject.toml`` declares. ``problem`` is empty when the file is usable."""

    name: str = ""
    version: str = ""
    problem: str = ""


@dataclass(frozen=True)
class PypiInfo:
    """PyPI's answer for one package name.

    ``status``: ``published`` (found and its links point at this repo), ``unverified`` (the name
    exists but nothing links it to this repo, so it may be someone else's), ``unlisted`` (no such
    project) or ``unknown`` (PyPI could not be reached or gave an unreadable answer).
    """

    status: str = ""
    version: str = ""
    url: str = ""


def parse_pyproject(text: str) -> ProjectFile:
    """Read name, version and the reason a file is not usable (``problem``), if it is not."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        return ProjectFile(problem=f"is not valid TOML ({exc})")
    project = data.get("project")
    if not isinstance(project, dict):
        if "poetry" in (data.get("tool") or {}):
            return ProjectFile(problem="uses Poetry's older layout; the standard [project] table is missing")
        return ProjectFile(problem="has no [project] table")
    name = str(project.get("name") or "")
    version = str(project.get("version") or "")
    if not name:
        return ProjectFile(problem="[project] has no name")
    if not version and "version" not in (project.get("dynamic") or []):
        return ProjectFile(name=name, problem="[project] has no version")
    return ProjectFile(name=name, version=version)


def _links(info: dict[str, object]) -> str:
    """Every address PyPI lists for a project, lowercased, as one string to search."""
    urls = info.get("project_urls")
    values = [str(v) for v in urls.values()] if isinstance(urls, dict) else []
    values += [str(info.get("home_page") or ""), str(info.get("package_url") or "")]
    return " ".join(values).lower()


def lookup_pypi(name: str, full_name: str, fetch: Fetch) -> PypiInfo:
    """Ask PyPI about ``name`` and check it belongs to the GitHub repo ``full_name``."""
    # PyPI treats - _ . as the same character, and its JSON endpoint takes the plain name.
    status, body = fetch(PYPI_JSON_URL.format(name=re.sub(r"[^A-Za-z0-9._-]", "", name)))
    if status == 404:
        return PypiInfo(status="unlisted")
    if status != 200:
        return PypiInfo(status="unknown")
    try:
        info = json.loads(body)["info"]
        version = str(info.get("version") or "")
        page = str(info.get("package_url") or f"https://pypi.org/project/{name}/")
        mine = f"github.com/{full_name}".lower() in _links(info)
    except (ValueError, KeyError, TypeError, AttributeError):
        return PypiInfo(status="unknown")
    return PypiInfo(status="published" if mine else "unverified", version=version, url=page)


def _key(version: str) -> tuple[int, ...]:
    """Numeric parts of a version, ``"0.2.0rc1"`` -> ``(0, 2, 0)``. Good enough to compare releases."""
    return tuple(int(p) for p in re.findall(r"\d+", version.split("+")[0].split("-")[0])[:4])


def is_newer(version: str, than: str) -> bool:
    """True if ``version`` is a higher release than ``than`` (False when either is unreadable)."""
    a, b = _key(version), _key(than)
    return bool(a and b and a > b)
