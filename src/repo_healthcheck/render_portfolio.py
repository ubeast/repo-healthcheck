"""Render health-check results as the portfolio dashboard: overview, repos, fix queue, insights.

The page (``portfolio_assets/``) was first drawn as a static mock-up with its own copy of the
scoring rules and a snapshot of data. This module is what makes it a tool: it works out
everything that is a *rule* in Python -- scores, weights, grade cutoffs, which fix belongs to
which check, how urgent it is -- and hands the page a finished data object, so the page only
draws and filters. Change a weight in ``score.py`` and the page follows; there is no second
copy to forget.

The data object (one JSON blob in the page) has page-wide settings (``generated``,
``stale_days``, ``primary_owner``, ``grade_cutoffs``, ``check_weights``) and one record per
repo. See ``_repo_record`` for the fields.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from repo_healthcheck import done
from repo_healthcheck.fix_links import fix_for
from repo_healthcheck.github_api import RepoInfo
from repo_healthcheck.health import DEFAULT_STALE_DAYS, RepoHealth, has_code
from repo_healthcheck.package_info import is_newer
from repo_healthcheck.score import CHECK_KEYS, GRADE_CUTOFFS, OPTIONAL_WEIGHTS, WEIGHTS, Score, score_repo

__all__ = ["render", "ISSUE_RULES", "drop_waived"]

ASSETS_DIR = Path(__file__).parent / "portfolio_assets"

MARKER = re.compile(r"\{\{([A-Z_]+)\}\}")

# Fix-item urgency, as the page's queue groups them: p0 breaks things or loses history,
# p1 is core project setup, p2 is polish, backlog is ongoing work (pull requests, issues).
P0, P1, P2, BACKLOG = "p0", "p1", "p2", "backlog"


@dataclass(frozen=True)
class IssueRule:
    """How one kind of ``health`` issue sentence is filed on the dashboard."""

    prefix: str  # the start of the sentence health.check writes
    gap: str  # the dashboard's gap key (filters and bars)
    check: str | None  # the scored check it belongs to, or None if it isn't scored
    priority: str


# One place that knows the wording of ``health.check``'s sentences. Every sentence it can
# write must start with a prefix here: ``tests/test_render_portfolio.py`` builds a repo that
# trips every check and fails if one is unmatched, so rewording a sentence cannot silently
# demote it to the default.
ISSUE_RULES: tuple[IssueRule, ...] = (
    IssueRule("empty", "files", "files", P2),
    IssueRule("extra branches", "branches", "branches", P2),
    IssueRule("pull request waiting", "pulls", None, BACKLOG),
    IssueRule("open issue", "issues", None, BACKLOG),
    IssueRule("automated jobs", "jobs", "jobs", P0),
    IssueRule("no README", "readme", "readme", P0),
    IssueRule("no CLAUDE.md", "claude_md", "instructions", P2),
    IssueRule("no AGENTS.md", "agents_md", "instructions", P2),
    IssueRule("no license", "license", "license", P1),
    IssueRule("no description", "description", "description", P2),
    IssueRule("no topics", "topics", "topics", P2),
    IssueRule("no social preview", "social", "social", P2),
    IssueRule("no .gitignore", "gitignore", "gitignore", P2),
    IssueRule("no tests", "tests", "tests", P1),
    IssueRule("no CI", "ci", "ci", P1),
    IssueRule("no pyproject", "pyproject", None, P1),
    IssueRule("pyproject.toml ", "pyproject", None, P1),  # present but not usable
    IssueRule("PyPI name", "pypi_name", None, P1),
    IssueRule("main branch not protected", "protected", "protected", P0),
    IssueRule("stale", "fresh", "fresh", P2),
)

# Used for an issue sentence no rule matches (should not happen; see the test above).
UNKNOWN_RULE = IssueRule("", "other", None, P2)


def _primary_owner(results: list[RepoHealth]) -> str:
    """The most-represented owner (same rule as the other renderers; see
    ``render_dashboard._primary_owner`` for why it is repeated, not shared).
    """
    counts = Counter(h.repo.owner for h in results)
    return counts.most_common(1)[0][0] if counts else ""


def _split_issue(issue: str) -> tuple[str, str]:
    """``"open issue: #4 title"`` -> ``("open issue", "#4 title")``; no colon -> whole text, no detail."""
    kind, sep, detail = issue.partition(": ")
    return (kind, detail) if sep else (issue, "")


def _rule_for(issue: str) -> IssueRule:
    return next((rule for rule in ISSUE_RULES if issue.startswith(rule.prefix)), UNKNOWN_RULE)


def _fix_items(issues: list[str], repo: RepoInfo) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for issue in issues:
        kind, detail = _split_issue(issue)
        rule = _rule_for(issue)
        if rule.check in repo.waived:
            continue  # exempt by a written exception: not a problem, not a fix
        fix = fix_for(repo, rule.gap, detail)
        items.append(
            {
                "kind": kind,
                "detail": detail,
                "key": rule.gap,
                "check": rule.check,
                "pri": rule.priority,
                "fix": fix.to_dict() if fix else None,  # the page's "Fix" button, see fix_links.py
            }
        )
    return items


def _not_applicable(health: RepoHealth) -> list[str]:
    """Gap keys that cannot apply to this repo, so the page leaves it out of 'x of y repos' counts."""
    r = health.repo
    out = [rule.gap for rule in ISSUE_RULES if rule.check in r.waived]
    if "Claude" not in r.ai_tools:
        out.append("claude_md")
    if not any(tool != "Claude" for tool in r.ai_tools):
        out.append("agents_md")
    if r.language != "Python":
        out.append("pyproject")
    if not r.package_name or r.pypi_status != "unverified":
        out.append("pypi_name")
    if not has_code(r):
        out.append("tests")  # pages-only or no recognised code: nothing to test
    if r.is_fork or r.locked:
        out.append("ci")  # forks are not your code; a locked repo can never run CI
    if r.visibility == "private":
        out.extend(["license", "topics"])  # not judged on private repos, see score._checks
    if r.visibility != "public" or r.is_fork or r.social_preview is None:
        out.append("social")
    if r.branch_protected is None:
        out.append("protected")
    if r.jobs not in ("passing", "failing", "off"):
        out.append("jobs")
    if r.branches is None:
        out.extend(["branches", "files"])
    return out


def _protection_word(protected: bool | None) -> str:
    return "" if protected is None else ("protected" if protected else "not protected")


def _locked_reason(health: RepoHealth) -> str:
    r = health.repo
    if r.locked:
        return "Locked by a GitHub ruleset: nothing more to do"
    if r.handoff_done:
        return "HANDOFF.md says nothing is left"
    if r.marked_finished:
        return f"Marked finished in your settings: {r.marked_finished}"
    return ""


def _package_badge(r: RepoInfo) -> dict[str, str]:
    """The PyPI badge for a repo, worded here so the page only draws it.

    ``tone``: ``ok`` (published and current), ``warn`` (published but the repo is ahead, or the name
    belongs to something else) or ``none`` (a Python package that is not on PyPI). Empty dict =
    nothing to say (not a package, a private repo, or PyPI could not be asked).
    """
    if r.kind == "app" or not r.package_name or r.pypi_status in ("", "unknown"):
        return {}  # an app is not expected to be on PyPI, so no badge either way
    release = f"GitHub release {r.latest_release}" if r.latest_release else "no GitHub release yet"
    # "on_pypi" is "1" only when PyPI's project really is this repo's (not a same-name stranger).
    base = {"name": r.package_name, "url": r.pypi_url, "release": release, "on_pypi": "1" if r.pypi_status == "published" else ""}
    if r.pypi_status == "unlisted":
        return {**base, "tone": "none", "label": "Not on PyPI"}
    if r.pypi_status == "unverified":
        return {**base, "tone": "warn", "label": "PyPI name taken by another project"}
    if is_newer(r.package_version, r.pypi_version):
        return {**base, "tone": "warn", "label": f"PyPI {r.pypi_version}, repo is ahead ({r.package_version})"}
    return {**base, "tone": "ok", "label": f"On PyPI {r.pypi_version}"}


def _type_label(r: RepoInfo) -> str:
    """"App" or "Package" when the person said so; else "PyPI package" when it is published there; else "".

    Only said when it is known. Whether a repo is an app or a library cannot be read from GitHub,
    so it is never guessed.
    """
    if r.kind == "app":
        return "App"
    if r.kind == "package":
        return "Package"
    return "PyPI package" if r.pypi_status == "published" else ""


def _repo_record(h: RepoHealth, s: Score, primary: str, required: tuple[str, ...]) -> dict[str, Any]:
    """Everything the page needs about one repo."""
    r = h.repo
    items = _fix_items(h.issues, r)
    checklist = done.checklist(r, s, required)
    return {
        # The "ready to lock" checklist (done.py): the person's own definition of a finished project.
        "done": [
            {"key": i.key, "label": i.label, "result": "na" if i.result is None else ("pass" if i.result else "fail"),
             "note": i.note}
            for i in checklist
        ],
        "ready_to_lock": done.is_ready(checklist, already_finished=s.state == "finished"),
        "name": r.name,
        "full_name": r.full_name,
        "owner": r.owner,
        "url": r.url,
        "platform": r.platform,
        "visibility": r.visibility,
        "archived": r.archived,
        "finished": s.state == "finished",
        "locked_reason": _locked_reason(h),
        "language": r.language or "Unknown language",  # GitHub reports none for repos with no recognised code
        "description": r.description,
        "pushed": r.pushed,
        "image": r.image,  # data: URI of the repo's picture, or "" (see images.py)
        "branches": r.branches,
        "prs": r.open_prs or 0,
        "gaps": list(dict.fromkeys(str(item["key"]) for item in items)),
        "excluded": _not_applicable(h),
        "scored_checks": [
            {"key": CHECK_KEYS[c.label], "result": "na" if c.passed is None else ("pass" if c.passed else "fail")}
            for c in s.checks
        ],
        "fix_items": items,
        "package": _package_badge(r),
        "release": r.latest_release,  # latest GitHub release tag, "" if none; shown on the card for non-packages
        "type_label": _type_label(r),
        "state_label": "Locked" if r.locked else "Finished",  # why a finished repo is finished, for the row view
        "waived": r.waived,  # check key -> reason; shown in the drawer
        # A finished repo is not scored, but if a core check still fails the page says so
        # ("Finished, but CI configured is missing") rather than letting "done" hide it.
        "finished_open": [
            CHECK_KEYS[c.label]
            for c in s.checks
            if s.state == "finished" and c.passed is False and c.weight and c.label not in OPTIONAL_WEIGHTS
        ],
        # Who is using the repo. Stars/forks are all time; clones/views are the last 14 days
        # as [total, unique]; downloads are release files, all time. null = GitHub wouldn't say.
        "audience": {
            "stars": r.stars,
            "forks": r.forks,
            "clones": r.clones,
            "clones_unique": r.clones_unique,
            "views": r.views,
            "views_unique": r.views_unique,
            "downloads": r.downloads,
        },
        "facts": {
            "License": r.license,
            "Jobs": r.jobs,
            "AI help": ", ".join(r.ai_tools),
            "Protected": _protection_word(r.branch_protected),
            "Website": r.site_url or "no",
            "Branches": "" if r.branches is None else str(r.branches),
            "Pull requests": str(r.open_prs or 0),
            "Open issues": str(r.open_issues),
            "Last change": r.pushed,
        },
    }


def _js_json(value: Any) -> str:
    """JSON that is safe inside a ``<script>`` tag (``</script>`` in the data can't end it early)."""
    return json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


def drop_waived(results: list[RepoHealth]) -> list[RepoHealth]:
    """Remove issues the person waived in their settings file, and re-sort worst-first.

    Done once up front so the terminal table and every page agree on what counts as a problem.
    """
    kept = [
        RepoHealth(repo=h.repo, issues=[i for i in h.issues if _rule_for(i).check not in h.repo.waived])
        for h in results
    ]
    return sorted(kept, key=lambda h: (-h.issue_count, h.repo.full_name.lower()))


def render(
    results: list[RepoHealth],
    *,
    stale_days: int = DEFAULT_STALE_DAYS,
    today: date | None = None,
    banner: str = "",
    done_items: tuple[str, ...] = done.DEFAULT_ITEMS,
) -> str:
    """Return a complete, self-contained HTML document as a string."""
    day = today or date.today()
    primary = _primary_owner(results)
    data = {
        "generated": day.isoformat(),
        "stale_days": stale_days,
        "primary_owner": primary,
        "banner": banner,  # non-empty for the public demo: shown as a bar at the top of the page
        "grade_cutoffs": [[minimum, letter] for minimum, letter in GRADE_CUTOFFS],
        "check_weights": {CHECK_KEYS[label]: weight for label, weight in {**WEIGHTS, **OPTIONAL_WEIGHTS}.items()},
        # Keys of checks that count only when the person switches them on in the page.
        "optional_checks": [CHECK_KEYS[label] for label in OPTIONAL_WEIGHTS],
        "repos": [_repo_record(h, score_repo(h, stale_days=stale_days, today=day), primary, done_items) for h in results],
    }

    def read(name: str) -> str:
        return (ASSETS_DIR / name).read_text(encoding="utf-8")

    values = {"CSS": read("dashboard.css"), "DATA": _js_json(data), "JS": read("dashboard.js")}

    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in values:
            raise ValueError(f"dashboard template uses an unknown marker {{{{{name}}}}}")
        return values[name]

    # One pass only: inserted text (the data, the script) is never re-scanned for markers.
    return MARKER.sub(fill, read("template.html"))
