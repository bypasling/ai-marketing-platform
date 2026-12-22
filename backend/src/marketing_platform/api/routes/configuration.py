"""Persistent workspace configuration. The existing offline evaluate route is separate."""

from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response

from marketing_platform.api.dependencies import Problem, Scope, Workspace
from marketing_platform.application.configuration import commit_revision
from marketing_platform.db import row, rows
from marketing_platform.domain.configuration import (
    Change,
    Pause,
    Reason,
    Snapshot,
    Target,
    apply_change,
    describe,
)
from marketing_platform.security import BEIJING, local_time

router = APIRouter(prefix="/api/v1/features", tags=["configuration"])


def match(request: Request, ws: Workspace) -> None:
    provided = request.headers.get("if-match")
    if provided is None:
        raise Problem(428, "VERSION_REQUIRED", "提交修改时须提供当前版本号。")
    if provided != f'"{ws.data["feature_version"]}"':
        raise Problem(412, "VERSION_CONFLICT", "工作区配置已更新，请刷新并核对差异后再保存。")


def result(
    request: Request,
    response: Response,
    ws: Workspace,
    target: Target,
    snapshot: Snapshot,
    version: int,
) -> dict:
    response.headers["ETag"] = f'"{version}"'
    response.headers["Vary"] = "Cookie, X-Workspace-ID"
    view = describe(
        snapshot,
        ws.data["pauses"],
        target,
        request.app.state.settings.instance_flags,
        datetime.now(BEIJING),
    )
    return view | {"version": version, "workspace_id": ws.id}


def changed_snapshot(ws: Workspace, body: Change) -> Snapshot:
    try:
        return apply_change(ws.data["overrides"], body, datetime.now(BEIJING))
    except ValueError as exc:
        raise Problem(422, "INVALID_EXPIRY", str(exc)) from exc


@router.get("")
async def read_settings(
    request: Request, response: Response, ws: Scope, target: Annotated[Target, Query()]
):
    ws.require("features.read")
    return result(request, response, ws, target, ws.data["overrides"], ws.data["feature_version"])


@router.post("/preview")
async def preview(body: Change, request: Request, response: Response, ws: Scope):
    ws.require("features.read")
    snapshot = changed_snapshot(ws, body)
    view = result(request, response, ws, body.target, snapshot, ws.data["feature_version"])
    before = describe(
        ws.data["overrides"],
        ws.data["pauses"],
        body.target,
        request.app.state.settings.instance_flags,
        datetime.now(BEIJING),
    )["flags"]
    view["affected"] = [key for key, value in view["flags"].items() if value != before[key]]
    view["preview"] = True
    return view


@router.patch("")
async def save(body: Change, request: Request, response: Response, ws: Scope):
    ws.require("features.write")
    match(request, ws)
    snapshot = changed_snapshot(ws, body)
    key = body.scope.key
    changes = {
        "scope": key,
        "items": {
            flag: {
                "from": ws.data["overrides"].get(key, {}).get(flag),
                "to": snapshot.get(key, {}).get(flag),
            }
            for flag in body.changes
        },
    }
    version = await commit_revision(
        ws.db,
        ws.id,
        ws.user.id,
        ws.data["feature_version"],
        action="features.changed",
        reason=body.reason,
        changes=changes,
        snapshot=snapshot,
        pauses=ws.data["pauses"],
    )
    return result(request, response, ws, body.target, snapshot, version)


@router.get("/versions")
async def versions(
    ws: Scope,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
):
    ws.require("audit.read")
    result = await rows(
        ws.db,
        "SELECT v.version,v.action,v.reason,v.changes,v.created_at,a.username "
        "FROM feature_versions v JOIN accounts a ON a.id=v.actor_id "
        "WHERE v.workspace_id=:wid AND v.version<:before "
        "ORDER BY v.version DESC LIMIT :limit",
        wid=ws.id,
        before=before or 2**63 - 1,
        limit=limit,
    )
    return [item | {"created_at": local_time(item["created_at"])} for item in result]


@router.post("/versions/{version}/restore")
async def restore(version: int, body: Reason, request: Request, response: Response, ws: Scope):
    ws.require("features.restore")
    match(request, ws)
    if not 0 <= version <= ws.data["feature_version"]:
        raise Problem(404, "VERSION_MISSING", "当前工作区没有此版本。")
    old = await row(
        ws.db,
        "SELECT snapshot FROM feature_versions WHERE workspace_id=:wid AND version=:v",
        wid=ws.id,
        v=version,
    )
    if version and not old:
        raise Problem(404, "VERSION_MISSING", "当前工作区没有此版本。")
    snapshot = old["snapshot"] if old else {}
    new = await commit_revision(
        ws.db,
        ws.id,
        ws.user.id,
        ws.data["feature_version"],
        action="features.restored",
        reason=body.reason,
        changes={"from_version": version},
        snapshot=snapshot,
        pauses=ws.data["pauses"],
    )
    return result(request, response, ws, Target(), snapshot, new)


@router.post("/pauses", status_code=201)
async def pause(body: Pause, request: Request, response: Response, ws: Scope):
    ws.require("features.pause")
    match(request, ws)
    pauses = ws.data["pauses"]
    if any(p["key"] == body.key and p["scope"] == body.scope.key for p in pauses.values()):
        raise Problem(409, "ALREADY_PAUSED", "该范围内的功能已暂停。")
    pid = str(uuid4())
    pauses[pid] = {
        "scope": body.scope.key,
        "key": body.key,
        "reason": body.reason,
        "created_at": local_time(datetime.now(BEIJING)),
        "actor": ws.user.username,
    }
    new = await commit_revision(
        ws.db,
        ws.id,
        ws.user.id,
        ws.data["feature_version"],
        action="features.paused",
        reason=body.reason,
        changes={"pause_id": pid, "scope": body.scope.key, "key": body.key},
        snapshot=ws.data["overrides"],
        pauses=pauses,
    )
    response.headers["ETag"] = f'"{new}"'
    return {"pause_id": pid, "version": new}


@router.post("/pauses/{pause_id}/release")
async def release(pause_id: UUID, body: Reason, request: Request, response: Response, ws: Scope):
    ws.require("features.pause")
    match(request, ws)
    pauses = ws.data["pauses"]
    removed = pauses.pop(str(pause_id), None)
    if removed is None:
        raise Problem(404, "PAUSE_MISSING", "未找到有效的暂停记录。")
    new = await commit_revision(
        ws.db,
        ws.id,
        ws.user.id,
        ws.data["feature_version"],
        action="features.resumed",
        reason=body.reason,
        changes={"pause_id": str(pause_id), "scope": removed["scope"], "key": removed["key"]},
        snapshot=ws.data["overrides"],
        pauses=pauses,
    )
    response.headers["ETag"] = f'"{new}"'
    return {"version": new}
