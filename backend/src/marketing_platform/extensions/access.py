"""Per-process grants for trusted core code. No HTTP endpoint can issue a grant."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
from marketing_platform.extensions.protocol import ExtensionManifest, ExtensionRegistry


@dataclass(frozen=True, slots=True)
class Permission:
    workspace_id: str
    extension_id: str
    capability: str
    feature_key: str


def _now() -> datetime:
    return datetime.now(UTC)


class ExtensionAccess:
    """Local authorization only. A hosted service enforces its own subscriptions."""

    def __init__(
        self, registry: ExtensionRegistry, *, clock: Callable[[], datetime] = _now
    ) -> None:
        self._registry = registry
        self._clock = clock
        self._expires: dict[Permission, datetime] = {}

    def grant(self, permission: Permission, *, expires_at: datetime) -> None:
        manifest = self._registry.get(permission.extension_id)
        if not permission.workspace_id.strip():
            raise ValueError("A workspace is required")
        if manifest is None or permission.capability not in manifest.capabilities:
            raise ValueError("Undeclared extension capability")
        if permission.feature_key not in FeatureFlagEvaluator.requirements:
            raise ValueError("Unknown feature")
        if expires_at.utcoffset() is None:
            raise ValueError("Expiry must include a UTC offset")
        self._expires[permission] = expires_at.astimezone(UTC)

    def revoke(self, permission: Permission) -> None:
        self._expires.pop(permission, None)

    def resolve(self, permission: Permission) -> ExtensionManifest | None:
        deadline = self._expires.get(permission)
        if deadline is None:
            return None
        now = self._clock()
        if now.utcoffset() is None or now.astimezone(UTC) >= deadline:
            return None
        return self._registry.get(permission.extension_id)
