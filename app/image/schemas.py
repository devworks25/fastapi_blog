"""The JSON format of a stored image."""

from pydantic import BaseModel


class ImageResponse(BaseModel):
    """A stored cover image."""

    path: str
