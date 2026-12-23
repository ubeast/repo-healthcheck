from __future__ import annotations

import pytest

from repo_healthcheck.handoff import says_finished


@pytest.mark.parametrize(
    ("step", "expected"),
    [("1. Nothing planned.", True), ("- None planned.", True), ("Finished.", True),
     ("None decided. Candidates: a favicon", False), ("1. Fix the login page", False)],
)
def test_next_steps_decide(step: str, expected: bool) -> None:
    assert says_finished(f"# x\n\n## Next steps (in order)\n{step}\n\n## Other\n") is expected


def test_no_next_steps_section_is_not_finished() -> None:
    assert says_finished("# x\nNothing planned.\n") is False
