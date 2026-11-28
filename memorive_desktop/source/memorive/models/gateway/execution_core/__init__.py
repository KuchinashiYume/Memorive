"""Model work in isolated local processes: job workspaces, the isolated runner, channel selection,
handoff and output contracts, command-line adapters. Used by document processing (isolated PDF
engine, Marker, vectors), local embedding and reranker components and model channels. Separate from
ModelGateway; importing it discovers, authenticates, starts and sends nothing.
"""

from memorive.models.gateway.execution_core.contracts import ContractViolation, canonical_sha256, validate_initialization_object
from memorive.models.gateway.execution_core.core import ExecutionCore, ExecutionOutcome
from memorive.models.gateway.execution_core.handoff import HANDOFF_SCHEMA_VERSION, HandoffContract, HandoffViolation
from memorive.models.gateway.execution_core.normalization import OutputNormalizer
from memorive.models.gateway.execution_core.registry import AdapterRegistry, RegistryViolation
from memorive.models.gateway.execution_core.routing import ChannelSelector, SelectionOutcome
from memorive.models.gateway.execution_core.runner import IsolatedJobRunner, ProcessRun, ProcessSpec
from memorive.models.gateway.execution_core.workspace import JobWorkspace, WorkspaceViolation

__all__ = [
    "AdapterRegistry",
    "ChannelSelector",
    "ContractViolation",
    "ExecutionCore",
    "ExecutionOutcome",
    "HANDOFF_SCHEMA_VERSION",
    "HandoffContract",
    "HandoffViolation",
    "IsolatedJobRunner",
    "JobWorkspace",
    "OutputNormalizer",
    "ProcessRun",
    "ProcessSpec",
    "RegistryViolation",
    "SelectionOutcome",
    "WorkspaceViolation",
    "canonical_sha256",
    "validate_initialization_object",
]

