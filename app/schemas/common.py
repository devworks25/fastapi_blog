"""Formats and checks that several endpoints share."""

from typing import Annotated

from fastapi import Path, Query
from pydantic import BaseModel, ConfigDict

# The largest number that fits into a PostgreSQL integer column.
LARGEST_DATABASE_ID = 2**31 - 1

# Values in the address of a request.
DatabaseId = Annotated[int, Path(ge=1, le=LARGEST_DATABASE_ID)]
PageNumber = Annotated[int, Query(ge=1, le=100_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]
TagSlug = Annotated[str, Query(max_length=180)]
SearchText = Annotated[str, Query(max_length=100)]


class DatabaseResponse(BaseModel):
    """Base for answers that FastAPI fills from a database object."""

    model_config = ConfigDict(from_attributes=True)


class InvalidField(BaseModel):
    """One invalid value of a request."""

    field: str
    message: str


class ErrorDetail(BaseModel):
    """What went wrong."""

    message: str
    code: str
    status: int
    details: list[InvalidField] | None = None


class ErrorResponse(BaseModel):
    """The body of every error."""

    error: ErrorDetail
