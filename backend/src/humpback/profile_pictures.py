"""Profile pictures: one square picture a person, kept under the data folder: a PNG when parts
of it are see-through, else a JPEG."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageOps

from humpback.artwork.images import open_image, to_jpeg, to_png

SIDE = 512
MAX_UPLOAD = 15 * 1024 * 1024


KINDS = {".png": "image/png", ".jpg": "image/jpeg"}


def _file(data_dir: Path, user_id: int, kind: str) -> Path:
    return data_dir / "profile-pictures" / f"{user_id}{kind}"


def path(data_dir: Path, user_id: int) -> Path | None:
    """The person's picture, if they have one (`KINDS` has its type)."""
    files = (_file(data_dir, user_id, kind) for kind in KINDS)
    return next((file for file in files if file.is_file()), None)


def url(user_id: int, version: str) -> str:
    """Where the app finds the picture; the version makes a changed one a new address."""
    return f"/api/auth/users/{user_id}/picture?v={version}"


def keep(data_dir: Path, user_id: int, data: bytes) -> str:
    """Keep untrusted image bytes as the person's picture (the middle of it, square);
    gives the picture's version. Raises ImageError for anything that isn't an image."""
    img = ImageOps.exif_transpose(open_image(data))
    img = img.convert("RGBA" if img.has_transparency_data else "RGB")
    side = min(img.size)
    img = ImageOps.fit(img, (min(side, SIDE),) * 2, Image.Resampling.LANCZOS)
    # (Many pictures could be see-through, but aren't anywhere.)
    clear = img.mode == "RGBA" and min(img.getchannel("A").tobytes()) < 255
    kept = to_png(img) if clear else to_jpeg(img, quality=88)
    file = _file(data_dir, user_id, ".png" if clear else ".jpg")
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(kept)
    tmp.replace(file)
    _file(data_dir, user_id, ".jpg" if clear else ".png").unlink(missing_ok=True)
    return hashlib.sha1(kept, usedforsecurity=False).hexdigest()[:10]


def remove(data_dir: Path, user_id: int) -> None:
    for kind in KINDS:
        _file(data_dir, user_id, kind).unlink(missing_ok=True)
