"""Decide from a project's HANDOFF.md whether its owner says it is finished."""

from __future__ import annotations

import re

_HEADING = re.compile(r"^##+\s+(next\b|what to do next\b|still to do\b)", re.IGNORECASE)
_LIST_ITEM = re.compile(r"^(?:[-*+]|\d+[.)])\s+")
# Only a bare statement counts: "None decided, candidates: ..." still has work in it.
_DONE = re.compile(r"^((none|nothing)( planned| left)?\s*([.:;(]|$)|finished\b)", re.IGNORECASE)


def says_finished(text: str) -> bool:
    """True if the "Next steps" section starts with "None", "Nothing planned" or "Finished"."""
    inside = False
    for raw in text.splitlines():
        if raw.startswith("#"):
            if inside:
                break
            inside = bool(_HEADING.match(raw))
        elif inside and raw.strip():
            first = _LIST_ITEM.sub("", raw.strip()).replace("*", "").replace("`", "")
            return bool(_DONE.match(first))
    return False
