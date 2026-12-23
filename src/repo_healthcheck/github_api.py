"""GitHub API client: fetch every repo the token can see, with health-check fields.

Standard-library only (``urllib``) -- no HTTP client dependency. Adapted from
the ``fetch_github`` logic in ``one-file-tools/tools/repo-inventory/repo_inventory.py``,
narrowed to the fields this tool's health checks need. Unlike the source
script (where the analogous fields are opt-in via ``--full``), those fields
are always fetched here -- they're the point of this tool.

See ``gitlab_api.py`` for the GitLab equivalent -- a separate module (GitLab's
auth, pagination, and endpoint shapes are different enough that sharing one
client wasn't worth it), producing the same ``RepoInfo`` shape so nothing
downstream (``health.py``, the renderers) needs to know which platform a
repo came from.

Speed tradeoff: three extra requests per repo beyond the single list-endpoint
call -- one root-directory listing (``_root_listing``, which answers README /
CLAUDE.md / src-layout / tests / .gitignore / CI-config in a single request
rather than one request per item), one branch-protection check, and one
contributor count. For ~50 repos that's ~150 requests, comfortably inside
GitHub's authenticated rate limit (5000/hr) but noticeably slower than a
plain list.
"""

from __future__ import annotations

import base64
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from repo_healthcheck import handoff
from repo_healthcheck.ai_tools import detect
from repo_healthcheck.cache import RepoCache
from repo_healthcheck.images import MAX_BYTES, TYPES, data_uri, pick_image
from repo_healthcheck.package_info import PypiInfo, lookup_pypi, parse_pyproject

__all__ = ["RepoInfo", "ApiError", "fetch_repos", "resolve_token"]

GITHUB_API = "https://api.github.com"
USER_AGENT = "repo-healthcheck/0.1 (+https://github.com/ubeast/repo-healthcheck)"


class ApiError(RuntimeError):
    """A non-retryable API failure with a human-readable message."""


@dataclass(frozen=True)
class RepoInfo:
    """One repo (GitHub or GitLab), normalised to the fields health checks need.

    Shared by both ``github_api.fetch_repos`` and ``gitlab_api.fetch_repos`` --
    ``platform`` ("github" or "gitlab") is the only field that tells them
    apart; everything else (``health.py``, the renderers) is written against
    this one shape and never branches on platform.

    ``license`` is ``""`` when no license is detected. ``contributors`` and
    ``branch_protected`` are ``None`` only if the value could not be
    determined (e.g. an empty repo with no commits yet, or a protection
    check the token lacks permission to read) -- distinct from ``False``,
    which means checked and confirmed missing/unprotected.
    """

    owner: str
    name: str
    full_name: str
    description: str
    visibility: str
    is_fork: bool
    archived: bool
    license: str
    has_readme: bool
    has_claude_md: bool
    has_src_layout: bool
    has_tests_dir: bool
    has_gitignore: bool
    has_ci_config: bool
    has_pyproject: bool
    branch_protected: bool | None
    contributors: int | None
    platform: str = "github"
    topics: list[str] = field(default_factory=list)
    language: str = ""
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    default_branch: str = ""
    created: str = ""
    updated: str = ""
    pushed: str = ""
    url: str = ""
    # Filled from ``Activity`` (GitHub only). None / "" means "not checked".
    branches: int | None = None
    stray_branches: list[str] = field(default_factory=list)
    open_prs: int | None = None
    jobs: str = ""  # "passing", "failing", "off" or "none"
    job_problems: list[str] = field(default_factory=list)
    has_site: bool = False
    locked: bool = False  # a ruleset refuses all changes to the default branch
    handoff_done: bool = False  # HANDOFF.md says nothing is left
    marked_finished: str = ""  # reason, when the person marked it finished in their settings file only (nothing on GitHub)
    site_url: str = ""
    image: str = ""  # data: URI of the repo's picture
    # True if a social preview was uploaded in the repo's GitHub settings, False if not, None if
    # unknown (no token: only the GraphQL API can tell).
    social_preview: bool | None = None
    has_agents_md: bool = False  # AGENTS.md or GEMINI.md
    ai_tools: list[str] = field(default_factory=list)
    pull_titles: list[str] = field(default_factory=list)  # "#3 title" per open PR
    issue_titles: list[str] = field(default_factory=list)  # "#4 title" per open issue
    clones: int | None = None  # see Activity: last 14 days, None = not readable
    clones_unique: int | None = None
    views: int | None = None
    views_unique: int | None = None
    downloads: int | None = None  # release-file downloads, all time
    # Python packaging (see package_info.py). ``pyproject_problem`` is "" when the file is usable.
    pyproject_problem: str = ""
    package_name: str = ""
    package_version: str = ""  # what the repo's pyproject.toml says
    pypi_status: str = ""  # "", "published", "unverified", "unlisted", "unknown"; "" = not checked
    pypi_version: str = ""
    pypi_url: str = ""
    latest_release: str = ""  # tag of the newest GitHub Release, "" if none
    waived: dict[str, str] = field(default_factory=dict)  # check key -> reason it is exempt (see settings.py)
    has_changelog: bool = False  # a CHANGELOG* file at the root
    has_handoff: bool = False  # a HANDOFF.md at the root
    readme_reviewed: str = ""  # date (YYYY-MM-DD) the person said they checked the README, from their settings
    kind: str = ""  # "app" or "package" as the person said in their settings, "" if they did not


