from fastapi import APIRouter

from app.api.v1.routers.analytics import (
    router as analytics_router,
)
from app.api.v1.routers.auth import (
    router as auth_router,
)


api_router = APIRouter(
    prefix="/api/v1",
)

api_router.include_router(auth_router)
api_router.include_router(analytics_router)