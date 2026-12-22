from fastapi import FastAPI

from marketing_platform import __version__
from marketing_platform.api.routes import extensions, feature_flags, health
from marketing_platform.settings import get_settings

settings = get_settings()
app = FastAPI(title=settings.app_name, version=__version__)
app.include_router(health.router)
app.include_router(feature_flags.router)
app.include_router(extensions.router)
