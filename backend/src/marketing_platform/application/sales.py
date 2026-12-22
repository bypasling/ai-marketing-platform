"""Explicit account association and independent opportunities. Money is CNY decimal."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Any, Literal, Self
from uuid import UUID, uuid4

from pydantic import AfterValidator, AwareDatetime, Field, model_validator

from marketing_platform.api.dependencies import Problem
from marketing_platform.application.business import Business, changed, missing, public
from marketing_platform.application.leads import LIVE, Expected, find_lead, history
from marketing_platform.db import row, rows
from marketing_platform.domain.acquisition import SafeText, Signal, checked
from marketing_platform.security import BEIJING

type Stage = Literal["initial", "demo", "quoted", "negotiation", "won", "lost"]
type Money = Annotated[Decimal, Field(ge=0, decimal_places=2, max_digits=15)]
type Data = dict[str, Any]


class Note(Expected):
    note: SafeText
    amount: Money | None = None
    next_at: AwareDatetime | None = None


class Opportunity(Note):
    lead_id: UUID
    customer_id: UUID | None = None
    customer: Annotated[str, Field(max_length=160), AfterValidator(checked)] | None = None
    profile: str = Field(default="", max_length=600, pattern=r"^[^\x00]*$")

    @model_validator(mode="after")
    def single_customer(self) -> Self:
        if bool(self.customer_id) == bool(self.customer) or (self.customer_id and self.profile):
            raise ValueError("Select or create one customer")
        return self


class Followup(Note):
    stage: Stage


def check_sales(ctx: Business, item: Data, upcoming: datetime | None) -> None:
    signal = Signal.model_validate(item["signal"])
    ctx.require("crm.deal", "crm.account", signal=signal)
    if upcoming:
        ctx.require("crm.task", signal=signal)
        if upcoming <= ctx.now:
            raise Problem(422, "FOLLOWUP_DATE", "下次跟进时间须晚于当前时间。")
    if item["status"] != "valid":
        raise Problem(409, "NOT_QUALIFIED", "请先核实当前线索有效，已失效的来源无法新建销售机会。")


async def create_deal(ctx: Business, body: Opportunity) -> Data:
    item = await find_lead(ctx, body.lead_id, body.version)
    check_sales(ctx, item, body.next_at)
    if item["deal_id"]:
        raise Problem(409, "EXISTS", "该线索已有销售机会。")
    if body.customer_id:
        customer = body.customer_id
        if not await row(
            ctx.db,
            "SELECT 1 FROM sales_customers WHERE workspace_id=:wid AND id=:id",
            wid=ctx.wid,
            id=customer,
        ):
            raise missing("客户")
    else:
        customer = uuid4()
        await ctx.write(
            "INSERT INTO sales_customers(workspace_id,id,name,profile) VALUES(:wid,:id,:name,:profile)",
            id=customer,
            name=body.customer,
            profile=body.profile,
        )
    uid = uuid4()
    await ctx.write(
        "INSERT INTO deals(workspace_id,id,customer_id,lead_id,stage,owner_id,amount,next_at,version) "
        "VALUES(:wid,:id,:cid,:lid,'initial',:actor,:amount,:next,1)",
        id=uid,
        cid=customer,
        lid=body.lead_id,
        actor=ctx.actor,
        amount=body.amount,
        next=body.next_at,
    )
    await history(
        ctx,
        body.lead_id,
        "opened",
        deal_id=uid,
        customer_id=customer,
        note=body.note,
        amount=body.amount,
        stage="initial",
        next_at=body.next_at,
    )
    await ctx.event("deal.opened.v1", uid, 1, lead_id=body.lead_id)
    await ctx.log("deal.opened", "创建销售机会", deal_id=uid, lead_id=body.lead_id)
    return {"id": uid, "customer_id": customer, "stage": "initial", "version": 1}


async def follow(ctx: Business, uid: UUID, body: Followup) -> Data:
    deal = await row(
        ctx.db, "SELECT * FROM deals WHERE workspace_id=:wid AND id=:id", wid=ctx.wid, id=uid
    )
    if not deal:
        raise missing("销售机会")
    if deal["version"] != body.version:
        raise changed("销售机会")
    if deal["stage"] in ("won", "lost"):
        raise Problem(409, "CLOSED", "该机会已结束。")
    if body.stage in ("won", "lost") and body.next_at:
        raise Problem(422, "STAGE", "结束机会时请清空下次跟进时间。")
    item = await find_lead(ctx, deal["lead_id"])
    if body.stage == "lost":
        ctx.require("crm.deal", signal=Signal.model_validate(item["signal"]))
    else:
        check_sales(ctx, item, body.next_at)
    amount = body.amount if body.amount is not None else deal["amount"]
    if body.stage == "won" and amount is None:
        raise Problem(422, "AMOUNT", "赢单前请填写成交金额。")
    await ctx.write(
        "UPDATE deals SET stage=:stage,version=version+1,amount=:amount,next_at=:next,"
        "updated_at=clock_timestamp() WHERE workspace_id=:wid AND id=:id",
        id=uid,
        stage=body.stage,
        amount=amount,
        next=body.next_at,
    )
    await history(
        ctx,
        deal["lead_id"],
        "followup",
        deal_id=uid,
        note=body.note,
        stage=body.stage,
        previous=deal["stage"],
        amount=amount,
        next_at=body.next_at,
    )
    await ctx.log("deal.updated", "已记录跟进", deal_id=uid, stage=body.stage)
    await ctx.event("deal.updated.v1", uid, body.version + 1, stage=body.stage)
    return {"id": uid, "version": body.version + 1, "stage": body.stage}


async def customers(ctx: Business) -> list[Data]:
    ctx.require("crm.account")
    return public(
        await rows(
            ctx.db,
            "SELECT c.id,c.name,c.profile,count(d.id) AS deals,c.created_at FROM sales_customers c "
            "LEFT JOIN deals d ON (c.workspace_id,c.id)=(d.workspace_id,d.customer_id) "
            "WHERE c.workspace_id=:wid GROUP BY c.workspace_id,c.id ORDER BY c.created_at DESC,c.id",
            wid=ctx.wid,
        )
    )


async def pipeline(
    ctx: Business,
    *,
    stage: Stage | None,
    active: bool,
    limit: int,
    offset: int,
    customer_id: UUID | None,
    product_id: UUID | None,
) -> Data:
    ctx.require("crm.deal", "crm.account")
    params: Data = {"wid": ctx.wid, "limit": limit + 1, "skip": offset}
    query = (
        LIVE
        + """
       SELECT d.id,d.lead_id,d.customer_id,d.version,d.stage,d.amount,d.next_at,d.updated_at,
        c.name AS customer,l.active_status AS status,l.product,l.channel,l.active_score AS score,
        a.username, left(l.signal->>'text',120) AS excerpt
       FROM deals d JOIN live l ON d.lead_id=l.id AND d.workspace_id=l.workspace_id
       JOIN sales_customers c ON (d.workspace_id,d.customer_id)=(c.workspace_id,c.id)
       JOIN accounts a ON a.id=d.owner_id WHERE d.workspace_id=:wid"""
    )
    if stage:
        query += " AND d.stage=:stage"
        params["stage"] = stage
    if active:
        query += " AND d.stage NOT IN ('won','lost') AND l.active_status='valid'"
    if customer_id:
        query += " AND d.customer_id=:customer"
        params["customer"] = customer_id
    if product_id:
        query += " AND l.product_id=:product"
        params["product"] = product_id
    query += " ORDER BY (d.stage IN ('won','lost')),d.next_at NULLS LAST,d.updated_at DESC,d.id LIMIT :limit OFFSET :skip"
    items = await rows(ctx.db, query, **params)
    return public({"items": items[:limit], "more": len(items) > limit})


async def funnel(
    ctx: Business, start: date | None, end: date | None, product_id: UUID | None
) -> Data:
    ctx.require("report.funnel")
    if (start and end and end < start) or end == date.max:
        raise Problem(422, "RANGE", "请检查日期范围。")
    params: Data = {"wid": ctx.wid}
    filters = []
    if start:
        filters.append("l.created_at>=:start")
        params["start"] = datetime.combine(start, datetime.min.time(), BEIJING)
    if end:
        filters.append("l.created_at<:end")
        params["end"] = datetime.combine(end + timedelta(days=1), datetime.min.time(), BEIJING)
    if product_id:
        filters.append("l.product_id=:pid")
        params["pid"] = product_id
    where = " AND ".join(filters) or "true"
    # Cohort = product/signal pair, never a revision or follow-up. Won is not cash received.
    query = (
        LIVE
        + """
       SELECT l.channel,count(*) AS discovered,
       count(*) FILTER (WHERE l.active_status='valid' OR (l.active_status IN ('missing','pending')
            AND NOT l.outdated AND jsonb_array_length(l.result->'terms')>0 AND l.result->>'role'='buyer')) AS matched,
       count(*) FILTER (WHERE l.active_status='valid') AS valid,
       count(*) FILTER (WHERE l.active_status='valid' AND l.deal_id IS NOT NULL) AS followed,
       count(*) FILTER (WHERE l.active_status='valid' AND l.stage='won') AS won,
       COALESCE(sum(d.amount) FILTER (WHERE l.active_status='valid' AND l.stage='won'),0) AS amount
       FROM live l LEFT JOIN deals d ON d.workspace_id=l.workspace_id AND l.deal_id=d.id
       WHERE """
        + where
        + " GROUP BY GROUPING SETS ((l.channel),()) ORDER BY discovered DESC,l.channel"
    )
    values = await rows(ctx.db, query, **params)
    for entry in values:
        entry["amount"] = format(entry["amount"], ".2f")
        entry["valid_rate"] = (
            round(100 * entry["valid"] / entry["discovered"], 2) if entry["discovered"] else None
        )
        entry["win_rate"] = (
            round(100 * entry["won"] / entry["valid"], 2) if entry["valid"] else None
        )
    return {
        "total": next(e for e in values if e["channel"] is None),
        "channels": [e for e in values if e["channel"] is not None],
    }
