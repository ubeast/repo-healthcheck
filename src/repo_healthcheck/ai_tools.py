"""Which AI coding assistants have worked on a repo, judged from its commits.

GitHub's contributor list does not include co-authors, which is how these tools
usually appear, so commit authors and messages are read instead.
"""

from __future__ import annotations

import re
from typing import Any

__all__ = ["detect"]

# Only signatures the tools themselves write (author or committer, a
# Co-Authored-By trailer, a "Generated with" line). A commit that merely talks
# about a tool does not count.
_SIGNERS = {
    "Claude": r"claude|anthropic",
    "Gemini": r"gemini",
    "Antigravity": r"antigravity",
    "Codex": r"codex",
    "Jules": r"google-labs-jules",
    "Cursor": r"cursor ?agent",
}


def _signatures(commit: dict[str, Any]) -> str:
    details = commit.get("commit") or {}
    people = [details.get("author") or {}, details.get("committer") or {}]
    lines = [f"{p.get('name', '')} {p.get('email', '')}" for p in people]
    lines += [(commit.get(role) or {}).get("login", "") for role in ("author", "committer")]
    lines += [
        line for line in str(details.get("message") or "").splitlines()
        if line.lower().startswith("co-authored-by:") or "generated with" in line.lower()
    ]
    # Addresses at anthropic.com count; a person merely named Claude is not told apart.
    return "\n".join(lines).lower()


def detect(commits: list[dict[str, Any]]) -> list[str]:
    """Return the names of the assistants that signed any of ``commits``."""
    signed = "\n".join(_signatures(c) for c in commits)
    return [name for name, pattern in _SIGNERS.items() if re.search(pattern, signed)]
