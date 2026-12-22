"""Session-scoped product, acquisition inbox and sales contracts."""

from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request

from marketing_platform.api.dependencies import Scope
from marketing_platform.application import leads, model_jobs, sales
from marketing_platform.application.business import PRESET, Business, missing, public, serialized
from marketing_platform.application.intake import Batch, assess, current_product, ingest
from marketing_platform.db import row, rows
from marketing_platform.domain.acquisition import Product, Signal
from marketing_platform.security import BEIJING

router = APIRouter(prefix="/api/v1", tags=["acquisition"])


async def business(request: Request, ws: Scope) -> Business:
    ws.require("acquisition.read")
    if request.method != "GET":
        ws.require("acquisition.write")
    return Business(ws, request.app.state.settings, datetime.now(BEIJING))


type Context = Annotated[Business, Depends(business, scope="function")]
type Key = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9._:-]{1,128}$")]
type PageSize = Annotated[int, Query(ge=1, le=100)]
type Data = dict[str, Any]


@router.get("/acquisition")
async def capabilities(ctx: Context):
    return {
        "preset": PRESET,
        "enabled": ctx.flags(),
        "version": ctx.ws.data["feature_version"],
        "sources": [
            {
                "name": name,
                "product_id": src.product_id,
                "channel": src.channel,
                "account": src.account,
            }
            for name, src in ctx.settings.hook_sources.items()
            if src.workspace_id == ctx.wid
        ],
    }


@router.get("/products")
async def products(ctx: Context):
    return public(
        await rows(
            ctx.db,
            "SELECT p.id,p.version,v.profile,v.created_at FROM products p JOIN product_versions v "
            "ON (p.workspace_id,p.id,p.version)=(v.workspace_id,v.product_id,v.version) "
            "WHERE p.workspace_id=:wid ORDER BY v.created_at DESC,p.id",
            wid=ctx.wid,
        )
    )


@router.get("/products/{pid}/versions")
async def product_versions(pid: UUID, ctx: Context):
    versions = await rows(
        ctx.db,
        "SELECT version,profile,created_at FROM product_versions WHERE "
        "workspace_id=:wid AND product_id=:pid ORDER BY version DESC",
        wid=ctx.wid,
        pid=pid,
    )
    if not versions:
        raise missing("产品")
    return public(versions)


class ProductChange(leads.Expected):
    profile: Product


def check_product(ctx: Business, product: Product) -> None:
    ctx.require("kb.products")
    if product.facts:
        ctx.require("kb.fact")
    if (
        product.industries
        or product.roles
        or product.regions
        or product.excluded
        or product.minimum
        or product.maximum
        or product.size_required
    ):
        ctx.require("kb.icp")


async def persist_product(ctx: Business, product: Product, uid: UUID, previous: int = 0) -> Data:
    check_product(ctx, product)
    if previous:
        await current_product(ctx, uid, previous)
        await ctx.write(
            "UPDATE products SET version=version+1 WHERE workspace_id=:wid AND id=:pid", pid=uid
        )
    else:
        await ctx.write(
            "INSERT INTO products(workspace_id,id,version) VALUES(:wid,:pid,1)", pid=uid
        )
    await ctx.write(
        "INSERT INTO product_versions(workspace_id,product_id,version,actor_id,profile) VALUES"
        "(:wid,:pid,:version,:aid,CAST(:profile AS jsonb))",
        pid=uid,
        version=previous + 1,
        aid=ctx.actor,
        profile=serialized(product.model_dump(mode="json")),
    )
    await ctx.log("product.saved", f"已保存产品版本 v{previous + 1}", product_id=uid)
    await ctx.event("product.saved.v1", uid, previous + 1)
    return {"id": uid, "version": previous + 1}


@router.post("/products", status_code=201)
async def create_product(body: Product, ctx: Context, key: Key):
    return await ctx.once("products", key, body, lambda: persist_product(ctx, body, uuid4()))


@router.post("/products/{pid}/versions", status_code=201)
async def update_product(pid: UUID, body: ProductChange, ctx: Context, key: Key):
    return await ctx.once(
        f"products/{pid}/versions",
        key,
        body,
        lambda: persist_product(ctx, body.profile, pid, body.version),
    )


@router.post("/products/{pid}/preview")
async def preview_product(pid: UUID, body: ProductChange, ctx: Context):
    check_product(ctx, body.profile)
    await current_product(ctx, pid, body.version)
    samples = await rows(
        ctx.db,
        leads.LIVE + " SELECT id,signal,active_score AS before,active_status AS previous "
        "FROM live WHERE product_id=:pid ORDER BY updated_at DESC,id DESC LIMIT 50",
        wid=ctx.wid,
        pid=pid,
    )
    comparison = []
    for sample in samples:
        signal = Signal.model_validate(sample.pop("signal"))
        decision = assess(ctx, body.profile, signal, ctx.flags(signal))
        comparison.append(
            sample
            | {"text": signal.text[:80], "after": decision["score"], "status": decision["status"]}
        )
    return public(
        {
            "items": sorted(
                comparison, key=lambda item: -(item["after"] if item["after"] is not None else -1)
            )
        }
    )


