from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "ai-marketing-platform"
    app_env: str = "development"
    app_timezone: str = "Asia/Shanghai"
    database_url: str = "postgresql+asyncpg://marketing:marketing@localhost:5432/marketing"
    redis_url: str = "redis://localhost:6379/0"
    temporal_target: str = "localhost:7233"
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "marketing-assets"
    s3_access_key: str = "minio"
    s3_secret_key: str = "miniosecret"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()
