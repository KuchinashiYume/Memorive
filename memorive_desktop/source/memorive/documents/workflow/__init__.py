"""The document workflow: the worker that runs a paper through its nodes. The desktop service starts
worker.py; executor.py runs each node; scheduling.py and task_controls.py run lanes, pause and
cancel (the current task panel uses task_controls.py); model_bridge.py sends model calls;
segmented_distill.py handles long papers. The data review also uses scheduling.py and
model_bridge.py.
"""

from memorive.documents.workflow.contracts import (
    Core_NODE_IDS,
    CoreArtifact,
    CoreExecutionContext,
    CoreExecutionResult,
)
from memorive.documents.workflow.worker import CoreVerticalWorker, CoreWorkerInterrupted
from memorive.documents.workflow.model_bridge import PURPOSE as Core_MODEL_PURPOSE, CoreModelBridge
from memorive.documents.workflow.executor import CorePipelineExecutor
from memorive.documents.workflow.segmented_distill import CoreSegmentedDistiller
from memorive.documents.workflow.task_controls import TaskControlStore

__all__ = [
    "Core_NODE_IDS",
    "CoreArtifact",
    "CoreExecutionContext",
    "CoreExecutionResult",
    "CoreVerticalWorker",
    "CoreWorkerInterrupted",
    "Core_MODEL_PURPOSE",
    "CoreModelBridge",
    "CorePipelineExecutor",
    "CoreSegmentedDistiller",
    "TaskControlStore",
]
