"""A lead identifies one product and one source. New evidence never rewrites history."""

import base64
import binascii
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import Field

from marketing_platform.api.dependencies import Problem
from marketing_platform.application.business import Business, changed, missing, public, serialized
from marketing_platform.application.intake import assess, current_product, save_assessment
from marketing_platform.db import row, rows
from marketing_platform.domain.acquisition import Input, SafeText, Signal
from marketing_platform.security import local_time

type Data = dict[str, Any]
type Status = Literal["pending", "valid", "missing", "excluded", "expired"]
type Grade = Literal["S", "A", "B", "C", "D"]


class Expected(Input):
    version: int = Field(strict=True, ge=1, le=2147483647)


class Review(Expected):
    status: Literal["pending", "valid", "missing", "excluded"]
    note: SafeText


class Reanalyze(Expected):
    product_version: int = Field(strict=True, ge=1, le=2147483647)


# Date expiry and corrections must take effect even when no background job is running.
# Join via workspace keys throughout. A withdrawn revision invalidates every product.
CURRENT = """
 SELECT l.*,s.channel,s.external_id,s.account,s.revision AS latest_revision,
    r.body AS signal,p.version AS latest_product,pv.profile->>'name' AS product,
    d.id AS deal_id,d.stage,d.next_at,
    (s.revision<>l.revision OR p.version<>l.product_version OR EXISTS (
      SELECT 1 FROM jsonb_array_elements(pv.profile->'facts') WITH ORDINALITY f(fact,n)
      WHERE jsonb_exists(l.result->'fact_ids', 'f'||f.n)
      AND (f.fact->>'expires_on')::date<CURRENT_DATE
    )) AS outdated,
    (r.withdrawn OR COALESCE(r.expires_at<=now(),false)) AS inactive
 FROM leads l
 JOIN signals s ON (l.workspace_id,l.signal_id)=(s.workspace_id,s.id)
 JOIN signal_revisions r ON (s.workspace_id,s.id,s.revision)=(r.workspace_id,r.signal_id,r.revision)
 JOIN products p ON (l.workspace_id,l.product_id)=(p.workspace_id,p.id)
 JOIN product_versions pv ON (l.workspace_id,l.product_id,l.product_version)=(pv.workspace_id,pv.product_id,pv.version)
 LEFT JOIN deals d ON (l.workspace_id,l.id)=(d.workspace_id,d.lead_id)
 WHERE l.workspace_id=:wid
"""
LIVE = (
    """
 WITH evidence AS ("""
    + CURRENT
    + """), live AS (
 SELECT *, CASE WHEN inactive THEN 'expired' WHEN outdated THEN 'pending' ELSE status END AS active_status,
   CASE WHEN NOT inactive AND NOT outdated THEN score END AS active_score,
   CASE WHEN NOT inactive AND NOT outdated THEN grade END AS active_grade FROM evidence
 )
"""
)
SUMMARY = """
 id,product_id,product_version,product,version,latest_product,channel,account,external_id,
 latest_revision,revision,outdated,active_status AS status,active_grade AS grade,active_score AS score,
 reviewed,updated_at,created_at,signal->>'author' AS author,signal->>'customer' AS customer,
 signal->>'published_at' AS published_at,left(signal->>'text',180) AS excerpt,
 CASE WHEN inactive THEN '来源已撤销或过期' WHEN outdated THEN '证据或产品版本变化，请重新分析'
      WHEN reviewed THEN '已人工复核' ELSE result->>'reason' END AS reason,
 result->>'role' AS role,result->>'intent' AS intent,deal_id,stage,next_at
"""


def rank_cursor(last: Data) -> str:
    value = f"{last['rank']}|{last['rank_score']}|{local_time(last['updated_at'])}|{last['id']}"
    return base64.urlsafe_b64encode(value.encode()).decode()


def page_cursor(cursor: str) -> Data:
    try:
        raw = base64.b64decode(cursor, altchars=b"-_", validate=True).decode("ascii")
        bucket, points, stamp, uid = raw.split("|")
        at = datetime.fromisoformat(stamp)
        if at.tzinfo is None or not 0 <= int(bucket) <= 4 or not -1 <= int(points) <= 100:
            raise ValueError
        return {"bucket": int(bucket), "points": int(points), "stamp": at, "uid": UUID(uid)}
    except (ValueError, binascii.Error, OverflowError) as exc:
        raise Problem(422, "BAD_CURSOR", "分页标记无效，请返回第一页。") from exc


async def inbox(
    ctx: Business,
    *,
    product_id: UUID | None,
    channel: str | None,
    grade: Grade | None,
    status: Status | None,
    q: str | None,
    limit: int,
    cursor: str | None,
    priority: bool = False,
) -> Data:
    params: Data = {"wid": ctx.wid, "limit": limit + 1}
    clauses = []
    for col, value in [
        ("product_id", product_id),
        ("channel", channel),
        ("active_grade", grade),
        ("active_status", status),
    ]:
        if value is not None:
            clauses.append(f"{col}=:{col}")
            params[col] = value
    if priority:
        clauses.append("active_status='valid' AND active_grade IN ('S','A') AND deal_id IS NULL")
    if q:
        clauses.append(
            "strpos(lower(concat_ws(' ',signal->>'text',signal->>'author',signal->>'customer',external_id,product)),lower(:q))>0"
        )
        params["q"] = q
    if cursor:
        params.update(page_cursor(cursor))
        clauses.append("(rank,rank_score,updated_at,id)<(:bucket,:points,:stamp,:uid)")
    query = (
        LIVE
        + """, ranked AS (
        SELECT *,CASE active_status WHEN 'valid' THEN 4 WHEN 'pending' THEN 3
        WHEN 'missing' THEN 2 WHEN 'excluded' THEN 1 ELSE 0 END AS rank,
        COALESCE(active_score,-1) AS rank_score FROM live
    ) SELECT """
        + SUMMARY
        + ",rank,rank_score FROM ranked "
    )
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY rank DESC,rank_score DESC,updated_at DESC,id DESC LIMIT :limit"
    listing = await rows(ctx.db, query, **params)
    after = rank_cursor(listing[limit - 1]) if len(listing) > limit else None
    for item in listing:
        item.pop("rank")
        item.pop("rank_score")
    return public({"items": listing[:limit], "next": after})


