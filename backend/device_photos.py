
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, UploadFile, HTTPException
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError

from db import get_connection


router = APIRouter(tags=["Device Photos"])

IMAGE_DIR = Path(__file__).resolve().parent / "device_images"
IMAGE_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 8 * 1024 * 1024
MAX_PIXELS = 20_000_000

Image.MAX_IMAGE_PIXELS = MAX_PIXELS


@router.post("/devices/{device_id}/image")
async def upload_device_image(
    device_id: int,
    file: UploadFile = File(...)
):
    if device_id < 1:
        raise HTTPException(422, "Invalid device ID")

    contents = await file.read(MAX_FILE_SIZE + 1)
    await file.close()

    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Image must be smaller than 8MB"
        )

    filename = f"{uuid4().hex}.jpg"
    image_file = IMAGE_DIR / filename

    try:
        with Image.open(BytesIO(contents)) as original:
            if original.format not in {"JPEG", "PNG", "WEBP"}:
                raise HTTPException(
                    status_code=415,
                    detail="Upload a JPG, PNG or WebP image"
                )

            if original.width * original.height > MAX_PIXELS:
                raise HTTPException(
                    status_code=413,
                    detail="Image dimensions are too large"
                )

            image = ImageOps.exif_transpose(original)
            image.thumbnail((1600, 1600))

            # Convert transparent images to a white background
            rgba = image.convert("RGBA")
            clean_image = Image.new("RGB", rgba.size, "white")
            clean_image.paste(
                rgba,
                mask=rgba.getchannel("A")
            )

            # Save without original EXIF metadata
            clean_image.save(
                image_file,
                format="JPEG",
                quality=85,
                optimize=True
            )

    except (UnidentifiedImageError, OSError, ValueError,
            Image.DecompressionBombError):
        raise HTTPException(
            status_code=415,
            detail="Could not process this image"
        )

    # Link the saved photo to the device in PostgreSQL
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    UPDATE devices
                    SET image_path = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE device_id = %s
                    RETURNING device_id
                    """,
                    (f"device_images/{filename}", device_id)
                )

                if cur.fetchone() is None:
                    raise HTTPException(
                        status_code=404,
                        detail="Device not found"
                    )

    except Exception:
        image_file.unlink(missing_ok=True)
        raise

    return {
        "message": "Device photo uploaded successfully",
        "device_id": device_id,
        "image_url": f"/devices/{device_id}/image"
    }


@router.get("/devices/{device_id}/image")
def get_device_image(device_id: int):
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT image_path
                FROM devices
                WHERE device_id = %s
                """,
                (device_id,)
            )
            result = cur.fetchone()

    if not result or not result[0]:
        raise HTTPException(
            status_code=404,
            detail="Device photo not found"
        )

    stored_path = result[0]

    if not stored_path.startswith("device_images/"):
        raise HTTPException(404, "Invalid image location")

    image_file = IMAGE_DIR / Path(stored_path).name

    if not image_file.is_file():
        raise HTTPException(404, "Image file missing")

    return FileResponse(
        image_file,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store"}
    )
