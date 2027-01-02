"""v2.119.0 (Boss, 2 Jan 2027 — "the CRM is getting heavy on phones"): small copies of pictures for previews.

Payment screenshots, design proofs and final copies used to load at full size (often 1–3 MB, designs even more) just to
show a small preview. This makes a smaller copy once, keeps it under storage/thumbs/, and serves that instead; the full
picture still loads when someone taps to zoom. Only photos (JPEG / PNG / WebP / GIF) are made smaller — PDFs and other
files are served as they are. If anything goes wrong the original is served, so nothing can break."""
from __future__ import annotations

import logging
import os
import secrets
from pathlib import Path

from app.core.config import get_settings

logger = logging.getLogger("coreteam360.thumbs")

SIZES = (240, 480, 960, 1600)  # allowed longest sides (px)
RASTER = ("image/jpeg", "image/png", "image/webp", "image/gif", "image/jpg", "image/pjpeg")
SMALL_ENOUGH = 350 * 1024  # a picture already this small and not bigger than asked is served as it is


def pick_size(w: int | None) -> int | None:
    if not w or w <= 0:
        return None
    for s in SIZES:
        if w <= s:
            return s
    return SIZES[-1]


def _dir() -> Path:
    p = get_settings().storage_dir / "thumbs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def thumb(src: Path, key: str, content_type: str | None, w: int | None) -> tuple[Path, str] | None:
    """(path, content type) of a smaller copy, or None to serve the original."""
    size = pick_size(w)
    ct = (content_type or "").lower()
    if size is None or ct not in RASTER or not src.is_file():
        return None
    out = _dir() / f"{key}_{size}.jpg"
    try:
        st = src.stat()
        if out.is_file() and out.stat().st_mtime >= st.st_mtime:
            return out, "image/jpeg"
        from PIL import Image, ImageOps

        with Image.open(src) as im:
            if max(im.size) <= size and st.st_size <= SMALL_ENOUGH:
                return None  # already small: no need for a copy
            if im.width * im.height > 120_000_000:
                return None  # absurdly large: leave it alone
            im.draft("RGB", (size, size))  # JPEG: decode at a smaller scale (much faster, less memory)
            im = ImageOps.exif_transpose(im)
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                bg = Image.new("RGB", im.size, (255, 255, 255))
                bg.paste(im, mask=im.split()[-1])
                im = bg
            else:
                im = im.convert("RGB")
            im.thumbnail((size, size), Image.Resampling.LANCZOS)
            tmp = out.with_name(f".{out.name}.{secrets.token_hex(4)}")
            im.save(tmp, format="JPEG", quality=82, optimize=True, progressive=True)
        os.replace(tmp, out)
        return out, "image/jpeg"
    except Exception:  # noqa: BLE001 — any trouble: the original is served
        logger.exception("Couldn't make a small copy of %s", key)
        return None


def forget(key: str) -> None:
    """Remove the small copies of a file (when the file is deleted)."""
    try:
        for p in _dir().glob(f"{key}_*.jpg"):
            p.unlink(missing_ok=True)
    except OSError:
        pass
