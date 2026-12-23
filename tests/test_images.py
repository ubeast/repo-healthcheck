from __future__ import annotations

from pathlib import Path

from repo_healthcheck import images


def test_pick_image_prefers_the_social_preview_and_skips_the_rest() -> None:
    files = [
        ("docs/images/masthead.png", 10),
        ("docs/social-preview.gif", 10),
        ("attic/cover.png", 10),
        ("screenshot.png", 10),
    ]
    assert images.pick_image(files) == "docs/social-preview.gif"


def test_pick_image_skips_huge_files() -> None:
    assert images.pick_image([("cover.png", images.MAX_BYTES + 1)]) == ""


def test_local_image_is_embedded(tmp_path: Path) -> None:
    (tmp_path / "widget.png").write_bytes(b"x")
    assert images.local_image(tmp_path, "widget") == "data:image/png;base64,eA=="
    assert images.local_image(tmp_path, "other") == ""
