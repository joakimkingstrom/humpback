"""Profile pictures: one square JPEG a person, kept under the data folder."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageOps

from humpback.artwork.images import open_image, to_jpeg

SIDE = 512
MAX_UPLOAD = 15 * 1024 * 1024


def path(data_dir: Path, user_id: int) -> Path:
    return data_dir / "profile-pictures" / f"{user_id}.jpg"


def url(user_id: int, version: str) -> str:
    """Where the app finds the picture; the version makes a changed one a new address."""
    return f"/api/auth/users/{user_id}/picture?v={version}"


def keep(data_dir: Path, user_id: int, data: bytes) -> str:
    """Keep untrusted image bytes as the person's picture (the middle of it, square);
    gives the picture's version. Raises ImageError for anything that isn't an image."""
    img = ImageOps.exif_transpose(open_image(data))
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        flat = Image.new("RGB", img.size, (255, 255, 255))
        flat.paste(img, (0, 0), img)
        img = flat
    side = min(img.size)
    img = ImageOps.fit(img, (min(side, SIDE),) * 2, Image.Resampling.LANCZOS)
    jpeg = to_jpeg(img, quality=88)
    file = path(data_dir, user_id)
    file.parent.mkdir(parents=True, exist_ok=True)
    tmp = file.with_suffix(".tmp")
    tmp.write_bytes(jpeg)
    tmp.replace(file)
    return hashlib.sha1(jpeg, usedforsecurity=False).hexdigest()[:10]


def remove(data_dir: Path, user_id: int) -> None:
    path(data_dir, user_id).unlink(missing_ok=True)
