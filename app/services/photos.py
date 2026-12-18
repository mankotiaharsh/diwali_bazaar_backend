"""Sender photos: shrink and clean them, store them privately, attach them to paid gifts, sweep up the rest."""

import asyncio
import logging
import secrets
import time
from collections import defaultdict, deque
from datetime import timedelta
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import GiftPhoto, utcnow
from app.services.storage import StorageError, SupabaseStorage

logger = logging.getLogger(__name__)

MAX_SIDE = 1600  # px; plenty for a phone screen
JPEG_QUALITY = 85
ORPHAN_AFTER = timedelta(hours=24)
ALLOWED_FORMATS = {"JPEG", "MPO", "PNG", "WEBP", "GIF"}

# Refuse "decompression bombs": tiny files that expand into enormous images.
Image.MAX_IMAGE_PIXELS = 60_000_000


class InvalidImage(ValueError):
    pass


def process_image(raw: bytes) -> tuple[bytes, int, int]:
    """
    Turn an upload into a clean JPEG: checked to really be an image, rotated upright, shrunk,
    and re-encoded so EXIF data (GPS location, camera details) is dropped.
    """
    try:
        with Image.open(BytesIO(raw)) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in ALLOWED_FORMATS:
            raise InvalidImage("Only JPEG, PNG, WebP or GIF photos are supported.")
        with Image.open(BytesIO(raw)) as img:
            img.seek(0)  # first frame of an animation
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                background = Image.new("RGB", img.size, (255, 255, 255))
                background.paste(img, mask=img.getchannel("A"))
                img = background
            elif img.mode != "RGB":
                img = img.convert("RGB")
            img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
            out = BytesIO()
            img.save(out, "JPEG", quality=JPEG_QUALITY, optimize=True, progressive=True)
            return out.getvalue(), img.width, img.height
    except InvalidImage:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError) as exc:
        raise InvalidImage("That file isn't a photo we can use. Try a JPEG or PNG.") from exc


class RateLimiter:
    """In-memory sliding window per key. Good enough for one server process."""

    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str, limit: int, window: float = 3600.0) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= limit:
            return False
        hits.append(now)
        return True


upload_limiter = RateLimiter()


async def save_photo(session: AsyncSession, storage: SupabaseStorage, raw: bytes) -> tuple[GiftPhoto, str | None]:
    data, width, height = await asyncio.to_thread(process_image, raw)
    photo_id = secrets.token_urlsafe(12)  # 16 URL-safe characters
    path = f"{utcnow():%Y/%m}/{photo_id}.jpg"
    await storage.upload(path, data, "image/jpeg")
    photo = GiftPhoto(id=photo_id, storage_path=path, size_bytes=len(data), width=width, height=height)
    session.add(photo)
    await session.commit()
    urls = await storage.signed_urls([path])
    return photo, urls.get(path)


async def missing_photos(session: AsyncSession, ids: list[str]) -> list[str]:
    """Ids that don't exist (never uploaded, or swept up after a day unpaid)."""
    if not ids:
        return []
    found = set(await session.scalars(select(GiftPhoto.id).where(GiftPhoto.id.in_(ids))))
    return [i for i in ids if i not in found]


async def attach_photos(session: AsyncSession, ids: list[str], thali_id: int) -> None:
    if ids:
        await session.execute(update(GiftPhoto).where(GiftPhoto.id.in_(ids)).values(thali_id=thali_id))


async def photo_urls(session: AsyncSession, storage: SupabaseStorage, ids: list[str]) -> list[str]:
    """Signed links in the order the sender added the photos. Never breaks the page: problems give fewer photos."""
    if not ids:
        return []
    rows = {p.id: p for p in await session.scalars(select(GiftPhoto).where(GiftPhoto.id.in_(ids)))}
    paths = [rows[i].storage_path for i in ids if i in rows]
    try:
        signed = await storage.signed_urls(paths)
    except StorageError as exc:
        logger.error("Could not sign photo links: %s", exc)
        return []
    return [signed[p] for p in paths if p in signed]


async def sweep_orphans(session: AsyncSession, storage: SupabaseStorage) -> int:
    """Delete photos that were uploaded but never became part of a paid gift."""
    cutoff = utcnow() - ORPHAN_AFTER
    orphans = list(
        await session.scalars(select(GiftPhoto).where(GiftPhoto.thali_id.is_(None), GiftPhoto.created_at < cutoff).limit(500))
    )
    if not orphans:
        return 0
    await storage.remove([p.storage_path for p in orphans])
    await session.execute(delete(GiftPhoto).where(GiftPhoto.id.in_([p.id for p in orphans])))
    await session.commit()
    logger.info("Swept %s unused photos", len(orphans))
    return len(orphans)
