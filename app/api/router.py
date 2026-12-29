"""Collects every endpoint of the application."""

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.api.v1 import auth
from app.api.v1 import router as version1
from app.database import checkDatabase, checkRedis
from app.dependencies import DatabaseSession

router = APIRouter()
router.include_router(version1.router)
# The sign-in addresses start with /auth, without a version, because they are registered in Okta.
router.include_router(auth.router)


@router.get("/", include_in_schema=False)
@router.get("/health", tags=["Health"])
async def reportHealth(database: DatabaseSession) -> JSONResponse:
    """Report whether the database and Redis work.

    Args:
        database: The database session.

    Returns:
        Status 200 when everything works, otherwise 503.
    """
    databaseStatus = await checkDatabase(database)
    redisStatus = await checkRedis()
    isHealthy = databaseStatus == "ok" and redisStatus == "ok"
    healthReport = {
        "status": "healthy" if isHealthy else "unhealthy",
        "database": databaseStatus,
        "redis": redisStatus,
    }
    return JSONResponse(healthReport, status_code=200 if isHealthy else 503)