# Branches that are meant to stay without a pull request. ``gh-pages`` holds a
# published website, so it is not a leftover.
PERMANENT_BRANCHES = frozenset({"gh-pages"})

# Run results that count as a broken job; "cancelled" and "skipped" do not.
FAILED_CONCLUSIONS = frozenset({"failure", "timed_out", "startup_failure"})


@dataclass(frozen=True)
class Activity:
    """Branches, pull requests, automated jobs and website of one repo."""

    branches: int | None = None
    stray_branches: list[str] = field(default_factory=list)
    open_prs: int | None = None
    jobs: str = ""
    job_problems: list[str] = field(default_factory=list)
    site_url: str = ""
    pull_titles: list[str] = field(default_factory=list)
    issue_titles: list[str] = field(default_factory=list)
    # Who is using the repo. All live (they change without a push) and ``None`` when GitHub won't
    # say: traffic needs push access to the repo, so a repo you only read gives ``None``.
    clones: int | None = None  # last 14 days (GitHub keeps no more), total
    clones_unique: int | None = None
    views: int | None = None  # page visits, last 14 days
    views_unique: int | None = None
    downloads: int | None = None  # files attached to Releases, all time


@dataclass(frozen=True)
class PushData:
    """The facts about a repo that can only change when someone pushes to it.

    Split out from ``Activity`` so they can be cached (see ``cache.py``): a
    repo whose ``pushed_at`` has not moved still has the same files,
    contributors, license text and picture. Everything that can change
    *without* a push (pull requests, jobs, protection, issues) stays in
    ``Activity`` and is fetched every run.
    """

    files: frozenset[str] = frozenset()  # lowercased file names at the root
    dirs: frozenset[str] = frozenset()  # lowercased folder names at the root
    license: str = ""
    handoff_done: bool = False
    contributors: int | None = None
    image: str = ""
    social_preview: bool | None = None
    ai_tools: tuple[str, ...] = ()
    pyproject_name: str = ""
    pyproject_version: str = ""
    pyproject_problem: str = ""

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe form for the cache (sets and tuples become sorted lists)."""
        return {
            "files": sorted(self.files),
            "dirs": sorted(self.dirs),
            "license": self.license,
            "handoff_done": self.handoff_done,
            "contributors": self.contributors,
            "image": self.image,
            "social_preview": self.social_preview,
            "ai_tools": list(self.ai_tools),
            "pyproject_name": self.pyproject_name,
            "pyproject_version": self.pyproject_version,
            "pyproject_problem": self.pyproject_problem,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PushData:
        """Rebuild from ``to_dict`` output; raises on a malformed entry."""
        contributors = data["contributors"]
        if contributors is not None and not isinstance(contributors, int):
            raise TypeError("contributors must be an int or null")
        return cls(
            files=frozenset(str(f) for f in data["files"]),
            dirs=frozenset(str(d) for d in data["dirs"]),
            license=str(data["license"]),
            handoff_done=bool(data["handoff_done"]),
            contributors=contributors,
            image=str(data["image"]),
            social_preview=_optional_bool(data["social_preview"]),
            ai_tools=tuple(str(t) for t in data["ai_tools"]),
            pyproject_name=str(data["pyproject_name"]),
            pyproject_version=str(data["pyproject_version"]),
            pyproject_problem=str(data["pyproject_problem"]),
        )


def _optional_bool(value: object) -> bool | None:
    """A cached ``bool | None``; anything else means the entry is malformed (a cache miss)."""
    if value is not None and not isinstance(value, bool):
        raise TypeError("expected a bool or null")
    return value


def resolve_token(token_env: str = "GITHUB_TOKEN") -> str | None:
    """Find a GitHub token: ``token_env`` first, then ``gh auth token`` if the
    ``gh`` CLI is installed and logged in. Returns ``None`` if neither works.
    """
    import os

    token = os.environ.get(token_env)
    if token:
        return token

    import shutil
    import subprocess

    if not shutil.which("gh"):
        return None
    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    token = result.stdout.strip()
    return token or None


def _headers(token: str | None) -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _request(url: str, headers: dict[str, str], *, timeout: float = 30.0) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 -- fixed https host
            body = resp.read()
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, hdrs, body
    except urllib.error.HTTPError as exc:
        body = exc.read()
        hdrs = {k.lower(): v for k, v in (exc.headers or {}).items()}
        return exc.code, hdrs, body
    except urllib.error.URLError as exc:
        raise ApiError(f"network error requesting {url}: {exc.reason}") from exc


def _rate_limit_pause(hdrs: dict[str, str]) -> float:
    retry_after = hdrs.get("retry-after")
    if retry_after and retry_after.isdigit():
        return min(float(retry_after), 60.0)
    reset = hdrs.get("x-ratelimit-reset")
    if reset and reset.isdigit():
        return min(max(float(reset) - time.time(), 1.0), 60.0)
    return 5.0


def _is_rate_limited(status: int, hdrs: dict[str, str], body: bytes) -> bool:
    if status == 429:
        return True
    if hdrs.get("x-ratelimit-remaining") == "0":
        return True
    return b"rate limit" in body.lower() or b"secondary rate" in body.lower()


def _short_body(body: bytes) -> str:
    text = body.decode("utf-8", "replace").strip().replace("\n", " ")
    return (text[:200] + "...") if len(text) > 200 else text


def _get_json(url: str, headers: dict[str, str], *, retries: int = 1) -> tuple[Any, dict[str, str]]:
    """GET a JSON endpoint, retrying once on a rate-limit response."""
    attempt = 0
    while True:
        status, hdrs, body = _request(url, headers)
        if status == 200:
            return json.loads(body or b"null"), hdrs
        if status == 204:
            return None, hdrs
        if status in (403, 429) and _is_rate_limited(status, hdrs, body):
            if attempt < retries:
                wait = _rate_limit_pause(hdrs)
                print(f"  rate-limited, sleeping {wait:.0f}s then retrying...", file=sys.stderr)
                time.sleep(wait)
                attempt += 1
                continue
            raise ApiError("rate limit exceeded and retry did not help -- wait a while and try again")
        if status in (401, 403):
            raise ApiError(f"{status} from {url} -- check the token value and its scopes ({_short_body(body)})")
        if status == 404:
            raise ApiError(f"404 from {url} -- not found, or the token can't see it")
        raise ApiError(f"{status} from {url}: {_short_body(body)}")


def _parse_link_header(value: str | None) -> dict[str, str]:
    """Parse an RFC 5988 ``Link`` header into ``{rel: url}``."""
    out: dict[str, str] = {}
    if not value:
        return out
    for part in value.split(","):
        segs = part.split(";")
        if len(segs) < 2:
            continue
        link = segs[0].strip().lstrip("<").rstrip(">")
        for attr in segs[1:]:
            attr = attr.strip()
            if attr.startswith("rel="):
                out[attr[4:].strip().strip('"')] = link
    return out


def _last_page_from_link(value: str | None) -> int | None:
    links = _parse_link_header(value)
    last = links.get("last")
    if not last:
        return None
    query = urllib.parse.urlparse(last).query
    pages = urllib.parse.parse_qs(query).get("page")
    return int(pages[0]) if pages and pages[0].isdigit() else None


def _paginate(url: str, headers: dict[str, str]) -> list[Any]:
    items: list[Any] = []
    while url:
        data, hdrs = _get_json(url, headers)
        if isinstance(data, list):
            items.extend(data)
        elif data is not None:
            items.append(data)
        url = _parse_link_header(hdrs.get("link")).get("next", "")
    return items


def _date(value: Any) -> str:
    """Truncate an ISO 8601 timestamp to its ``YYYY-MM-DD`` date part."""
    if not value or not isinstance(value, str):
        return ""
    return value[:10] if len(value) >= 10 and value[4] == "-" else value


def _list_url(owner: str | None) -> str:
    if owner:
        return f"{GITHUB_API}/users/{urllib.parse.quote(owner)}/repos?per_page=100&sort=pushed"
    return (
        f"{GITHUB_API}/user/repos?per_page=100&sort=pushed"
        "&affiliation=owner,collaborator,organization_member"
    )


def _contributor_count(full_name: str, headers: dict[str, str]) -> int | None:
    url = f"{GITHUB_API}/repos/{full_name}/contributors?per_page=1&anon=1"
    try:
        data, hdrs = _get_json(url, headers)
    except ApiError:
        return None
    last = _last_page_from_link(hdrs.get("link"))
    if last is not None:
        return last
    return len(data) if isinstance(data, list) else 0


def _branch_protection(full_name: str, branch: str, headers: dict[str, str]) -> bool | None:
    """Whether ``branch`` can't be force-pushed to or deleted.

    "Protected" here specifically means: branch protection is enabled, and
    both force pushes and branch deletion are disallowed. Deliberately does
    NOT require PR review counts or status checks -- those make sense for a
    team workflow but not for solo work, and this tool covers both. The
    force-push/deletion guard is the one thing worth enforcing regardless
    of team size: it's the difference between "an accident can rewrite or
    delete history" and "it can't."

    Returns ``None`` (unknown, not "unprotected") if the check itself
    fails for a reason other than "no protection configured". In practice
    the common case is GitHub's branch-protection API being a paid-plan
    feature for *private* repos -- it 403s with "Upgrade to GitHub Pro or
    make this repository public" regardless of the token's permissions, so
    most private repos on a free plan will read as unknown here, not
    unprotected. Public repos get a real 404/200 answer either way.
    """
    if not branch:
        return None
    status, _, body = _request(
        f"{GITHUB_API}/repos/{full_name}/branches/{urllib.parse.quote(branch)}/protection", headers
    )
    if status == 404:
        return False
    if status != 200:
        return None
    try:
        data = json.loads(body or b"{}")
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    force_push_allowed = bool((data.get("allow_force_pushes") or {}).get("enabled"))
    deletion_allowed = bool((data.get("allow_deletions") or {}).get("enabled"))
    return not force_push_allowed and not deletion_allowed


def _handoff_done(full_name: str, headers: dict[str, str]) -> bool:
    """Read the repo's HANDOFF.md and see whether it says nothing is left."""
    status, _, body = _request(f"{GITHUB_API}/repos/{full_name}/contents/HANDOFF.md", headers)
    if status != 200:
        return False
    try:
        data = json.loads(body or b"{}")
        text = base64.b64decode(data.get("content") or "").decode("utf-8", errors="replace")
    except (ValueError, AttributeError):
        return False
    return handoff.says_finished(text)


