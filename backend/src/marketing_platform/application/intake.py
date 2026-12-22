"""Turn authorized records into distinct, versioned source evidence and candidates."""

import asyncio
import base64
import binascii
from collections import Counter
from typing import Any, Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, ValidationError, model_validator

from marketing_platform.adapters.import_reader import ImportFileError, read_file
from marketing_platform.adapters.model_extraction import ModelError, offline_extract
from marketing_platform.api.dependencies import Problem
from marketing_platform.application.business import (
    Business,
    changed,
    fingerprint,
    missing,
    serialized,
)
from marketing_platform.db import row
from marketing_platform.domain.acquisition import Input, Product, Signal, Term, evaluate

type Data = dict[str, Any]


class Batch(Input):
    product_id: UUID
    product_version: int = Field(ge=1, le=2147483647, strict=True)
    kind: Literal["form", "file"]
    channel: Term = "手动录入"
    rows: list[Data] = Field(default_factory=list, max_length=200)
    filename: str | None = Field(default=None, max_length=200)
    content: str | None = Field(default=None, max_length=2796204)
    mapping: dict[str, str] = Field(default_factory=dict, max_length=64)

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        if self.kind == "file":
            if not self.filename or not self.content or self.rows:
                raise ValueError("Expected file")
        elif not self.rows or self.filename is not None or self.content is not None or self.mapping:
            raise ValueError("Expected form data")
        return self

    async def records(self) -> list[Data]:
        if self.content and self.filename:
            try:
                data = base64.b64decode(self.content, validate=True)
                return await asyncio.to_thread(read_file, self.filename, data, self.mapping)
            except ImportFileError as exc:
                raise Problem(422, "IMPORT_FILE", str(exc)) from exc
            except (ValueError, binascii.Error) as exc:
                raise Problem(422, "BAD_ENCODING", "文件编码无效，请重新选择。") from exc
        return [{"values": entry, "row": i, "error": None} for i, entry in enumerate(self.rows, 1)]


async def current_product(ctx: Business, pid: UUID, version: int) -> Product:
    current = await row(
        ctx.db,
        "SELECT p.version,v.profile FROM products p JOIN product_versions v ON v.workspace_id=p.workspace_id "
        "AND p.id=v.product_id AND p.version=v.version WHERE p.workspace_id=:wid AND p.id=:id",
        wid=ctx.wid,
        id=pid,
    )
    if not current:
        raise missing("产品")
    if current["version"] != version:
        raise changed("产品版本")
    return Product.model_validate(current["profile"])


def assess(ctx: Business, product: Product, signal: Signal, flags: dict[str, bool]) -> Data:
    suggestion = None
    if (
        all(flags[k] for k in ("ai.router", "ai.local", "ai.extract", "lead.role", "lead.match"))
        and not signal.withdrawn
        and (not signal.expires_at or signal.expires_at > ctx.now)
    ):
        facts = product.available_facts(ctx.now) if flags["kb.fact"] else {}
        try:
            proposal = offline_extract(signal.text, facts)
            suggestion = proposal.model_dump() | {"model": "offline-nb-v1"}
        except ModelError as exc:
            suggestion = {"model": "offline-nb-v1", "reason": str(exc)}
    return evaluate(
        product,
        signal,
        ctx.now,
        scoring=flags["lead.score"],
        autopool=flags["lead.autopool"],
        matching=flags["lead.match"],
        role_detection=flags["lead.role"],
        filters=flags["lead.filters"],
        use_facts=flags["kb.fact"],
        use_profile=flags["kb.icp"],
        suggestion=suggestion,
    )


