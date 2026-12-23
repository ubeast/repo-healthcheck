"""On-disk cache for the per-repo facts that only change when someone pushes.

Why this exists: every run asks GitHub several questions per repo, and most
answers (what files are at the root, who contributed, what the repo's picture
is, ...) cannot change unless the repo receives a push. Re-asking every run is
slow and spends the hourly API quota (5000/hr) for nothing.

What is deliberately **not** cached: anything that changes without a push --
open pull requests, branches, job results, branch protection and rulesets,
issues. A stale copy of those would show a merged PR as open, which is worse
than being slow. Those are always fetched fresh (see ``github_api``).

Safety nets, so a stale entry can never hide a change for long:

* An entry is only used if the repo's ``pushed_at`` is identical to the one
  stored with it. Any new push invalidates it automatically.
* Entries older than ``DEFAULT_MAX_AGE_SECONDS`` are ignored even without a
  push, because a few cached facts (the picture uploaded in repo settings)
  can change without one.
* ``--refresh-cache`` ignores every entry for one run; ``--no-cache`` neither
  reads nor writes.

The cache is a convenience, never a requirement: a missing, unreadable or
corrupt file is simply a miss, and a failed write is ignored.

Privacy: entries for private repos hold file names and pictures, so they are
written outside any project folder (under the user's cache directory), with
owner-only permissions.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

__all__ = ["RepoCache", "default_cache_dir", "DEFAULT_MAX_AGE_SECONDS"]

# Bump when the shape of a stored entry changes, so old files are ignored
# instead of misread.
SCHEMA_VERSION = 3  # 3: PushData gained pyproject_*; 2: social_preview

# One day: long enough that several runs in a working session are fast, short
# enough that a change GitHub does not report as a push shows up by tomorrow.
DEFAULT_MAX_AGE_SECONDS = 24 * 60 * 60

# Folder name under the user's cache directory.
APP_DIR_NAME = "repo-healthcheck"

# Characters that are safe in a file name on every platform.
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def default_cache_dir() -> Path:
    """``$XDG_CACHE_HOME/repo-healthcheck``, else ``~/.cache/repo-healthcheck``."""
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / APP_DIR_NAME


class RepoCache:
    """Read and write one JSON file per repo, keyed by its last-push time.

    ``enabled=False`` makes every call a no-op (``--no-cache``).
    ``refresh=True`` never reads but still writes, so a forced refresh also
    repairs the cache (``--refresh-cache``).
    """

    def __init__(
        self,
        directory: Path | None = None,
        *,
        enabled: bool = True,
        refresh: bool = False,
        max_age: float = DEFAULT_MAX_AGE_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.directory = directory if directory is not None else default_cache_dir()
        self.enabled = enabled
        self.refresh = refresh
        self.max_age = max_age
        self._clock = clock
        self.hits = 0
        self.misses = 0

    def _path(self, platform: str, full_name: str) -> Path:
        return self.directory / f"{platform}__{_UNSAFE.sub('_', full_name)}.json"

    def get(self, platform: str, full_name: str, pushed: str) -> dict[str, Any] | None:
        """The stored data for this repo at this ``pushed`` time, or ``None``."""
        if not self.enabled or self.refresh or not pushed:
            self.misses += 1
            return None
        try:
            entry = json.loads(self._path(platform, full_name).read_text(encoding="utf-8"))
            fresh = self._clock() - float(entry["saved"]) <= self.max_age
            if entry["version"] == SCHEMA_VERSION and entry["pushed"] == pushed and fresh:
                data = entry["data"]
                if isinstance(data, dict):
                    self.hits += 1
                    return data
        except (OSError, ValueError, KeyError, TypeError):
            pass  # missing, unreadable or corrupt: just a miss
        self.misses += 1
        return None

    def put(self, platform: str, full_name: str, pushed: str, data: dict[str, Any]) -> None:
        """Store ``data``; silently give up if the disk refuses."""
        if not self.enabled or not pushed:
            return
        entry = {"version": SCHEMA_VERSION, "pushed": pushed, "saved": self._clock(), "data": data}
        tmp_name = ""
        try:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            # Write then rename, so a crash mid-write never leaves a half file.
            with tempfile.NamedTemporaryFile(
                "w", encoding="utf-8", dir=self.directory, suffix=".tmp", delete=False
            ) as handle:
                tmp_name = handle.name
                json.dump(entry, handle)
            Path(tmp_name).chmod(0o600)
            Path(tmp_name).replace(self._path(platform, full_name))
        except (OSError, TypeError, ValueError):
            if tmp_name:
                Path(tmp_name).unlink(missing_ok=True)
