from functools import lru_cache
from pathlib import Path
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StrictBool
from pydantic_settings import BaseSettings, SettingsConfigDict

from marketing_platform.adapters.model_extraction import ModelEndpoint
from marketing_platform.domain.acquisition import Term

type Alias = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.-]{1,50}$")]


class HookSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)
    workspace_id: UUID
    product_id: UUID
    channel: Term
    account: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_.:-]{1,96}$")
    secret: SecretStr = Field(min_length=32, max_length=256, repr=False, exclude=True)


class Settings(BaseSettings):
    app_name: str = "ai-marketing-platform"
    web_dist: Path | None = Field(default=None, validation_alias="AMP_WEB_DIST")
    app_env: str = "development"
    app_timezone: str = "Asia/Shanghai"
    database_url: str | None = Field(default=None, repr=False)
    team_enabled: bool = Field(default=False, validation_alias="AMP_TEAM_ENABLED")
    model_endpoints: dict[Alias, ModelEndpoint] = Field(
        default_factory=dict, validation_alias="AMP_MODEL_ENDPOINTS", repr=False, exclude=True
    )
    hook_sources: dict[Alias, HookSource] = Field(
        default_factory=dict, validation_alias="AMP_HOOK_SOURCES", repr=False, exclude=True
    )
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

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", populate_by_name=True, hide_input_in_errors=True
    )


@lru_cache
def get_settings() -> Settings:
    # The public app cannot enter team mode through a generic host environment flag.
    return Settings(team_enabled=False)
