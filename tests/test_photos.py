import asyncio
from datetime import timedelta
from io import BytesIO

from PIL import Image
from sqlalchemy import update

from app.database import SessionLocal
from app.models import GiftPhoto, utcnow
from app.services import photos


def _image_bytes(fmt="PNG", size=(2400, 1200), color=(255, 0, 0, 128), exif=False) -> bytes:
    img = Image.new("RGBA" if fmt == "PNG" else "RGB", size, color if fmt == "PNG" else color[:3])
    out = BytesIO()
    if exif:
        ex = Image.Exif()
        ex[0x0110] = "Secret Phone"  # camera model
        img.save(out, fmt, exif=ex)
    else:
        img.save(out, fmt)
    return out.getvalue()


def _upload(client, data: bytes, name="pic.png", ctype="image/png"):
    return client.post("/api/photos", files={"file": (name, data, ctype)})


def test_config_reports_photos(client):
    cfg = client.get("/api/config").json()
    assert cfg["photos_enabled"] is True and cfg["max_photos"] == 3


def test_upload_is_shrunk_and_cleaned(client, fake_storage):
    r = _upload(client, _image_bytes("JPEG", exif=True), "p.jpg", "image/jpeg")
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["width"], body["height"]) == (1600, 800)
    assert body["url"].startswith("https://storage.test/")
    stored = Image.open(BytesIO(next(iter(fake_storage.files.values()))))
    assert stored.format == "JPEG" and not stored.getexif()  # location / camera data gone


def test_transparent_png_becomes_jpeg(client, fake_storage):
    assert _upload(client, _image_bytes("PNG", size=(300, 300))).status_code == 201
    assert Image.open(BytesIO(next(iter(fake_storage.files.values())))).mode == "RGB"


def test_non_images_are_rejected(client):
    r = _upload(client, b"<html>not a photo</html>", "x.png", "image/png")
    assert r.status_code == 422
    assert "photo" in r.json()["detail"]


def _gift(thali_body, photo_ids):
    return {**thali_body, "thali": {**thali_body["thali"], "photos": photo_ids}}


def test_paid_gift_shows_its_photos(client, fake_cashfree, thali_body, sent_emails):
    ids = [_upload(client, _image_bytes(size=(200, 200))).json()["id"] for _ in range(2)]
    order = client.post("/api/thalis/checkout", json=_gift(thali_body, ids)).json()
    fake_cashfree.order_states[order["order_id"]] = "PAID"
    thali_id = client.post("/api/thalis/verify", json={"order_id": order["order_id"]}).json()["thali_id"]

    data = client.get(f"/api/thalis/{thali_id}").json()
    assert data["thali"]["photos"] == ids
    assert len(data["photo_urls"]) == 2 and all(u.startswith("https://storage.test/") for u in data["photo_urls"])


def test_unknown_or_too_many_photos_are_refused(client, thali_body):
    r = client.post("/api/thalis/checkout", json=_gift(thali_body, ["doesNotExist123"]))
    assert r.status_code == 422 and "expired" in r.json()["detail"]
    ids = [_upload(client, _image_bytes(size=(100, 100))).json()["id"] for _ in range(4)]
    r = client.post("/api/thalis/checkout", json=_gift(thali_body, ids))
    assert r.status_code == 422 and "up to 3" in r.json()["detail"]


def test_sweep_deletes_only_unpaid_old_photos(client, fake_cashfree, thali_body, fake_storage, sent_emails):
    kept = _upload(client, _image_bytes(size=(100, 100))).json()["id"]
    orphan = _upload(client, _image_bytes(size=(100, 100))).json()["id"]
    fresh = _upload(client, _image_bytes(size=(100, 100))).json()["id"]
    order = client.post("/api/thalis/checkout", json=_gift(thali_body, [kept])).json()
    fake_cashfree.order_states[order["order_id"]] = "PAID"
    client.post("/api/thalis/verify", json={"order_id": order["order_id"]})

    async def run():
        async with SessionLocal() as s:
            old = utcnow() - timedelta(days=2)
            await s.execute(update(GiftPhoto).where(GiftPhoto.id.in_([kept, orphan])).values(created_at=old))
            await s.commit()
            await photos.sweep_orphans(s, fake_storage)
            return set(await s.scalars(__import__("sqlalchemy").select(GiftPhoto.id).where(GiftPhoto.id.in_([kept, orphan, fresh]))))

    remaining = asyncio.run(run())
    assert remaining == {kept, fresh}
    assert not any(orphan in p for p in fake_storage.files)


def test_photos_cost_one_flat_fee(client, thali_body):
    from decimal import Decimal

    plain = client.post("/api/thalis/checkout", json=thali_body).json()
    ids = [_upload(client, _image_bytes(size=(200, 200))).json()["id"] for _ in range(3)]
    with_photos = client.post("/api/thalis/checkout", json=_gift(thali_body, ids)).json()
    # ₹10 for the photos, the same for 3 as it would be for 1
    assert Decimal(with_photos["items_total"]) - Decimal(plain["items_total"]) == 10
    assert Decimal(with_photos["amount"]) - Decimal(plain["amount"]) == 10
    assert client.get("/api/config").json()["item_prices"]["photos"] == 10


def test_bill_has_one_photos_line():
    from app.pricing import bill_lines

    lines = bill_lines({"items": ["dry-fruits"], "styles": {}, "photos": ["a" * 12, "b" * 12]})
    assert [(line.key, line.name, line.price_paise) for line in lines] == [
        ("dry-fruits", "Dry Fruits", 1000), ("photos", "Photos (2)", 1000),
    ]
