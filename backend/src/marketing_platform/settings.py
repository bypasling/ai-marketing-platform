from functools import lru_cache
from pathlib import Path

from pydantic import Field, StrictBool
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "ai-marketing-platform"
    web_dist: Path | None = Field(default=None, validation_alias="AMP_WEB_DIST")
    app_env: str = "development"
    app_timezone: str = "Asia/Shanghai"
    database_url: str | None = Field(default=None, repr=False)
    team_enabled: bool = Field(default=False, validation_alias="AMP_TEAM_ENABLED")
    instance_flags: dict[str, StrictBool] = Field(
        default_factory=dict, validation_alias="AMP_INSTANCE_FLAGS"
    )
    session_hours: int = Field(default=12, ge=1, le=168)
    redis_url: str = "redis://localhost:6379/0"
    temporal_target: str = "localhost:7233"
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "marketing-assets"
    s3_access_key: str = "minio"
    s3_secret_key: str = "miniosecret"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)


@lru_cache
def get_settings() -> Settings:
    # The public app cannot enter team mode through a generic host environment flag.
    return Settings(team_enabled=False)