def _branch_rules(full_name: str, branch: str, headers: dict[str, str]) -> set[str]:
    """Rule types that GitHub *rulesets* apply to ``branch``.

    Rulesets are separate from classic branch protection, which reports
    "not protected" for a branch that only a ruleset guards. Returns an empty
    set if there are none or the request is refused.
    """
    if not branch:
        return set()
    status, _, body = _request(
        f"{GITHUB_API}/repos/{full_name}/rules/branches/{urllib.parse.quote(branch)}", headers
    )
    if status != 200:
        return set()
    try:
        data = json.loads(body or b"[]")
    except json.JSONDecodeError:
        return set()
    if not isinstance(data, list):
        return set()
    return {str(rule.get("type")) for rule in data if isinstance(rule, dict)}


def _root_listing(full_name: str, headers: dict[str, str]) -> tuple[set[str], set[str]]:
    """Return ``(lowercased file names, lowercased dir names)`` at repo root.

    One call answers several structural checks at once (README, CLAUDE.md,
    src/ layout, tests/, .gitignore, CI config) instead of one dedicated
    call per item. Trade-off: this is a plain root-directory listing, not
    GitHub's smarter ``/readme`` endpoint, so it won't find a README that
    lives outside the repo root or resolve symlinks -- an edge case rare
    enough not to be worth a second call.
    """
    try:
        data, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/contents", headers)
    except ApiError:
        return set(), set()
    if not isinstance(data, list):
        return set(), set()
    files = {e["name"].lower() for e in data if e.get("type") == "file" and "name" in e}
    dirs = {e["name"].lower() for e in data if e.get("type") == "dir" and "name" in e}
    return files, dirs


