"""Endpoints that store cover images."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.account.models import Account
from app.auth.dependencies import requireUser
from app.core.schemas import ErrorResponse
from app.image.schemas import ImageResponse
from app.image.service import MAX_UPLOAD_BYTES, ImageService, getImageService

router = APIRouter(tags=["Users"])
# main.py adds /api/v1/admin and the check for administrators.
adminRouter = APIRouter()


@router.post(
    "/me/images",
    response_model=ImageResponse,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
async def uploadOwnImage(
    file: Annotated[UploadFile, File()],
    account: Account = Depends(requireUser),
    imageService: ImageService = Depends(getImageService),
) -> ImageResponse:
    """Store a cover image for one of the caller's own posts.

    Args:
        file: A JPEG, PNG, WebP or AVIF image of up to 8 MB.
        account: The caller.
        imageService: Does the work.

    Returns:
        The path to use as cover_image.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        InvalidInputError: If the file isn't an acceptable image.
        ServiceUnavailableError: If the image folder can't be written.
    """
    # One byte more than allowed is enough to notice that a file is too large.
    imageBytes = await file.read(MAX_UPLOAD_BYTES + 1)
    return await imageService.saveCoverImage(imageBytes)


@adminRouter.post("/images", response_model=ImageResponse, status_code=status.HTTP_201_CREATED)
async def uploadImage(
    file: Annotated[UploadFile, File()], imageService: ImageService = Depends(getImageService)
) -> ImageResponse:
    """Store a cover image.

    Args:
        file: A JPEG, PNG, WebP or AVIF image of up to 8 MB.
        imageService: Does the work.

    Returns:
        The path to use as cover_image.

    Raises:
        InvalidInputError: If the file isn't an acceptable image.
        ServiceUnavailableError: If the image folder can't be written.
    """
    # One byte more than allowed is enough to notice that a file is too large.
    imageBytes = await file.read(MAX_UPLOAD_BYTES + 1)
    return await imageService.saveCoverImage(imageBytes)
