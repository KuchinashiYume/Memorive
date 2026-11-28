"""Whether a vision model can recognize pages, decided without running it: pre-send checks and request
projections for Claude, OpenAI and command-line images. Not reached from the app's code.

COMPATIBILITY (兼容): for the image interfaces of Claude, OpenAI and command-line models.
tests/modules/model_gateway/test_vision_qualification.py keeps it.
"""

from memorive.models.gateway.vision_qualification.request_contracts import (
    VisionRequestContractError,
    build_presend_receipt,
    evaluate_presend_readiness,
    project_terminal_evidence,
)
from memorive.models.gateway.vision_qualification.wrappers import (
    LocalVisionAdapter,
    build_claude_api_projection,
    build_openai_api_image_projection,
    build_openai_cli_image_projection,
    inspect_cli_event_stream,
    not_configured_local_capability,
    vision_channel_doctor,
)

__all__ = [
    "LocalVisionAdapter",
    "VisionRequestContractError",
    "build_claude_api_projection",
    "build_openai_api_image_projection",
    "build_openai_cli_image_projection",
    "build_presend_receipt",
    "evaluate_presend_readiness",
    "inspect_cli_event_stream",
    "not_configured_local_capability",
    "project_terminal_evidence",
    "vision_channel_doctor",
]