def _fetch_license_text(full_name: str, headers: dict[str, str]) -> str:
    """Fetch the repo's license file content via GitHub's dedicated ``/license`` endpoint.

    Deliberately not the plain contents API (``/contents/LICENSE``): that
    needs the exact, correctly-cased filename, which isn't reliably knowable
    from a root listing (``LICENSE`` vs ``License.md`` vs lowercase, etc.).
    ``/license`` resolves whatever file GitHub itself considers the license,
    case-insensitively, and returns its content regardless of whether GitHub's
    SPDX detection succeeded -- exactly the "file exists but is unclassified"
    case this fallback exists for.
    """
    try:
        data, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/license", headers)
    except ApiError:
        return ""
    if not isinstance(data, dict):
        return ""
    try:
        return base64.b64decode(data.get("content", "")).decode("utf-8", "replace")
    except (ValueError, TypeError):
        return ""


def _gnu_variant_from_text(text: str) -> str:
    """Identify a GNU license family from its own declared name in the file text.

    GitHub's detector reports ``NOASSERTION`` (shown as "Other") for some
    unmodified, standard-text GNU licenses -- its heuristic isn't perfect.
    But GNU licenses always state their own name in the title, so a plain
    substring check is a reliable fallback that doesn't need full SPDX
    matching -- narrow by design, not a general license classifier.

    Deliberately only checks the first 300 characters, not the whole file:
    GPL's own text (section 13) references "the GNU Affero General Public
    License" in a compatibility clause, so a whole-document search would
    misidentify plain GPL as AGPL. The title always appears in the first
    line or two; nothing legitimate is missed by not scanning the body.
    """
    upper = text[:300].upper()
    if "GNU AFFERO GENERAL PUBLIC LICENSE" in upper:
        return "AGPL"
    if "GNU LESSER GENERAL PUBLIC LICENSE" in upper:
        return "LGPL"
    if "GNU GENERAL PUBLIC LICENSE" in upper:
        return "GPL"
    if "GNU FREE DOCUMENTATION LICENSE" in upper:
        return "GFDL"
    return ""


