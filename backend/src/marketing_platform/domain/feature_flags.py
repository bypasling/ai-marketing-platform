from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import cache
from graphlib import TopologicalSorter
from pathlib import Path
from types import MappingProxyType

type Overrides = Mapping[str, Mapping[str, bool | None]]
type Dependencies = Mapping[str, tuple[str, ...]]


def _validate_graph(graph: Dependencies) -> None:
    if any(dep not in graph for required in graph.values() for dep in required):
        raise ValueError("Unknown feature dependency")
    # CycleError is a ValueError. Validate even when a node is currently disabled.
    TopologicalSorter(graph).prepare()


def _load_requirements() -> Dependencies:
    path = Path(__file__).with_name("feature_requirements.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    graph = {key: tuple(values) for key, values in data.items()}
    _validate_graph(graph)
    return MappingProxyType(graph)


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
    """Evaluate the catalog's immutable baseline and any additional requirements."""

    precedence = ("instance", "workspace", "brand", "channel", "account", "campaign", "run")
    requirements = _load_requirements()

    def evaluate(
        self,
        key: str,
        overrides: Overrides,
        dependencies: Dependencies | None = None,
    ) -> FeatureDecision:
        graph = self.requirements
        if key not in graph:
            raise ValueError("Unknown feature")
        for scope, choices in overrides.items():
            if scope not in self.precedence or any(flag not in graph for flag in choices):
                raise ValueError("Unknown scope or feature override")
        if dependencies:
            merged = dict(graph)
            for name, extra in dependencies.items():
                if name not in graph:
                    raise ValueError("Unknown feature")
                merged[name] = tuple(dict.fromkeys((*graph[name], *extra)))
            _validate_graph(merged)
            graph = merged

        @cache
        def decide(name: str) -> FeatureDecision:
            for scope in reversed(self.precedence):
                value = overrides.get(scope, {}).get(name)
                if value is None:
                    continue
                if value is not True:
                    return FeatureDecision(
                        name, False, "disabled", scope, reason="feature disabled"
                    )
                missing = tuple(dep for dep in graph[name] if not decide(dep).enabled)
                if missing:
                    return FeatureDecision(
                        name, False, "waiting", scope, missing, "dependency disabled"
                    )
                return FeatureDecision(name, True, "enabled", scope, reason="feature enabled")
            return FeatureDecision(name, False, "inherited", reason="no enabled override")

        return decide(key)
