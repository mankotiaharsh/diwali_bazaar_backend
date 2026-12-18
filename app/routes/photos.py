import logging

from fastapi import APIRouter, HTTPException, Request, UploadFile

from app.deps import SessionDep, SettingsDep, StorageDep
from app.schemas import UploadedPhoto
from app.services import photos
from app.services.storage import StorageError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Photos"])


def _client_ip(request: Request) -> str:
    # Behind a proxy (Render, Railway…) the visitor's address is the first X-Forwarded-For entry.
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "unknown")


@router.post("/photos", response_model=UploadedPhoto, status_code=201)
async def upload_photo(file: UploadFile, request: Request, session: SessionDep, storage: StorageDep, settings: SettingsDep):
    """Upload one photo for a gift. It is shrunk and stripped of location data, then stored privately."""
    if not settings.photos_enabled:
        raise HTTPException(status_code=503, detail="Photo uploads aren't available right now.")
    if not photos.upload_limiter.allow(_client_ip(request), settings.photo_uploads_per_hour):
        raise HTTPException(status_code=429, detail="That's a lot of photos! Please wait a while and try again.")

    limit = settings.photo_max_mb * 1024 * 1024
    raw = await file.read(limit + 1)
    if len(raw) > limit:
        raise HTTPException(status_code=413, detail=f"That photo is too big. The limit is {settings.photo_max_mb} MB.")
    if not raw:
        raise HTTPException(status_code=422, detail="That file is empty.")

    try:
        photo, url = await photos.save_photo(session, storage, raw)
    except photos.InvalidImage as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except StorageError as exc:
        logger.error("Photo upload failed: %s", exc)
        raise HTTPException(status_code=502, detail="Couldn't save your photo. Please try again.") from exc
    return UploadedPhoto(id=photo.id, url=url, width=photo.width, height=photo.height)
