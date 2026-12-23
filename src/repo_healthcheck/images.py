"""Which file is a repo's picture, and how it is packed into the dashboard."""

from __future__ import annotations

import base64
from pathlib import Path, PurePosixPath

__all__ = ["pick_image", "data_uri", "local_image", "MAX_BYTES", "TYPES"]

# File names (without the extension) that mean "this is the repo's picture",
# best first. Screenshots and icons are not guessed at: a wrong picture is
# worse than none.
NAMES = ("social-preview", "social_preview", "card-image", "cover", "banner", "masthead", "hero")
# Where to look; retired folders and vendored code are never searched.
FOLDERS = ("", "docs", "docs/images", "images", "assets", ".github")
TYPES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif", ".webp": "webp"}
# Larger pictures are skipped so the report stays quick to open (36 repos at
# this limit is about 145 MB at the very worst; typical pictures are far smaller).
MAX_BYTES = 3_000_000


def pick_image(files: list[tuple[str, int]]) -> str:
    """Return the best picture path among ``(path, size)`` pairs, or ``""``."""
    ranked: list[tuple[int, int, str]] = []
    for name, size in files:
        path = PurePosixPath(name)
        folder = "" if path.parent == PurePosixPath(".") else path.parent.as_posix().lower()
        stem = path.stem.lower()
        if path.suffix.lower() in TYPES and stem in NAMES and folder in FOLDERS and size <= MAX_BYTES:
            ranked.append((NAMES.index(stem), FOLDERS.index(folder), name))
    return min(ranked)[2] if ranked else ""


def data_uri(name: str, content: bytes) -> str:
    """Embed picture bytes, so private repos' pictures show without signing in."""
    kind = TYPES[PurePosixPath(name).suffix.lower()]
    return f"data:image/{kind};base64,{base64.b64encode(content).decode('ascii')}"


def local_image(folder: Path, repo_name: str) -> str:
    """A picture you supply yourself as ``<folder>/<repo name>.<type>``, or ``""``."""
    for suffix in TYPES:
        path = folder / f"{repo_name}{suffix}"
        if path.is_file() and path.stat().st_size <= MAX_BYTES:
            return data_uri(path.name, path.read_bytes())
    return ""