async def save_assessment(
    ctx: Business, pid: UUID, version: int, signal_id: UUID, signal: Signal, result: Data
) -> Data:
    params = {
        "wid": ctx.wid,
        "pid": pid,
        "pv": version,
        "sid": signal_id,
        "rev": signal.revision,
        "result": serialized(result),
    }
    current = await row(
        ctx.db,
        "INSERT INTO leads(workspace_id,id,product_id,product_version,signal_id,revision,version,status,grade,score,result) "
        "VALUES (:wid,:id,:pid,:pv,:sid,:rev,1,:status,:grade,:score,CAST(:result AS jsonb)) "
        "ON CONFLICT(workspace_id,product_id,signal_id) DO UPDATE SET product_version=:pv,revision=:rev,"
        "version=leads.version+1,status=:status,grade=:grade,score=:score,result=EXCLUDED.result,"
        "updated_at=clock_timestamp(),reviewed=false RETURNING id,version",
        **params,
        id=uuid4(),
        status=result["status"],
        grade=result["grade"],
        score=result["score"],
    )
    assert current
    await ctx.write(
        "INSERT INTO lead_assessments(workspace_id,lead_id,version,actor_id,product_id,product_version,"
        "signal_id,revision,feature_version,result) "
        "VALUES(:wid,:id,:v,:actor,:pid,:pv,:sid,:rev,:fv,CAST(:result AS jsonb))",
        **params,
        actor=ctx.actor,
        fv=ctx.ws.data["feature_version"],
        id=current["id"],
        v=current["version"],
    )
    await ctx.event(
        "lead.assessed.v1",
        current["id"],
        current["version"],
        status=result["status"],
        product_id=pid,
    )
    return {
        "lead_id": current["id"],
        "version": current["version"],
        **{k: result[k] for k in ("status", "score", "grade", "reason")},
    }


async def normalize(ctx: Business, batch: Batch, values: Data) -> Signal:
    raw = {"channel": batch.channel, **values}
    if not raw.get("external_id"):
        if raw.get("withdrawn") or raw.get("revision", 1) != 1:
            raise ValueError("更正和撤销必须使用原外部编号")
        raw["external_id"] = (
            "local-"
            + fingerprint(
                {k: raw.get(k) for k in ("text", "url", "author", "customer", "published_at")}
            )[:40]
        )
    if raw.get("withdrawn") is True and not raw.get("text"):
        partial = Signal.model_validate(raw | {"text": "撤销"})
        latest = await row(
            ctx.db,
            "SELECT r.body FROM signals s JOIN signal_revisions r ON s.workspace_id=r.workspace_id "
            "AND s.id=r.signal_id AND s.revision=r.revision WHERE s.workspace_id=:wid AND s.channel=:ch "
            "AND s.account=:acct AND s.external_id=:ext",
            wid=ctx.wid,
            ch=partial.channel,
            acct=partial.account or "",
            ext=partial.external_id,
        )
        if not latest:
            raise ValueError("未找到撤销对象")
        raw = latest["body"] | raw
    return Signal.model_validate(raw)


