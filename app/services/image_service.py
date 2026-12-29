"""Rules for uploaded cover images."""

from io import BytesIO
from uuid import uuid4

from PIL import Image, ImageOps

from app.config import loadSettings
from app.exceptions import InvalidInputError, ServiceUnavailableError

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 40_000_000
MAX_SIDE_LENGTH = 2000
ALLOWED_FORMATS = ("JPEG", "PNG", "WEBP")


def readPicture(imageBytes: bytes) -> Image.Image:
    """Open an uploaded file and check that it is an acceptable image.

    Args:
        imageBytes: The content of the uploaded file.

    Returns:
        The picture, turned the right way up.

    Raises:
        InvalidInputError: If the file is too large or isn't a supported image.
    """
    if len(imageBytes) > MAX_UPLOAD_BYTES:
        raise InvalidInputError("The image is larger than 8 MB. Choose a smaller one.")
    try:
        picture = Image.open(BytesIO(imageBytes), formats=ALLOWED_FORMATS)
        if picture.width * picture.height > MAX_PIXELS:
            raise InvalidInputError("The image has too many pixels. Choose a smaller one.")
        picture = ImageOps.exif_transpose(picture)
        isTransparent = "A" in picture.getbands() or "transparency" in picture.info
        return picture.convert("RGBA" if isTransparent else "RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise InvalidInputError("The file isn't a readable JPEG, PNG or WebP image.") from error


def saveCoverImage(imageBytes: bytes) -> str:
    """Store a clean copy of an uploaded image.

    The picture is saved again as WebP, which removes the photo's location
    and anything else hidden in the file.

    Args:
        imageBytes: The content of the uploaded file.

    Returns:
        The address of the stored image, starting with /media/.

    Raises:
        InvalidInputError: If the file is too large or isn't a supported image.
        ServiceUnavailableError: If the image folder can't be written.
    """
    picture = readPicture(imageBytes)
    picture.thumbnail((MAX_SIDE_LENGTH, MAX_SIDE_LENGTH))
    picture.info.clear()

    fileName = f"{uuid4().hex}.webp"
    mediaFolder = loadSettings().media_root
    try:
        mediaFolder.mkdir(parents=True, exist_ok=True)
        picture.save(mediaFolder / fileName, "WEBP", quality=85)
    except OSError as error:
        raise ServiceUnavailableError("The image couldn't be stored. Check the media folder.") from error
    return f"/media/{fileName}"
