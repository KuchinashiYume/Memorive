from copy import deepcopy

import pytest

from modules.model_gateway.test_vision_qualification import page, binding, TASK_TEXT
from memorive.models.gateway.vision_qualification import wrappers as w
from memorive.models.gateway.vision_qualification.request_contracts import build_presend_receipt, canonical_sha256


@pytest.mark.parametrize("channel,key", [("claude_api_visual","semantic_task"), ("claude_api_visual","output_schema"),
                                        ("openai_api_visual","output_schema"), ("openai_subscription_cli_visual","output_schema")])
def test_projection_stays_bound_after_input_is_reused(channel, key):
    p = page(channel)
    receipt = build_presend_receipt(p, binding(channel))
    if channel == "claude_api_visual":
        value = w.build_claude_api_projection(p, receipt, semantic_task_text=TASK_TEXT)
    elif channel == "openai_api_visual":
        value = w.build_openai_api_image_projection(p, receipt, semantic_task_text=TASK_TEXT, reasoning_effort="low")
    else:
        value = w.build_openai_cli_image_projection(p, receipt, semantic_task_text=TASK_TEXT, output_path_ref="out.json")
    frozen = deepcopy(value)
    p[key]["ref"] = "ref:next"
    assert value == frozen, "projection binding changed"
    unsigned = dict(value)
    assert unsigned.pop("projection_sha256") == canonical_sha256(unsigned)
