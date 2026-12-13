from fastapi import APIRouter

from app.api.v1.routers.analytics import (
    router as analytics_router,
)

from app.api.v1.routers.auth import (
    router as auth_router,
)

from app.api.v1.routers.binary_media import (
    router as binary_media_router,
)

from app.api.v1.routers.calibrations import (
    router as calibrations_router,
)

from app.api.v1.routers.image_analysis import (
    router as image_analysis_router,
)

from app.api.v1.routers.media import (
    router as media_router,
)

from app.api.v1.routers.profiles import (
    router as profiles_router,
)

from app.api.v1.routers.sessions import (
    router as sessions_router,
)

from app.api.v1.routers.series import (
    router as series_router,
)

from app.api.v1.routers.shots import (
    router as shots_router,
)

from app.api.v1.routers.stream import (
    router as stream_router,
)

api_router = APIRouter(
    prefix="/api/v1",
)


api_router.include_router(auth_router)
api_router.include_router(profiles_router)
api_router.include_router(sessions_router)
api_router.include_router(series_router)
api_router.include_router(shots_router)
api_router.include_router(calibrations_router)
api_router.include_router(binary_media_router)
api_router.include_router(media_router)
api_router.include_router(image_analysis_router)
api_router.include_router(stream_router)
api_router.include_router(analytics_router)