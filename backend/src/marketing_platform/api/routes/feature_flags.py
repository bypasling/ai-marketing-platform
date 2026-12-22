from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from marketing_platform.domain.feature_flags import FeatureDecision, FeatureFlagEvaluator

router = APIRouter(prefix="/api/v1/features", tags=["feature-flags"])
evaluator = FeatureFlagEvaluator()


class FeatureEvaluateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(min_length=1)
    overrides: dict[str, dict[str, StrictBool | None]] = Field(default_factory=dict)
    dependencies: dict[str, tuple[str, ...]] = Field(default_factory=dict)


@router.post("/evaluate")
async def evaluate_feature(request: FeatureEvaluateRequest) -> FeatureDecision:
    """Preview switches and static requirements. No extension grant or external action is issued."""
    try:
        return evaluator.evaluate(request.key, request.overrides, request.dependencies)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=exc.args[0]) from exc
