from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LeadDiscoveryInput:
    source_id: str
    query: str
    workspace_id: str


@dataclass(frozen=True, slots=True)
class LeadDiscoveryResult:
    run_id: str
    accepted: int
    rejected: int


async def run_lead_discovery(command: LeadDiscoveryInput) -> LeadDiscoveryResult:
    """工作流入口占位。实际长流程将由 Temporal Workflow 调度 Activity。"""
    return LeadDiscoveryResult(run_id=f"planned:{command.source_id}", accepted=0, rejected=0)
