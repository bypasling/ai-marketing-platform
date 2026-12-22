from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from marketing_platform.domain.feature_flags import Dependencies, FeatureFlagEvaluator, Overrides
from marketing_platform.extensions.access import ExtensionAccess, Permission


@dataclass(frozen=True, slots=True)
class ActionIntent:
    idempotency_key: str
    action_type: str
    target: str
    payload: dict
    feature_key: str


@dataclass(frozen=True, slots=True)
class ActionReceipt:
    idempotency_key: str
    status: str
    external_id: str | None = None
    detail: str = ""


class ActionAdapter(Protocol):
    async def submit(self, intent: ActionIntent) -> ActionReceipt: ...


class ActionGateway:
    """所有带副作用的渠道动作必须经过这里。"""

    def __init__(
        self,
        feature_evaluator: FeatureFlagEvaluator,
        adapter: ActionAdapter,
        *,
        extension_id: str | None = None,
        access: ExtensionAccess | None = None,
    ) -> None:
        self.feature_evaluator = feature_evaluator
        self.adapter = adapter
        bound_id = getattr(adapter, "extension_id", None)
        if bound_id is not None and extension_id not in (None, bound_id):
            raise ValueError("Extension ID does not match the configured adapter")
        self.extension_id = bound_id if bound_id is not None else extension_id
        self.workspace_id = getattr(adapter, "workspace_id", None)
        self.access = access
        if self.extension_id is None and access is not None:
            raise ValueError("Bind an extension ID when providing extension access")

    async def submit(
        self,
        intent: ActionIntent,
        overrides: Overrides,
        dependencies: Dependencies | None = None,
        *,
        workspace_id: str | None = None,
    ) -> ActionReceipt:
        """The caller supplies trusted workspace settings, never a request body or manifest."""
        required = [intent.feature_key]
        if self.extension_id is not None:
            if self.workspace_id is not None and self.workspace_id != workspace_id:
                return ActionReceipt(intent.idempotency_key, "blocked", detail="workspace mismatch")
            permission = Permission(
                workspace_id or "", self.extension_id, intent.action_type, intent.feature_key
            )
            manifest = self.access.resolve(permission) if self.access is not None else None
            if manifest is None:
                return ActionReceipt(intent.idempotency_key, "blocked", detail="no active grant")
            required.extend(("bridge.plugin", *manifest.required_features))
        for key in dict.fromkeys(required):
            decision = self.feature_evaluator.evaluate(key, overrides, dependencies)
            if not decision.enabled:
                return ActionReceipt(
                    intent.idempotency_key, "blocked", detail=f"{key}: {decision.reason}"
                )
        return await self.adapter.submit(intent)
