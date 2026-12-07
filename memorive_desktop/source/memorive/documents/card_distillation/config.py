"""Settings of card distillation, in one place; environment variables override them."""
from __future__ import annotations

import os
from datetime import datetime

# The gateway slot; its model, endpoint and default (deepseek-v4-pro) are set in the gateway's models.yaml, not here.
DISTILL_TASK = "distill"
CORE_JSON_RECOVERY_PROMPT_MODULE = "distill_core_json_recovery"
CORE_ANCHOR_REPAIR_PROMPT_MODULE = "distill_anchor_repair"

# The schema version of the cards written.
# COMPATIBILITY (兼容): earlier cards stay readable unmigrated; readers go by shape, not number.
# v3: each key_data entry has a verbatim quote, checked as a substring.
# v4: by_field is a list of anchors [{chunk_id, quote, section_page}] (v2, v3: {section_page, chunk_ids}).
# v5: a credibility per field and key_data entry (older cards read as unknown).
# v6: completion_status and omissions.
# v7: an anchor of a list field names the items it supports (items, card.py); each comparison has its
#     own anchors. A v6 card's list items share their field's anchors and its comparisons have none.
CARD_SCHEMA_VERSION = 7

# Never the DeepSeek adapter's default of 16 (the model reasons before answering). 4096 cut a whole
# card's JSON short; raise it for long papers.
CARD_CREATE_MAX_TOKENS = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_CARD_CREATE_MAX_TOKENS") or 8192)
DISTILL_MAX_TOKENS = CARD_CREATE_MAX_TOKENS  # COMPATIBILITY (兼容): the earlier name

# A cut reply (finish_reason=length) is retried once with this limit, never more (cost, loops).
CARD_CREATE_MAX_TOKENS_RETRY = int(
    os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_CARD_CREATE_MAX_TOKENS_RETRY") or 16384
)
DISTILL_MAX_TOKENS_RETRY = CARD_CREATE_MAX_TOKENS_RETRY  # COMPATIBILITY (兼容): the earlier name

# Regenerating a whole card is its own request and accounting kind. Nothing does it now; its budget
# stays separate, so it never borrows another's.
CARD_REGENERATE_MAX_TOKENS = int(
    os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_CARD_REGENERATE_MAX_TOKENS") or 16384
)

# The one repair of made-up chunk_ids in core fields sends only the affected fields, anchors and
# candidate chunks, not the paper.
CORE_ANCHOR_REPAIR_MAX_TOKENS = int(
    os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_ANCHOR_REPAIR_MAX_TOKENS") or 4096
)

# Over this many input characters is ChunksTooLargeError; nothing is cut. 250,000 is about 60,000
# tokens of deepseek-v4-pro's 1M context and covers long reviews with references; 120,000 refused an
# ordinary 15-page review.
INPUT_MAX_CHARS = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_INPUT_MAX_CHARS") or 250_000)

# -- key_data extractor: its own prompt module and token budget (its list can be long), through the
# same gateway slot. If replies get cut, raise the limit by environment variable. --
KEY_DATA_PROMPT_MODULE = "distill_key_data"
KEY_DATA_RECOVERY_PROMPT_MODULE = "distill_key_data_recovery"
KEY_DATA_MAX_TOKENS = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_KEY_DATA_MAX_TOKENS") or 8192)
KEY_DATA_MAX_TOKENS_RETRY = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_KEY_DATA_MAX_TOKENS_RETRY") or 16384)

# Each key_data quote must be a substring of its chunk (normalized). This length is for the re-copy
# prompt and the quote_long note; a longer real substring is accepted.
KEY_DATA_QUOTE_MAX_CHARS = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_KEY_DATA_QUOTE_MAX_CHARS") or 300)
KEY_DATA_REANCHOR_MAX_TOKENS = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_KEY_DATA_REANCHOR_MAX_TOKENS") or 1024)

# -- extra blocks: one call with its own prompt module and budget. Stored but not used yet, so a
# failure only warns and the card is written without them. --
AUX_PROMPT_MODULE = "distill_aux"
AUX_MAX_TOKENS = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_AUX_MAX_TOKENS") or 8192)
AUX_MAX_TOKENS_RETRY = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_AUX_MAX_TOKENS_RETRY") or 16384)

# Seconds per call: distillation reasons long (the DeepSeek adapter's own default is 30).
HTTP_TIMEOUT = int(os.environ.get("MEMORIVE_EVIDENCE_EXTRACTION_HTTP_TIMEOUT") or 90)


def now_minute() -> str:
    """Local time to the minute, with the offset. Keep it to the minute: PyYAML reads a full ISO time with
    seconds back as a datetime, which breaks readers that expect a string.
    """
    return datetime.now().astimezone().isoformat(timespec="minutes")
