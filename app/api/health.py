from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.api import HealthResponse
from app.main import get_db_session

router = APIRouter(tags=["health"])


@router.get("/health/live", response_model=HealthResponse)
async def live() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/health/ready", response_model=HealthResponse)
async def ready(db: AsyncSession = Depends(get_db_session)) -> HealthResponse:
    # DB ping
    await db.execute(text("SELECT 1"))
    return HealthResponse(status="ok")