def _detect_license(raw: dict[str, Any], full_name: str, headers: dict[str, str]) -> str:
    lic = raw.get("license") or {}
    detected = lic.get("spdx_id") or lic.get("name") or ""
    if detected and detected != "NOASSERTION":
        return detected
    return _gnu_variant_from_text(_fetch_license_text(full_name, headers)) or detected


def _branches_and_prs(
    full_name: str, default_branch: str, headers: dict[str, str]
) -> tuple[int | None, list[str], list[str] | None]:
    """``(branch count, branches nobody is working on, open pull request titles)``.

    A branch is "stray" if it is not the default one and has no open pull
    request from this repo, which is how work under way is told from leftovers.
    """
    base = f"{GITHUB_API}/repos/{full_name}"
    try:
        branches = [b["name"] for b in _paginate(f"{base}/branches?per_page=100", headers)]
        pulls = _paginate(f"{base}/pulls?state=open&per_page=100", headers)
    except ApiError:
        return None, [], None
    titles = [f"#{p.get('number')} {p.get('title', '')}" for p in pulls]
    in_review = {
        p["head"]["ref"] for p in pulls if (p["head"].get("repo") or {}).get("full_name") == full_name
    }
    keep = in_review | PERMANENT_BRANCHES | {default_branch}
    return len(branches), [b for b in branches if b not in keep], titles


def _jobs(full_name: str, default_branch: str, headers: dict[str, str]) -> tuple[str, list[str]]:
    """State of the repo's GitHub Actions workflows, plus the names with a problem.

    "off" means GitHub disabled a schedule for inactivity; a workflow someone
    disabled by hand is deliberate and ignored. "failing" means the latest
    finished run on the default branch failed.
    """
    base = f"{GITHUB_API}/repos/{full_name}/actions"
    try:
        listing, _ = _get_json(f"{base}/workflows?per_page=100", headers)
        workflows = (listing or {}).get("workflows", [])
        if not workflows:
            return "none", []
        off = [w["name"] for w in workflows if w.get("state") == "disabled_inactivity"]
        query = urllib.parse.urlencode({"branch": default_branch, "status": "completed", "per_page": 100})
        runs, _ = _get_json(f"{base}/runs?{query}", headers)
    except ApiError:
        return "", []
    names = {w["id"]: w["name"] for w in workflows if w.get("state") == "active"}
    latest: dict[int, str] = {}
    for run in (runs or {}).get("workflow_runs", []):  # newest first
        latest.setdefault(run.get("workflow_id"), run.get("conclusion") or "")
    failing = [name for wid, name in names.items() if latest.get(wid) in FAILED_CONCLUSIONS]
    if off:
        return "off", off + failing
    return ("failing", failing) if failing else ("passing", [])


def _site_url(full_name: str, headers: dict[str, str]) -> str:
    try:
        data, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/pages", headers)
    except ApiError:
        return ""
    return str((data or {}).get("html_url") or "")


def _homepage(raw: dict[str, Any]) -> str:
    """The repo's own "Website" setting, if it is a web address (anything else is not a demo link)."""
    url = str(raw.get("homepage") or "").strip()
    return url if url.startswith(("http://", "https://")) else ""


def _image(full_name: str, default_branch: str, headers: dict[str, str]) -> str:
    """The repo's own picture, if it has one (see ``images.pick_image``)."""
    base = f"{GITHUB_API}/repos/{full_name}/git"
    try:
        tree, _ = _get_json(f"{base}/trees/{urllib.parse.quote(default_branch)}?recursive=1", headers)
        entries = {e["path"]: e for e in (tree or {}).get("tree", []) if e.get("type") == "blob"}
        name = pick_image([(path, int(e.get("size") or 0)) for path, e in entries.items()])
        if not name:
            return ""
        blob, _ = _get_json(f"{base}/blobs/{entries[name]['sha']}", headers)
        content = base64.b64decode((blob or {}).get("content", ""))
    except (ApiError, ValueError):
        return ""
    return data_uri(name, content)


