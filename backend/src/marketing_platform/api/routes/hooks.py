"""Signed, preconfigured website or platform events. No browser session accepted."""

import hashlib
import hmac
import re
import time
from typing import Any

from fastapi import APIRouter, Request
from pydantic import Field, ValidationError

from marketing_platform.api.dependencies import Problem
from marketing_platform.application.business import bound_context, missing
from marketing_platform.application.intake import Batch, ingest
from marketing_platform.db import row
from marketing_platform.domain.acquisition import Input, Signal
from marketing_platform.settings import Settings

router = APIRouter(tags=["signed sources"])


class Incoming(Input):
    event_id: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")
    record: dict[str, Any]


@router.post("/hooks/v1/{source}")
async def capture(source: str, request: Request):
    settings: Settings = request.app.state.settings
    binding = settings.hook_sources.get(source)
    stamp = request.headers.get("x-amp-timestamp", "")
    signature = request.headers.get("x-amp-signature", "")
    fail = Problem(401, "INVALID_SIGNATURE", "回调来源、签名或时间无效。")
    if (
        not binding
        or not re.fullmatch("[0-9]{10}", stamp)
        or abs(time.time() - int(stamp)) > 300
        or not re.fullmatch(r"sha256=[0-9a-f]{64}", signature)
    ):
        raise fail
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 32768:
            raise Problem(413, "HOOK_SIZE", "回调内容超过限制。")
        body.extend(chunk)
    signed = f"{source}.{stamp}.".encode() + body
    expected = hmac.new(
        binding.secret.get_secret_value().encode(), signed, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest("sha256=" + expected, signature):
        raise fail
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise Problem(415, "HOOK_FORMAT", "回调仅接收 JSON。")
    try:
        incoming = Incoming.model_validate_json(body)
        if incoming.record.keys() - (Signal.model_fields.keys() - {"channel", "account"}):
            raise ValueError
    except (ValidationError, ValueError):
        raise Problem(
            422, "HOOK_FIELDS", "请核对事件编号和来源字段，渠道和账号由服务端绑定。"
        ) from None
    engine = request.app.state.engine
    if engine is None:
        raise Problem(503, "DATABASE_REQUIRED", "未配置数据库。")
    async with engine.begin() as db:
        try:
            ctx = await bound_context(db, settings, binding.workspace_id)
        except RuntimeError:
            raise Problem(503, "DATABASE_ROLE", "数据库运行账号权限过高。") from None
        data = {
            "external_id": incoming.event_id,
            **incoming.record,
            "channel": binding.channel,
            "account": binding.account,
        }
        product = await row(
            db,
            "SELECT version FROM products WHERE workspace_id=:wid AND id=:pid",
            wid=ctx.wid,
            pid=binding.product_id,
        )
        if not product:
            raise missing("产品")
        batch = Batch(
            product_id=binding.product_id,
            product_version=product["version"],
            kind="form",
            rows=[data],
        )

        async def deliver() -> dict[str, Any]:
            result = await ingest(ctx, batch, hook=True)
            output = result["rows"][0]
            if output["state"] == "error":
                raise Problem(422, "HOOK_DATA", "请核对回调记录。")
            if output["state"] == "conflict":
                raise Problem(409, "HOOK_CONFLICT", "来源修订内容冲突。")
            return {"id": result["id"], "event_id": incoming.event_id, "state": output["state"]}

        return await ctx.once("hook/" + source, incoming.event_id, incoming, deliver)
