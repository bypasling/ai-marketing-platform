"""Pure, tenant-independent evaluation of stored overrides and active pauses."""

from copy import deepcopy
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    model_validator,
)

from marketing_platform.domain.feature_flags import FeatureFlagEvaluator
from marketing_platform.security import local_time

type ScopeID = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_.:-]{1,96}$")]
type Snapshot = dict[str, dict[str, dict[str, Any]]]
type Pauses = dict[str, dict[str, Any]]
type Kind = Literal["workspace", "brand", "channel", "account", "campaign", "run"]
LEVELS = FeatureFlagEvaluator.precedence
CATALOG = FeatureFlagEvaluator.requirements


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Target(Model):
    brand: ScopeID | None = None
    channel: ScopeID | None = None
    account: ScopeID | None = None
    campaign: ScopeID | None = None
    run: ScopeID | None = None


class Level(Model):
    kind: Kind
    id: ScopeID | None = None

    @model_validator(mode="after")
    def check_id(self) -> Self:
        if (self.kind == "workspace") != (self.id is None):
            raise ValueError("Only workspace scope omits the ID")
        return self

    @property
    def key(self) -> str:
        return self.kind if self.id is None else f"{self.kind}:{self.id}"


class Reason(Model):
    reason: str = Field(min_length=1, max_length=300)


class Change(Reason):
    scope: Level
    changes: dict[str, StrictBool | None] = Field(min_length=1, max_length=len(CATALOG))
    context: Target = Field(default_factory=Target)
    expires_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def check_changes(self) -> Self:
        if self.changes.keys() - CATALOG.keys():
            raise ValueError("Unknown feature")
        if any(
            LEVELS.index(k) >= LEVELS.index(self.scope.kind)
            for k in self.context.model_dump(exclude_none=True)
        ):
            raise ValueError("Only parent context may be supplied")
        if (
            self.scope.kind == "run"
            and any(v is not None for v in self.changes.values())
            and self.expires_at is None
        ):
            raise ValueError("Run overrides must expire")
        return self

    @property
    def target(self) -> Target:
        if self.scope.id is None:
            return self.context
        return self.context.model_copy(update={self.scope.kind: self.scope.id})


class Pause(Reason):
    scope: Level
    key: str

    @model_validator(mode="after")
    def check_pause(self) -> Self:
        if self.scope.kind not in {"workspace", "account"}:
            raise ValueError("Pause requires workspace or account scope")
        if self.key != "*" and self.key not in CATALOG:
            raise ValueError("Unknown feature")
        return self


def apply_change(snapshot: Snapshot, change: Change, now: datetime) -> Snapshot:
    if change.expires_at is not None and change.expires_at <= now:
        raise ValueError("到期时间须晚于当前时间。")
    result = deepcopy(snapshot)
    section = result.setdefault(change.scope.key, {})
    for key, value in change.changes.items():
        if value is None:
            section.pop(key, None)
        else:
            section[key] = {
                "value": value,
                "expires_at": local_time(change.expires_at)
                if change.expires_at is not None
                else None,
            }
    if not section:
        result.pop(change.scope.key)
    return result


def active_settings(
    snapshot: Snapshot, pauses: Pauses, target: Target, instance: dict[str, bool], now: datetime
) -> tuple[dict[str, dict[str, bool]], set[str]]:
    overrides = {"instance": instance}
    scopes = {"workspace": "workspace"}
    for kind, uid in target.model_dump(exclude_none=True).items():
        scopes[kind] = f"{kind}:{uid}"
    for kind, sid in scopes.items():
        settings = snapshot.get(sid, {})
        overrides[kind] = {
            key: setting["value"]
            for key, setting in settings.items()
            if not setting.get("expires_at") or datetime.fromisoformat(setting["expires_at"]) > now
        }
    blocked: set[str] = set()
    for pause in pauses.values():
        if pause["scope"] in scopes.values():
            if pause["key"] == "*":
                blocked.update(CATALOG)
            else:
                blocked.add(pause["key"])
    return overrides, blocked


def effective(
    snapshot: Snapshot, pauses: Pauses, target: Target, instance: dict[str, bool], now: datetime
) -> dict[str, dict[str, bool]]:
    overrides, blocked = active_settings(snapshot, pauses, target, instance, now)
    if blocked:
        # Management pauses win over all more specific business choices, even a run.
        overrides.setdefault("run", {}).update(dict.fromkeys(blocked, False))
    return overrides


def describe(
    snapshot: Snapshot, pauses: Pauses, target: Target, instance: dict[str, bool], now: datetime
) -> dict[str, Any]:
    original, blocked = active_settings(snapshot, pauses, target, instance, now)
    settings = effective(snapshot, pauses, target, instance, now) if blocked else original
    evaluator = FeatureFlagEvaluator()
    level = next(reversed(original))
    scope = level if level == "workspace" else f"{level}:{getattr(target, level)}"
    rows: dict[str, Any] = {}
    for key in CATALOG:
        decision = evaluator.evaluate(key, settings)
        source = decision.source_scope
        if key in blocked:
            source = next((s for s in reversed(original) if key in original[s]), None)
        rows[key] = {
            "value": original[level].get(key),
            "expires_at": snapshot.get(scope, {}).get(key, {}).get("expires_at")
            if key in original[level]
            else None,
            "enabled": decision.enabled,
            "state": "paused" if key in blocked else decision.state,
            "source_scope": source,
            "missing_dependencies": decision.missing_dependencies,
        }
    return {
        "scope": scope,
        "flags": rows,
        "pauses": [{"id": uid, **value} for uid, value in pauses.items()],
    }
