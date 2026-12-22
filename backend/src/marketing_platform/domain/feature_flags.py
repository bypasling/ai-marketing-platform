from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class FeatureOverride:
    """一个作用域上的功能开关覆盖值。None 表示继续继承。"""

    key: str
    enabled: bool | None
    scope: str
    revision: int = 0


@dataclass(frozen=True, slots=True)
class FeatureDecision:
    key: str
    enabled: bool
    state: str
    source_scope: str | None = None
    missing_dependencies: tuple[str, ...] = field(default_factory=tuple)
    reason: str = ""


class FeatureFlagEvaluator:
    """按实例到运行级别的优先级计算功能开关。"""

    precedence = ("instance", "workspace", "brand", "channel", "account", "campaign", "run")

    def evaluate(
        self,
        key: str,
        overrides: Mapping[str, Mapping[str, bool | None]],
        dependencies: Mapping[str, tuple[str, ...]] | None = None,
    ) -> FeatureDecision:
        dependencies = dependencies or {}
        chosen_scope: str | None = None
        value: bool | None = None
        for scope in self.precedence:
            if scope in overrides and key in overrides[scope]:
                value = overrides[scope][key]
                chosen_scope = scope
        if value is not True:
            state = "disabled" if value is False else "inherited"
            return FeatureDecision(key, False, state, chosen_scope, reason="feature is not enabled")

        missing = tuple(dep for dep in dependencies.get(key, ()) if not self._is_enabled(dep, overrides, dependencies))
        if missing:
            return FeatureDecision(key, False, "waiting", chosen_scope, missing, "dependency is disabled")
        return FeatureDecision(key, True, "enabled", chosen_scope, reason="feature and dependencies are enabled")

    def _is_enabled(
        self,
        key: str,
        overrides: Mapping[str, Mapping[str, bool | None]],
        dependencies: Mapping[str, tuple[str, ...]],
    ) -> bool:
        return self.evaluate(key, overrides, dependencies).enabled
