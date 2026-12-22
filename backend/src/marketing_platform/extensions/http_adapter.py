"""HTTP v1 adapter for a server-configured extension. Never discover URLs from manifests."""

from dataclasses import dataclass, field
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, TypeAdapter

from marketing_platform.extensions.protocol import ExtensionManifest
from marketing_platform.gateway.action_gateway import ActionIntent, ActionReceipt

_MANIFEST = TypeAdapter(ExtensionManifest)


class _Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    idempotency_key: str
    status: Literal["submitted", "simulated", "completed", "failed", "blocked", "unknown"]
    external_id: str | None = None


@dataclass(frozen=True, slots=True)
class HttpExtensionAdapter:
    client: httpx.AsyncClient = field(repr=False)
    extension_id: str
    workspace_id: str

    def __post_init__(self) -> None:
        url = self.client.base_url
        local = url.scheme == "http" and url.host in {"127.0.0.1", "::1"}
        if (url.scheme != "https" and not local) or not url.host or url.userinfo:
            raise ValueError("Use a trusted HTTPS endpoint or a literal loopback address")
        if not self.workspace_id.strip() or not self.extension_id.strip():
            raise ValueError("Bind both the workspace and extension")

    def _context(self) -> dict[str, str]:
        return {"workspace_id": self.workspace_id, "extension_id": self.extension_id}

    async def manifest(self) -> ExtensionManifest:
        response = await self.client.get("/manifest", follow_redirects=False)
        response.raise_for_status()
        manifest = _MANIFEST.validate_json(response.content)
        if manifest.extension_id != self.extension_id:
            raise ValueError("Unexpected manifest identity")
        manifest.check_compatibility()
        return manifest

    async def health(self) -> bool:
        try:
            response = await self.client.get("/health", follow_redirects=False)
            data = response.json() if response.is_success else None
            return isinstance(data, dict) and data.get("status") == "ok"
        except (httpx.HTTPError, ValueError):
            return False

    async def probe(self, capability: str, feature_key: str) -> bool:
        body = self._context() | {"capability": capability, "feature_key": feature_key}
        try:
            response = await self.client.post(
                "/capabilities/probe", json=body, follow_redirects=False
            )
            data = response.json() if response.is_success else None
            return isinstance(data, dict) and data.get("available") is True
        except (httpx.HTTPError, ValueError):
            return False

    async def submit(self, intent: ActionIntent) -> ActionReceipt:
        """Called by ActionGateway after checking the current local permission and switches."""
        return await self._receipt(
            "/actions/submit",
            intent.idempotency_key,
            {
                "capability": intent.action_type,
                "feature_key": intent.feature_key,
                "target": intent.target,
                "payload": intent.payload,
            },
        )

    async def reconcile(self, idempotency_key: str) -> ActionReceipt:
        return await self._receipt("/receipts/reconcile", idempotency_key, {})

    async def _receipt(self, path: str, key: str, fields: dict[str, object]) -> ActionReceipt:
        body = self._context() | fields | {"idempotency_key": key}
        unknown = ActionReceipt(key, "unknown", detail="reconcile before retrying")
        try:
            response = await self.client.post(path, json=body, follow_redirects=False)
            if response.status_code in {401, 403, 422}:
                return ActionReceipt(key, "blocked", detail="extension declined request")
            if response.status_code == 409:
                return ActionReceipt(key, "conflict", detail="idempotency conflict")
            if not response.is_success:
                return unknown
            result = _Receipt.model_validate_json(response.content)
        except (httpx.HTTPError, ValueError):
            return unknown
        if result.idempotency_key != key:
            return unknown
        return ActionReceipt(key, result.status, result.external_id)