async def intake_record(
    ctx: Business, batch: Batch, batch_id: UUID, product: Product, signal: Signal, kind: str
) -> Data:
    pid = batch.product_id
    enabled = ctx.flags(signal)
    if not enabled["source." + kind] or not enabled["kb.products"]:
        if kind == "hook":
            raise Problem(403, "FEATURE_OFF", "回调已停用。")
        return {"state": "error", "reason": "此范围的数据来源或产品目录未启用"}
    src = await row(
        ctx.db,
        "SELECT s.id,s.revision,r.fingerprint,l.id AS lead_id,l.revision AS assessed "
        "FROM signals s JOIN signal_revisions r ON s.workspace_id=r.workspace_id AND s.id=r.signal_id "
        "AND s.revision=r.revision LEFT JOIN leads l ON s.workspace_id=l.workspace_id AND s.id=l.signal_id "
        "AND l.product_id=:pid WHERE s.workspace_id=:wid AND s.channel=:ch AND s.account=:acct AND s.external_id=:ext",
        wid=ctx.wid,
        pid=pid,
        ch=signal.channel,
        acct=signal.account or "",
        ext=signal.external_id,
    )
    sid = src["id"] if src else uuid4()
    data = signal.model_dump(mode="json")
    digest = fingerprint(data)
    rev = signal.revision
    if src and rev < src["revision"]:
        return {"state": "stale", "reason": "已有更新修订"}
    if src and rev == src["revision"]:
        if digest != src["fingerprint"]:
            return {
                "state": "conflict",
                "reason": "同一来源编号和修订号对应不同内容，请核实后递增修订号",
            }
        if src["assessed"] == rev:
            return {
                "state": "duplicate",
                "lead_id": src["lead_id"],
                "reason": "该产品已处理同一修订",
            }
    else:
        if src and not enabled["source.change"] and not signal.withdrawn:
            return {"state": "error", "reason": "来源变更处理未启用"}
        await ctx.write(
            "INSERT INTO signals(workspace_id,id,channel,account,external_id,revision) "
            "VALUES(:wid,:id,:ch,:acct,:ext,:rev) ON CONFLICT(workspace_id,id) "
            "DO UPDATE SET revision=:rev",
            id=sid,
            ch=signal.channel,
            acct=signal.account or "",
            ext=signal.external_id,
            rev=rev,
        )
        await ctx.write(
            "INSERT INTO signal_revisions(workspace_id,signal_id,revision,batch_id,fingerprint,body,"
            "expires_at,withdrawn) VALUES(:wid,:sid,:rev,:batch,:digest,CAST(:data AS jsonb),:exp,:withdrawn)",
            sid=sid,
            rev=rev,
            batch=batch_id,
            digest=digest,
            data=serialized(data),
            exp=signal.expires_at,
            withdrawn=signal.withdrawn,
        )
        await ctx.event("signal.captured.v1", sid, rev, batch_id=batch_id, purpose="demand_review")
    result = assess(ctx, product, signal, enabled)
    saved = await save_assessment(ctx, pid, batch.product_version, sid, signal, result)
    return saved | {"state": "updated" if src and src["lead_id"] else "created"}


async def ingest(ctx: Business, batch: Batch, *, preview: bool = False, hook: bool = False) -> Data:
    ctx.ws.require("acquisition.write")
    kind = "hook" if hook else batch.kind
    product = await current_product(ctx, batch.product_id, batch.product_version)
    entries = await batch.records()
    bid = uuid4()
    results: list[Data] = []
    gate_seen = False
    for entry in entries:
        output: Data
        if entry["error"]:
            output = {"state": "error", "reason": entry["error"]}
        else:
            try:
                signal = await normalize(ctx, batch, entry["values"])
            except ValidationError as exc:
                field = str(exc.errors(include_input=False)[0]["loc"][0])
                output = {
                    "state": "error",
                    "reason": "请核对字段 " + field
                    if field in Signal.model_fields
                    else "包含未知字段",
                }
            except ValueError:
                output = {"state": "error", "reason": "请检查原外部编号和修订信息"}
            else:
                output = await intake_record(ctx, batch, bid, product, signal, kind)
                gate_seen |= output["state"] != "error"
                output["channel"] = signal.channel
                output["external_id"] = signal.external_id
                if preview:
                    output["excerpt"] = signal.text[:120]
                    output.pop("lead_id", None)
        results.append({"row": entry["row"], **output})
    if not gate_seen:
        ctx.require("source." + kind, "kb.products")
    counts = dict(Counter(r["state"] for r in results))
    report = {"rows": results, "counts": counts}
    if preview:
        return report
    await ctx.write(
        "INSERT INTO import_batches(workspace_id,id,actor_id,kind,product_id,product_version,report) "
        "VALUES(:wid,:id,:actor,:kind,:pid,:pv,CAST(:report AS jsonb))",
        id=bid,
        actor=ctx.actor,
        kind=kind,
        pid=batch.product_id,
        pv=batch.product_version,
        report=serialized(report),
    )
    await ctx.log(
        "source.imported", f"处理 {len(entries)} 条需求", batch_id=bid, counts=counts, source=kind
    )
    return {"id": bid, **report}
