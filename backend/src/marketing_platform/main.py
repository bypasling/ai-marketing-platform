from fastapi import FastAPI

from marketing_platform.api.routes import feature_flags, health
from marketing_platform.settings import get_settings

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")
app.include_router(health.router)
app.include_router(feature_flags.router)
