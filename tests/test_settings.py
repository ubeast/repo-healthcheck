"""Tests for settings: written-down check exceptions and repo kinds."""

from __future__ import annotations

from pathlib import Path

import pytest

from repo_healthcheck import settings


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "waivers.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_repo_check_and_reason(tmp_path: Path) -> None:
    path = _write(tmp_path, '[[waive]]\nrepo = "Me/Site"\ncheck = "ci"\nreason = "finished"\n')
    assert settings.load_settings(path).waived == {"me/site": {"ci": "finished"}}  # repo names compare lowercase


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ('[[waive]]\nrepo = "me/x"\ncheck = "nope"\nreason = "r"\n', "unknown check"),
        ('[[waive]]\nrepo = "me/x"\ncheck = "ci"\n', "needs a reason"),
        ('[[waive]]\nrepo = "x"\ncheck = "ci"\nreason = "r"\n', "owner/name"),
        ('[[kind]]\nrepo = "me/x"\nkind = "toaster"\n', "must be one of"),
        ("[[waive", "not valid TOML"),
    ],
)
def test_mistakes_are_named(tmp_path: Path, body: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        settings.load_settings(_write(tmp_path, body))


def test_kinds_load(tmp_path: Path) -> None:
    path = _write(tmp_path, '[[kind]]\nrepo = "Me/Game"\nkind = "app"\n')
    assert settings.load_settings(path).kinds == {"me/game": "app"}


def test_reviewed_dates_and_done_items_load(tmp_path: Path) -> None:
    path = _write(
        tmp_path,
        '[[reviewed]]\nrepo = "Me/Site"\ndate = "2026-12-10"\n\n[done]\nrequire = ["fixes", "readme"]\n',
    )
    loaded = settings.load_settings(path)
    assert loaded.reviewed == {"me/site": "2026-12-10"} and loaded.done_items == ("fixes", "readme")


def test_bad_review_date_and_unknown_done_item_are_named(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="YYYY-MM-DD"):
        settings.load_settings(_write(tmp_path, '[[reviewed]]\nrepo = "me/x"\ndate = "yesterday"\n'))
    with pytest.raises(ValueError, match="unknown items"):
        settings.load_settings(_write(tmp_path, '[done]\nrequire = ["magic"]\n'))


def test_finished_marks_load_and_need_a_reason(tmp_path: Path) -> None:
    ok = settings.load_settings(_write(tmp_path, '[[finished]]\nrepo = "Me/Site"\nreason = "done"\n'))
    assert ok.finished == {"me/site": "done"}
    with pytest.raises(ValueError, match="reason"):
        settings.load_settings(_write(tmp_path, '[[finished]]\nrepo = "me/x"\n'))
