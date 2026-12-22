from fastapi import APIRouter
from pydantic import BaseModel, Field

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator

router = APIRouter(prefix="/api/v1/features", tags=["feature-flags"])
evaluator = FeatureFlagEvaluator()


class FeatureEvaluateRequest(BaseModel):
    key: str = Field(min_length=1)
    overrides: dict[str, dict[str, bool | None]] = Field(default_factory=dict)
    dependencies: dict[str, tuple[str, ...]] = Field(default_factory=dict)


@router.post("/evaluate")
async def evaluate_feature(request: FeatureEvaluateRequest):
    return evaluator.evaluate(request.key, request.overrides, request.dependencies)
