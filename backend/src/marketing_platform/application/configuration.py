"""Replace settings and append revision and audit rows in one transaction."""

import json
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from marketing_platform.application.workspaces import audit
from marketing_platform.domain.configuration import Pauses, Snapshot


async def commit_revision(
    db: AsyncConnection,
    workspace: UUID,
    actor: UUID,
    current: int,
    *,
    action: str,
    reason: str,
    changes: dict[str, Any],
    snapshot: Snapshot,
    pauses: Pauses,
) -> int:
    version = current + 1
    payload = {
        "wid": workspace,
        "actor": actor,
        "version": version,
        "action": action,
        "reason": reason,
        "changes": json.dumps(changes),
        "snapshot": json.dumps(snapshot),
        "pauses": json.dumps(pauses),
    }
    updated = await db.scalar(
        text(
            "UPDATE workspaces SET feature_version=:version, overrides=CAST(:snapshot AS jsonb), "
            "pauses=CAST(:pauses AS jsonb) WHERE id=:wid AND feature_version=:previous RETURNING id"
        ),
        payload | {"previous": current},
    )
    if updated is None:
        raise RuntimeError("Workspace lock was lost")
    await db.execute(
        text(
            "INSERT INTO feature_versions(workspace_id,version,actor_id,action,reason,changes,snapshot) "
            "VALUES (:wid,:version,:actor,:action,:reason,CAST(:changes AS jsonb),CAST(:snapshot AS jsonb))"
        ),
        payload,
    )
    await audit(
        db, workspace, actor, action, {"version": version, "reason": reason, "changes": changes}
    )
    return version
