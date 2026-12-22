"""Explicit per-lead inference. Business writes and provider calls never share a transaction."""

from typing import Any
from uuid import UUID, uuid4

from pydantic import StrictBool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from marketing_platform.adapters.model_extraction import ModelEndpoint, ModelError, extract
from marketing_platform.api.dependencies import Problem
from marketing_platform.application.business import (
    Business,
    bound_context,
    missing,
    public,
    serialized,
)
from marketing_platform.application.intake import current_product
from marketing_platform.application.leads import Expected, find_lead
from marketing_platform.db import row, scope_to, verify_role
from marketing_platform.domain.acquisition import Signal
from marketing_platform.settings import Alias, Settings

type Data = dict[str, Any]


class ModelRequest(Expected):
    endpoint: Alias
    allow_external: StrictBool = False


def catalog(ctx: Business) -> Data:
    flags = ctx.flags()
    return {
        "builtin": {
            "model": "offline-nb-v1",
            "enabled": all(flags[k] for k in ("ai.local", "ai.router", "ai.extract")),
        },
        "endpoints": [
            {
                "id": name,
                "provider": e.provider,
                "model": e.model,
                "external": e.provider != "local",
                "enabled": all(
                    flags[k]
                    for k in (
                        "ai.router",
                        "ai.extract",
                        "ai.local" if e.provider == "local" else "ai.remote",
                    )
                ),
            }
            for name, e in ctx.settings.model_endpoints.items()
        ],
    }


async def inputs(
    ctx: Business, lid: UUID, version: int, endpoint: str
) -> tuple[ModelEndpoint, str, dict[str, str]]:
    ctx.ws.require("models.use")
    service = ctx.settings.model_endpoints.get(endpoint)
    if not service:
        raise missing("模型配置")
    item = await find_lead(ctx, lid, version)
    if item["inactive"] or item["outdated"]:
        raise Problem(409, "STALE_EVIDENCE", "来源或产品已有变化，请先核对最新版本。")
    signal = Signal.model_validate(item["signal"])
    ctx.require(
        "ai.router",
        "ai.extract",
        "ai.local" if service.provider == "local" else "ai.remote",
        "kb.products",
        "kb.fact",
        "lead.match",
        "lead.role",
        signal=signal,
    )
    product = await current_product(ctx, item["product_id"], item["product_version"])
    return service, signal.text, product.available_facts(ctx.now)


async def queue(ctx: Business, lid: UUID, body: ModelRequest) -> Data:
    service, _, _ = await inputs(ctx, lid, body.version, body.endpoint)
    if service.provider != "local" and not body.allow_external:
        raise Problem(403, "EXTERNAL_CONFIRM", "本次复核需要明确确认允许向所选模型发送材料。")
    # Recovery is explicit. A crashed paid request is never reissued on startup or page refresh.
    await ctx.write(
        "UPDATE model_jobs SET state='stale',reason='上次任务已超时，请核实后再试',updated_at=now() "
        "WHERE workspace_id=:wid AND lead_id=:lid AND state IN ('queued','running') AND lease_until<=now()",
        lid=lid,
    )
    if await row(
        ctx.db,
        "SELECT 1 FROM model_jobs WHERE workspace_id=:wid AND lead_id=:id "
        "AND state IN ('queued','running') LIMIT 1",
        wid=ctx.wid,
        id=lid,
    ):
        raise Problem(409, "JOB_PENDING", "已有复核任务正在处理。")
    job = uuid4()
    await ctx.write(
        "INSERT INTO model_jobs(workspace_id,id,lead_id,lead_version,actor_id,endpoint,model,state,"
        "feature_version,lease_until) VALUES(:wid,:id,:lid,:v,:actor,:endpoint,:model,'queued',:fv,now()+interval '90 seconds')",
        id=job,
        lid=lid,
        v=body.version,
        actor=ctx.actor,
        endpoint=body.endpoint,
        model=service.model,
        fv=ctx.ws.data["feature_version"],
    )
    await ctx.log(
        "model.queued",
        "提交单条模型复核",
        job_id=job,
        lead_id=lid,
        provider=service.provider,
        external=service.provider != "local",
        model=service.model,
    )
    return {"id": job, "state": "queued"}


async def get_job(ctx: Business, uid: UUID) -> Data:
    item = await row(
        ctx.db,
        "SELECT id,lead_id,lead_version,endpoint,model,reason,output,created_at,updated_at,"
        "CASE WHEN state IN ('queued','running') AND lease_until<=now() THEN 'stale' ELSE state END AS state "
        "FROM model_jobs WHERE workspace_id=:wid AND id=:id",
        wid=ctx.wid,
        id=uid,
    )
    if not item:
        raise missing("复核任务")
    return public(item)


async def process(engine: AsyncEngine, settings: Settings, wid: UUID, uid: UUID) -> None:
    """Claim once, run outside locks, then fence the reply against revocations and new versions."""
    claim = uuid4()
    output = None
    state, reason = "stale", "账号、开关或线索已更新，结果不再适用"
    snapshot = None
    async with engine.begin() as db:
        await verify_role(db)
        await scope_to(db, wid)
        job = await row(
            db,
            "UPDATE model_jobs SET state='running',claim_id=:claim,updated_at=now() "
            "WHERE workspace_id=:wid AND id=:id AND state='queued' AND lease_until>now() RETURNING *",
            claim=claim,
            wid=wid,
            id=uid,
        )
        if not job:
            return

    async def approved(ctx: Business) -> tuple[ModelEndpoint, str, dict[str, str]]:
        if ctx.ws.data["feature_version"] != job["feature_version"]:
            raise Problem(409, "FEATURE_CHANGED", "开关已更改。")
        return await inputs(ctx, job["lead_id"], job["lead_version"], job["endpoint"])

    try:
        async with engine.begin() as db:
            ctx = await bound_context(db, settings, wid, job["actor_id"])
            snapshot = await approved(ctx)
        result = await extract(*snapshot)
        output = result.model_dump()
        state, reason = "done", ""
    except Problem:
        pass
    except ModelError as exc:
        state, reason = "failed", str(exc)
    except Exception:  # noqa: BLE001 - boundary for a background job, sanitize unexpected errors
        # Never serialize provider exceptions, HTTP headers or source data into the failure record.
        state, reason = "failed", "模型调用失败，请检查服务配置。"
    async with engine.begin() as db:
        await verify_role(db)
        await scope_to(db, wid)
        try:
            ctx = await bound_context(db, settings, wid, job["actor_id"])
            if await approved(ctx) != snapshot:
                state = "stale"
        except Problem:
            state = "stale"
        if state == "stale":
            output, reason = None, "账号、开关或线索已更新，结果不再适用"
        await db.execute(
            text(
                "UPDATE model_jobs SET state=:state,reason=:reason,output=CAST(:data AS jsonb),updated_at=clock_timestamp() "
                "WHERE workspace_id=:wid AND id=:id AND claim_id=:claim AND state='running' AND lease_until>clock_timestamp()"
            ),
            {
                "state": state,
                "reason": reason,
                "data": serialized(output) if output else None,
                "wid": wid,
                "id": uid,
                "claim": claim,
            },
        )
