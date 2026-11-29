"""The admission log: one JSON line per review-state move, a file per year, in
MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR or the ops area's knowledge_admission. Appended and read only;
never embedded or searched.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from memorive.platform.data_folders import ops_root

from memorive.documents.card_states.errors import KnowledgeAdmissionLogAppendError

ENV_KNOWLEDGE_ADMISSION_LOG_DIR = "MEMORIVE_KNOWLEDGE_ADMISSION_LOG_DIR"


def log_dir() -> Path:
    """The folder of the yearly log files. memorive/research/retrieval/candidate_retrieval.py reads it too."""
    return Path(os.environ.get(ENV_KNOWLEDGE_ADMISSION_LOG_DIR) or ops_root() / "knowledge_admission")


def _log_path(year: int) -> Path:
    return log_dir() / f"KNOWLEDGE_ADMISSION_log_{year}.jsonl"


def preflight() -> None:
    """Called before a card is changed, so an unwritable folder stops the move."""
    d = log_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise KnowledgeAdmissionLogAppendError(f"KNOWLEDGE_ADMISSION_log 目录不可建({d}): {e}") from e
    if not os.access(d, os.W_OK):
        raise KnowledgeAdmissionLogAppendError(f"KNOWLEDGE_ADMISSION_log 目录不可写: {d}")


def append_transition(*, data_id: str, from_status: str, to_status: str,
                      trigger: str, reason: str, event_category: str = "review_status") -> dict:
    """transition() has already checked the fields."""
    now = datetime.now().astimezone()
    entry = {"ts": now.isoformat(timespec="seconds"), "module": "KNOWLEDGE_ADMISSION", "record_type": "reason",
             "event_category": event_category, "data_id": data_id,
             "from": from_status, "to": to_status, "trigger": trigger, "reason": reason}
    path = _log_path(now.year)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as e:
        raise KnowledgeAdmissionLogAppendError(f"KNOWLEDGE_ADMISSION_log 落盘失败({type(e).__name__}): {path}: {e}") from e
    return entry


def read_records(year: int) -> list[dict]:
    """Skips lines that are not JSON, such as one cut off by a crash."""
    path = _log_path(year)
    if not path.exists():
        return []
    out: list[dict] = []
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out
