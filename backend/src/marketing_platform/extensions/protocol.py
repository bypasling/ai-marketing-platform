from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ExtensionManifest:
    extension_id: str
    version: str
    provider: str
    license_name: str
    core_version: str
    capabilities: tuple[str, ...] = field(default_factory=tuple)
    required_features: tuple[str, ...] = field(default_factory=tuple)


class ExtensionProvider(Protocol):
    async def manifest(self) -> ExtensionManifest: ...

    async def health(self) -> bool: ...


class ExtensionRegistry:
    """核心只登记扩展合同，不导入商业扩展的私有实现。"""

    def __init__(self) -> None:
        self._manifests: dict[str, ExtensionManifest] = {}

    def register(self, manifest: ExtensionManifest) -> None:
        if manifest.extension_id in self._manifests:
            raise ValueError(f"extension already registered: {manifest.extension_id}")
        self._manifests[manifest.extension_id] = manifest

    def get(self, extension_id: str) -> ExtensionManifest | None:
        return self._manifests.get(extension_id)

    def list(self) -> tuple[ExtensionManifest, ...]:
        return tuple(self._manifests.values())