@router.post("/imports/preview")
async def preview_batch(body: Batch, ctx: Context):
    # Run the exact same path. A savepoint models duplicates and corrections inside
    # a single file, then discards every row. No model HTTP calls occur in intake.
    trial = await ctx.db.begin_nested()
    try:
        return await ingest(ctx, body, preview=True)
    finally:
        await trial.rollback()


@router.post("/imports")
async def import_batch(body: Batch, ctx: Context, key: Key):
    return await ctx.once("imports", key, body, lambda: ingest(ctx, body))


@router.get("/imports")
async def recent_batches(ctx: Context, limit: PageSize = 20):
    return public(
        await rows(
            ctx.db,
            "SELECT b.id,b.product_id,b.product_version,v.profile->>'name' AS product,b.created_at,"
            "b.kind,b.report->'counts' AS counts FROM import_batches b JOIN product_versions v "
            "ON (b.workspace_id,b.product_id,b.product_version)=(v.workspace_id,v.product_id,v.version) "
            "WHERE b.workspace_id=:wid ORDER BY b.created_at DESC,b.id LIMIT :limit",
            wid=ctx.wid,
            limit=limit,
        )
    )


@router.get("/imports/{bid}")
async def batch_report(bid: UUID, ctx: Context):
    report = await row(
        ctx.db,
        "SELECT report FROM import_batches WHERE workspace_id=:wid AND id=:bid",
        wid=ctx.wid,
        bid=bid,
    )
    if not report:
        raise missing("导入批次")
    return {"id": bid, **report["report"]}


@router.get("/leads")
async def inbox(
    ctx: Context,
    product_id: UUID | None = None,
    channel: Annotated[str | None, Query(max_length=60, pattern=r"^[^\x00]*$")] = None,
    grade: leads.Grade | None = None,
    status: leads.Status | None = None,
    q: Annotated[str | None, Query(max_length=120, pattern=r"^[^\x00]*$")] = None,
    limit: PageSize = 30,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
    priority: bool = False,
):
    return await leads.inbox(
        ctx,
        product_id=product_id,
        channel=channel,
        grade=grade,
        status=status,
        q=q,
        limit=limit,
        cursor=cursor,
        priority=priority,
    )


@router.get("/leads/{uid}")
async def lead(uid: UUID, ctx: Context):
    return await leads.details(ctx, uid)


@router.post("/leads/{uid}/reviews")
async def review(uid: UUID, body: leads.Review, ctx: Context, key: Key):
    return await ctx.once(f"leads/{uid}/reviews", key, body, lambda: leads.review(ctx, uid, body))


@router.post("/leads/{uid}/reanalyze")
async def reanalyze(uid: UUID, body: leads.Reanalyze, ctx: Context, key: Key):
    return await ctx.once(
        f"leads/{uid}/reanalyze", key, body, lambda: leads.reanalyze(ctx, uid, body)
    )


@router.get("/customers")
async def list_customers(ctx: Context):
    return await sales.customers(ctx)


@router.post("/deals", status_code=201)
async def opportunity(body: sales.Opportunity, ctx: Context, key: Key):
    return await ctx.once("deals", key, body, lambda: sales.create_deal(ctx, body))


@router.post("/deals/{uid}/followups")
async def followup(uid: UUID, body: sales.Followup, ctx: Context, key: Key):
    return await ctx.once(f"deals/{uid}/followups", key, body, lambda: sales.follow(ctx, uid, body))


@router.get("/deals")
async def pipeline(
    ctx: Context,
    stage: sales.Stage | None = None,
    active: bool = False,
    limit: PageSize = 40,
    offset: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
    customer_id: UUID | None = None,
    product_id: UUID | None = None,
):
    return await sales.pipeline(
        ctx,
        stage=stage,
        active=active,
        limit=limit,
        offset=offset,
        customer_id=customer_id,
        product_id=product_id,
    )


@router.get("/reports/funnel")
async def funnel(
    ctx: Context, start: date | None = None, end: date | None = None, product_id: UUID | None = None
):
    return await sales.funnel(ctx, start, end, product_id)


@router.get("/acquisition/events")
async def changes(
    ctx: Context, after: Annotated[int, Query(ge=0, le=2**63 - 1)] = 0, limit: PageSize = 50
):
    """Pull committed events by sequence. No original text, customer fields or endpoint secrets."""
    return public(
        await rows(
            ctx.db,
            "SELECT id,event_type,aggregate_id,version,payload,created_at FROM outbox WHERE workspace_id=:wid "
            "AND id>:after ORDER BY id LIMIT :limit",
            wid=ctx.wid,
            after=after,
            limit=limit,
        )
    )


@router.get("/models")
async def model_catalog(ctx: Context):
    return model_jobs.catalog(ctx)


@router.post("/leads/{uid}/model-jobs", status_code=202)
async def submit_model_job(
    uid: UUID,
    body: model_jobs.ModelRequest,
    ctx: Context,
    key: Key,
    request: Request,
    tasks: BackgroundTasks,
):
    async def schedule() -> Data:
        job = await model_jobs.queue(ctx, uid, body)
        tasks.add_task(
            model_jobs.process, request.app.state.engine, ctx.settings, ctx.wid, job["id"]
        )
        return job

    return await ctx.once(f"leads/{uid}/model-jobs", key, body, schedule)


@router.get("/model-jobs/{uid}")
async def model_job(uid: UUID, ctx: Context):
    return await model_jobs.get_job(ctx, uid)
