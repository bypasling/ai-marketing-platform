from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IngestSourceCommand:
    source_id: str
    cursor: str | None = None


async def ingest_source(command: IngestSourceCommand) -> dict[str, str | None]:
    """幂等采集 Activity 占位。真实连接器接入后在这里保存游标和原始证据。"""
    return {"source_id": command.source_id, "cursor": command.cursor, "status": "planned"}
