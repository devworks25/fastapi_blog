"""Rules for uploaded cover images."""

from io import BytesIO
from uuid import uuid4

from PIL import Image, ImageOps

from ..core.config import loadSettings
from ..core.errors import InvalidInputError, ServiceUnavailableError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE = 2000
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")


def saveCoverImage(data: bytes) -> str:
    """Check an uploaded image and store a clean copy.

    The image is decoded and written again as WebP, which removes location
    data and anything else hidden in the file.

    Args:
        data: The uploaded bytes.

    Returns:
        The public path of the stored image, starting with /media/.

    Raises:
        InvalidInputError: If the file is too large or isn't a supported image.
        ServiceUnavailableError: If the image folder can't be written.
    """
    if len(data) > MAX_UPLOAD_BYTES:
        raise InvalidInputError("The image is larger than 8 MB. Choose a smaller one.")
    try:
        with Image.open(BytesIO(data), formats=ALLOWED_FORMATS) as upload:
            if upload.width * upload.height > MAX_PIXELS:
                raise InvalidInputError("The image has too many pixels. Choose a smaller one.")
            picture = ImageOps.exif_transpose(upload)
            picture = picture.convert("RGBA" if "A" in picture.getbands() or "transparency" in picture.info else "RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise InvalidInputError("The file isn't a readable JPEG, PNG or WebP image.") from error
    picture.thumbnail((MAX_SIDE, MAX_SIDE))
    picture.info.clear()
    name = f"{uuid4().hex}.webp"
    try:
        folder = loadSettings().media_root
        folder.mkdir(parents=True, exist_ok=True)
        picture.save(folder / name, "WEBP", quality=85)
    except OSError as error:
        raise ServiceUnavailableError("The image couldn't be stored. Check the media folder.") from error
    return f"/media/{name}"
