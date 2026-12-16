"""The routers the application mounts, in one place."""

from app.routers.families import router as families_router
from app.routers.health import router as health_router
from app.routers.records import router as records_router
from app.routers.reviews import router as reviews_router

ROUTERS = (health_router, families_router, records_router, reviews_router)