def _has_custom_preview(full_name: str, headers: dict[str, str]) -> bool | None:
    """Whether a social preview was uploaded in the repo's settings; ``None`` if it can't be told.

    Only GraphQL knows (REST has no field for it), so this needs a token. One extra request
    per repo, cached with the rest of ``PushData`` (the cache's 24 h cap covers the fact
    that uploading a preview is not a push).
    """
    if "Authorization" not in headers:
        return None
    owner, _, name = full_name.partition("/")
    query = "query($owner:String!,$name:String!){repository(owner:$owner,name:$name){usesCustomOpenGraphImage}}"
    body = json.dumps({"query": query, "variables": {"owner": owner, "name": name}}).encode()
    try:
        req = urllib.request.Request(f"{GITHUB_API}/graphql", data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=30.0) as resp:  # noqa: S310 -- fixed https host
            return bool(json.load(resp)["data"]["repository"]["usesCustomOpenGraphImage"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _uploaded_preview(full_name: str, headers: dict[str, str]) -> str:
    """The social preview uploaded in the repo's GitHub settings, or ``""``.

    It is not a file in the repo, and only the GraphQL API says whether one was
    uploaded (otherwise GitHub generates a text card, which is not worth showing).
    One extra request, made only for repos with no picture file.
    """
    owner, _, name = full_name.partition("/")
    query = (
        "query($owner:String!,$name:String!){repository(owner:$owner,name:$name)"
        "{usesCustomOpenGraphImage openGraphImageUrl}}"
    )
    body = json.dumps({"query": query, "variables": {"owner": owner, "name": name}}).encode()
    try:
        req = urllib.request.Request(f"{GITHUB_API}/graphql", data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=30.0) as resp:  # noqa: S310 -- fixed https host
            repo = json.load(resp)["data"]["repository"]
        if not repo["usesCustomOpenGraphImage"]:
            return ""
        # No auth header here: the address is its own permission, and is not the API host.
        with urllib.request.urlopen(repo["openGraphImageUrl"], timeout=30.0) as resp:  # noqa: S310
            kind = resp.headers.get_content_subtype()
            content = resp.read(MAX_BYTES + 1)
    except (OSError, ValueError, KeyError, TypeError):
        return ""
    if f".{kind}" not in TYPES or len(content) > MAX_BYTES:
        return ""
    return data_uri(f"preview.{kind}", content)


def _ai_tools(full_name: str, headers: dict[str, str]) -> list[str]:
    """Assistants that signed any of the newest 100 commits (one request)."""
    try:
        commits, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/commits?per_page=100", headers)
    except ApiError:
        return []
    return detect(commits if isinstance(commits, list) else [])


def _issue_titles(full_name: str, headers: dict[str, str]) -> list[str]:
    """Titles of open issues. GitHub lists pull requests as issues; drop those."""
    try:
        issues = _paginate(f"{GITHUB_API}/repos/{full_name}/issues?state=open&per_page=100", headers)
    except ApiError:
        return []
    return [f"#{i.get('number')} {i.get('title', '')}" for i in issues if "pull_request" not in i]


def _traffic(full_name: str, kind: str, headers: dict[str, str]) -> tuple[int, int] | None:
    """``(total, unique)`` for ``kind`` ("clones" or "views") over the last 14 days, or ``None``.

    GitHub keeps only 14 days and only shows it to people with push access, so a 403/404
    means "can't tell", not zero.
    """
    try:
        data, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/traffic/{kind}", headers)
        return int(data["count"]), int(data["uniques"])
    except (ApiError, KeyError, TypeError, ValueError):
        return None


def _pyproject(full_name: str, headers: dict[str, str]) -> tuple[str, str, str]:
    """(name, version, problem) from the repo's ``pyproject.toml``; problem is "" when usable."""
    try:
        data, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/contents/pyproject.toml", headers)
        text = base64.b64decode(data.get("content", "")).decode("utf-8", "replace")
    except (ApiError, AttributeError, ValueError, TypeError):
        return "", "", ""  # could not read it: say nothing rather than call it broken
    parsed = parse_pyproject(text)
    return parsed.name, parsed.version, parsed.problem


def _pypi_fetch(url: str) -> tuple[int, bytes]:
    """GET for PyPI. Deliberately has no GitHub token: it is another service."""
    try:
        status, _, body = _request(url, {"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=15.0)
    except ApiError:
        return 0, b""
    return status, body


def _latest_release(full_name: str, headers: dict[str, str]) -> str:
    """Tag of the newest GitHub Release, or "" when the repo has none."""
    try:
        data, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/releases/latest", headers, retries=0)
        return str(data.get("tag_name") or "")
    except (ApiError, AttributeError):
        return ""


def _release_downloads(full_name: str, headers: dict[str, str]) -> int | None:
    """Downloads of files attached to Releases, all time (a README link or "Download ZIP" is not counted)."""
    try:
        releases, _ = _get_json(f"{GITHUB_API}/repos/{full_name}/releases?per_page=100", headers)
        return sum(int(a.get("download_count") or 0) for r in releases for a in r.get("assets", []))
    except (ApiError, TypeError, ValueError, AttributeError):
        return None


def _activity(full_name: str, default_branch: str, has_site: bool, headers: dict[str, str]) -> Activity:
    """Fetch everything in ``Activity``.

    Speed tradeoff: up to seven more requests per repo (three of them for clones, views and
    release downloads), always live (never cached) because all of it can change without a push.
    """
    clones = _traffic(full_name, "clones", headers)
    views = _traffic(full_name, "views", headers)
    downloads = _release_downloads(full_name, headers)
    count, stray, titles = _branches_and_prs(full_name, default_branch, headers)
    jobs, problems = _jobs(full_name, default_branch, headers)
    site = _site_url(full_name, headers) if has_site else ""
    prs = None if titles is None else len(titles)
    return Activity(
        count, stray, prs, jobs, problems, site, titles or [],
        clones=clones[0] if clones else None,
        clones_unique=clones[1] if clones else None,
        views=views[0] if views else None,
        views_unique=views[1] if views else None,
        downloads=downloads,
    )


def _fetch_push_data(raw: dict[str, Any], full_name: str, headers: dict[str, str]) -> PushData:
    """Ask GitHub for every ``PushData`` field (the slow, cacheable part).

    Speed tradeoff: about five requests per repo, plus the picture download.
    """
    files, dirs = _root_listing(full_name, headers)
    branch = raw.get("default_branch") or ""
    nonempty = bool(files or dirs)
    image = _image(full_name, branch, headers) if nonempty else ""
    # The settings-uploaded preview is only readable with a token (GraphQL).
    social = _has_custom_preview(full_name, headers)
    # Skip the second request when GitHub says there is nothing uploaded.
    if not image and social is not False and "Authorization" in headers:
        image = _uploaded_preview(full_name, headers)
    name, version, problem = _pyproject(full_name, headers) if "pyproject.toml" in files else ("", "", "")
    return PushData(
        pyproject_name=name,
        pyproject_version=version,
        pyproject_problem=problem,
        files=frozenset(files),
        dirs=frozenset(dirs),
        license=_detect_license(raw, full_name, headers),
        handoff_done="handoff.md" in files and _handoff_done(full_name, headers),
        contributors=_contributor_count(full_name, headers),
        image=image,
        social_preview=social,
        ai_tools=tuple(_ai_tools(full_name, headers)) if nonempty else (),
    )


def _push_data(
    raw: dict[str, Any], full_name: str, headers: dict[str, str], cache: RepoCache | None
) -> PushData:
    """``PushData`` from the cache when the repo has not been pushed to since."""
    pushed = str(raw.get("pushed_at") or "")
    if cache is not None:
        stored = cache.get("github", full_name, pushed)
        if stored is not None:
            try:
                return PushData.from_dict(stored)
            except (KeyError, TypeError, ValueError):
                pass  # an entry we cannot read is a miss
    fresh = _fetch_push_data(raw, full_name, headers)
    if cache is not None:
        cache.put("github", full_name, pushed, fresh.to_dict())
    return fresh


def _to_repo_info(
    raw: dict[str, Any], headers: dict[str, str], cache: RepoCache | None = None
) -> RepoInfo:
    full_name = raw.get("full_name") or f"{(raw.get('owner') or {}).get('login', '')}/{raw.get('name', '')}"
    push = _push_data(raw, full_name, headers, cache)
    files, dirs = push.files, push.dirs
    has_site = bool(raw.get("has_pages"))
    activity = _activity(full_name, raw.get("default_branch") or "", has_site, headers)
    # Skip the request when GitHub already says there is nothing open.
    issue_titles = _issue_titles(full_name, headers) if raw.get("open_issues_count") else []
    branch = raw.get("default_branch") or ""
    rules = _branch_rules(full_name, branch, headers)
    # Same meaning of "protected" as the classic check: no force push, no deletion.
    guarded = {"deletion", "non_fast_forward"} <= rules
    # PyPI and the latest release can change without a push, so they are looked up every run. Private
    # repos are skipped: asking an outside service about a private project's name would reveal it.
    private = (raw.get("visibility") or ("private" if raw.get("private") else "public")) == "private"
    pypi = PypiInfo()
    release = ""
    if push.pyproject_name and not private:
        pypi = lookup_pypi(push.pyproject_name, full_name, _pypi_fetch)
    if not private:
        # Every public repo, not only packages: apps are versioned through releases too, and the card
        # shows the version. One extra request per public repo (speed cost: roughly 1 s each, run live).
        release = _latest_release(full_name, headers)
    return RepoInfo(
        pyproject_problem=push.pyproject_problem,
        package_name=push.pyproject_name,
        package_version=push.pyproject_version,
        pypi_status=pypi.status,
        pypi_version=pypi.version,
        pypi_url=pypi.url,
        latest_release=release,
        locked="update" in rules,
        handoff_done=push.handoff_done,
        owner=(raw.get("owner") or {}).get("login", ""),
        name=raw.get("name", ""),
        full_name=full_name,
        description=raw.get("description") or "",
        visibility=raw.get("visibility") or ("private" if raw.get("private") else "public"),
        is_fork=bool(raw.get("fork")),
        archived=bool(raw.get("archived")),
        license=push.license,
        has_readme=any(f.startswith("readme") for f in files),
        has_claude_md="claude.md" in files,
        has_src_layout="src" in dirs,
        has_tests_dir="tests" in dirs or "test" in dirs,
        has_gitignore=".gitignore" in files,
        has_ci_config=".github" in dirs,
        has_pyproject="pyproject.toml" in files,
        branch_protected=True if guarded else _branch_protection(full_name, branch, headers),
        contributors=push.contributors,
        topics=list(raw.get("topics") or []),
        language=raw.get("language") or "",
        stars=int(raw.get("stargazers_count") or 0),
        forks=int(raw.get("forks_count") or 0),
        open_issues=int(raw.get("open_issues_count") or 0),
        default_branch=raw.get("default_branch") or "",
        created=_date(raw.get("created_at")),
        updated=_date(raw.get("updated_at")),
        pushed=_date(raw.get("pushed_at")),
        url=raw.get("html_url") or "",
        branches=activity.branches,
        stray_branches=activity.stray_branches,
        open_prs=activity.open_prs,
        jobs=activity.jobs,
        job_problems=activity.job_problems,
        has_site=has_site,
        # A Pages site, else the "Website" address set in the repo's GitHub settings (an app hosted elsewhere).
        site_url=activity.site_url or _homepage(raw),
        image=push.image,
        social_preview=push.social_preview,
        has_agents_md=bool({"agents.md", "gemini.md"} & files),
        has_changelog=any(f.startswith("changelog") for f in files),
        has_handoff="handoff.md" in files,
        ai_tools=list(push.ai_tools),
        pull_titles=activity.pull_titles,
        issue_titles=issue_titles,
        clones=activity.clones,
        clones_unique=activity.clones_unique,
        views=activity.views,
        views_unique=activity.views_unique,
        downloads=activity.downloads,
    )


def fetch_repos(
    *,
    token: str | None,
    owner: str | None = None,
    progress: Callable[[str], None] | None = None,
    cache: RepoCache | None = None,
    public_only: bool = False,
    also_show: frozenset[str] = frozenset(),
) -> list[RepoInfo]:
    """Fetch every repo the token can see (or ``owner``'s public repos).

    ``public_only`` drops private repos from the list *before* anything is looked up or printed, so a
    private repo's name never reaches the progress output or the page (used for the public demo).
    ``also_show`` (lowercase ``owner/name``) names private repos to keep anyway, on purpose.

    ``cache`` (optional) skips re-fetching the push-derived facts of repos
    that have not been pushed to since the last run; see ``cache.py``.

    ``owner`` None -> the token owner's repos, including orgs they belong to
    (GitHub's ``affiliation=owner,collaborator,organization_member`` covers
    both personal and org repos in one call, so no separate per-org fetch is
    needed).
    """
    headers = _headers(token)
    if not token and not owner:
        raise ApiError("no token available -- set GITHUB_TOKEN or run `gh auth login`")

    say = progress or (lambda _msg: None)
    raws = _paginate(_list_url(owner), headers)
    if public_only:
        raws = [
            x
            for x in raws
            if (x.get("visibility") or ("private" if x.get("private") else "public")) == "public"
            or str(x.get("full_name", "")).lower() in also_show
        ]
    records: list[RepoInfo] = []
    for raw in raws:
        name = raw.get("full_name") or raw.get("name", "?")
        say(f"  {name}")
        records.append(_to_repo_info(raw, headers, cache))
    return records
