"""Public contracts and compatibility checks. Manifests never grant permissions."""

from __future__ import annotations

from typing import Annotated, Protocol

from packaging.specifiers import SpecifierSet
from packaging.version import Version
from pydantic import ConfigDict, Field
from pydantic.dataclasses import dataclass

from marketing_platform import __version__
from marketing_platform.domain.feature_flags import FeatureFlagEvaluator

Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]*(\.[a-z0-9_-]+)*$", max_length=128)]
Label = Annotated[str, Field(pattern=r"\S", max_length=160)]
Identifiers = Annotated[
    tuple[Identifier, ...], Field(max_length=256, json_schema_extra={"uniqueItems": True})
]


@dataclass(frozen=True, slots=True, config=ConfigDict(extra="forbid"))
class ExtensionManifest:
    extension_id: Identifier
    version: Label
    provider: Label
    license_name: Label
    core_version: Label
    capabilities: Identifiers = ()
    required_features: Identifiers = ()
    protocol_version: int = Field(default=1, strict=True, ge=1, le=1)

    def __post_init__(self) -> None:
        Version(self.version)
        SpecifierSet(self.core_version)
        for values in (self.capabilities, self.required_features):
            if len(set(values)) != len(values):
                raise ValueError("Duplicate entry in extension manifest")

    def check_compatibility(self) -> None:
        if Version(__version__) not in SpecifierSet(self.core_version):
            raise ValueError("Incompatible core version")
        if any(key not in FeatureFlagEvaluator.requirements for key in self.required_features):
            raise ValueError("Unknown required feature")


class ExtensionProvider(Protocol):
    async def manifest(self) -> ExtensionManifest: ...

    async def health(self) -> bool: ...


class ExtensionRegistry:
    """Register compatible metadata without importing vendor code or opening URLs."""

    def __init__(self) -> None:
        self._manifests: dict[str, ExtensionManifest] = {}

    def register(self, manifest: ExtensionManifest) -> None:
        manifest.check_compatibility()
        if manifest.extension_id in self._manifests:
            raise ValueError(f"extension already registered: {manifest.extension_id}")
        self._manifests[manifest.extension_id] = manifest

    def get(self, extension_id: str) -> ExtensionManifest | None:
        return self._manifests.get(extension_id)

    def list(self) -> tuple[ExtensionManifest, ...]:
        return tuple(self._manifests.values())
