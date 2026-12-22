from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from marketing_platform.extensions.protocol import ExtensionManifest

router = APIRouter(prefix="/api/v1/extensions", tags=["extensions"])


class CompatibilityResult(BaseModel):
    extension_id: str
    protocol_version: int
    compatible: bool


@router.post("/validate")
async def validate_manifest(manifest: ExtensionManifest) -> CompatibilityResult:
    """Dry-run compatibility only. Does not register, contact or authorize the extension."""
    try:
        manifest.check_compatibility()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return CompatibilityResult(
        extension_id=manifest.extension_id,
        protocol_version=manifest.protocol_version,
        compatible=True,
    )
