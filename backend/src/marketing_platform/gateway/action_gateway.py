from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class ActionAdapter(Protocol):
    async def submit(self, intent: "ActionIntent") -> "ActionReceipt": ...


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


class ActionGateway:
    """所有带副作用的渠道动作必须经过这里。"""

    def __init__(self, feature_evaluator, adapter: ActionAdapter):
        self.feature_evaluator = feature_evaluator
        self.adapter = adapter

    async def submit(self, intent: ActionIntent, overrides: dict, dependencies: dict) -> ActionReceipt:
        decision = self.feature_evaluator.evaluate(intent.feature_key, overrides, dependencies)
        if not decision.enabled:
            return ActionReceipt(intent.idempotency_key, "blocked", detail=decision.reason)
        return await self.adapter.submit(intent)