async def find_lead(ctx: Business, uid: UUID, version: int | None = None) -> Data:
    item = await row(
        ctx.db,
        LIVE + " SELECT " + SUMMARY + ",signal,result,signal_id,inactive FROM live WHERE id=:uid",
        wid=ctx.wid,
        uid=uid,
    )
    if not item:
        raise missing("线索")
    if version is not None and item["version"] != version:
        raise changed("线索")
    return item


async def details(ctx: Business, uid: UUID) -> Data:
    item = await find_lead(ctx, uid)
    params = {"wid": ctx.wid, "uid": uid}
    item["revisions"] = await rows(
        ctx.db,
        "SELECT revision,body,created_at,batch_id FROM signal_revisions WHERE workspace_id=:wid "
        "AND signal_id=:sid ORDER BY revision DESC",
        wid=ctx.wid,
        sid=item["signal_id"],
    )
    item["assessments"] = await rows(
        ctx.db,
        "SELECT a.version,a.revision,a.product_version,a.created_at,a.feature_version,a.result,"
        "v.profile AS product FROM lead_assessments a JOIN product_versions v "
        "ON (a.workspace_id,a.product_id,a.product_version)=(v.workspace_id,v.product_id,v.version) "
        "WHERE a.workspace_id=:wid AND a.lead_id=:uid ORDER BY a.version DESC",
        **params,
    )
    item["events"] = await rows(
        ctx.db,
        "SELECT e.id,e.kind,e.details,e.created_at,a.username FROM lead_events e JOIN accounts a ON "
        "a.id=e.actor_id WHERE workspace_id=:wid AND lead_id=:uid ORDER BY e.id DESC",
        **params,
    )
    item["jobs"] = await rows(
        ctx.db,
        "SELECT id,lead_version,endpoint,model,state,reason,output,created_at,updated_at FROM model_jobs "
        "WHERE workspace_id=:wid AND lead_id=:uid ORDER BY created_at DESC LIMIT 20",
        **params,
    )
    if item["deal_id"]:
        item["deal"] = await row(
            ctx.db,
            "SELECT d.id,d.stage,d.version,d.amount,d.next_at,c.id AS customer_id,c.name AS customer,c.profile "
            "FROM deals d JOIN sales_customers c ON (d.workspace_id,d.customer_id)=(c.workspace_id,c.id) "
            "WHERE d.workspace_id=:wid AND d.lead_id=:uid",
            **params,
        )
    return public(item)


async def history(ctx: Business, uid: UUID, kind: str, **details: Any) -> None:
    await ctx.write(
        "INSERT INTO lead_events(workspace_id,lead_id,actor_id,kind,details) "
        "VALUES(:wid,:uid,:actor,:kind,CAST(:details AS jsonb))",
        uid=uid,
        actor=ctx.actor,
        kind=kind,
        details=serialized(details),
    )


async def review(ctx: Business, uid: UUID, body: Review) -> Data:
    item = await find_lead(ctx, uid, body.version)
    ctx.require("kb.products", signal=Signal.model_validate(item["signal"]))
    if item["outdated"] or item["inactive"]:
        raise Problem(409, "STALE_EVIDENCE", "证据已过期或有更新，请核对最新修订。")
    if body.status == "valid" and item["result"]["status"] in ("missing", "excluded", "expired"):
        raise Problem(409, "UNMET", "请先更正来源或产品约束并重新分析。")
    if body.status == "valid" and item["result"]["role"] != "buyer":
        raise Problem(409, "ROLE_UNKNOWN", "未确认买方意向，请补充原文并重新分析。")
    await ctx.write(
        "UPDATE leads SET status=:status,version=version+1,reviewed=true,updated_at=clock_timestamp() "
        "WHERE workspace_id=:wid AND id=:id",
        id=uid,
        status=body.status,
    )
    await history(
        ctx,
        uid,
        "review",
        previous=item["status"],
        status=body.status,
        note=body.note,
        version=body.version + 1,
    )
    await ctx.log("lead.reviewed", "已复核线索", lead_id=uid, status=body.status)
    await ctx.event("lead.reviewed.v1", uid, body.version + 1, status=body.status)
    return {"id": uid, "version": body.version + 1, "status": body.status}


async def reanalyze(ctx: Business, uid: UUID, body: Reanalyze) -> Data:
    item = await find_lead(ctx, uid, body.version)
    signal = Signal.model_validate(item["signal"])
    ctx.require("kb.products", "lead.match", signal=signal)
    product = await current_product(ctx, item["product_id"], body.product_version)
    result = assess(ctx, product, signal, ctx.flags(signal))
    saved = await save_assessment(
        ctx, item["product_id"], body.product_version, item["signal_id"], signal, result
    )
    await ctx.log(
        "lead.analyzed", "按当前产品与来源重新分析", lead_id=uid, revision=signal.revision
    )
    return saved
